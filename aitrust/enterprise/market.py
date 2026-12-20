"""Operator-approved releases and atomic workspace installations."""
from copy import deepcopy

from psycopg.types.json import Jsonb

from ..marketplace import DEFAULTS, TIERS, configure, reference, resolve, validate
from ..security import Forbidden

SCHEMA = """
CREATE TABLE IF NOT EXISTS at_catalog(
    ref text PRIMARY KEY, manifest jsonb NOT NULL, enabled boolean NOT NULL DEFAULT true,
    published timestamptz NOT NULL DEFAULT now());
ALTER TABLE at_spaces ADD COLUMN IF NOT EXISTS plugins jsonb NOT NULL DEFAULT '{}';
"""


def initialize(db):
    db.execute(SCHEMA)
    for item in DEFAULTS:
        db.execute("INSERT INTO at_catalog(ref,manifest) VALUES(%s,%s) ON CONFLICT DO NOTHING",
                   (reference(item["id"],item["version"]),Jsonb(item)))


def catalog(db, lock=False):
    rows = db.execute("SELECT ref,manifest,enabled FROM at_catalog ORDER BY ref"+
                      (" FOR SHARE" if lock else "")).fetchall()
    return {r["ref"]:r["manifest"] for r in rows}, {r["ref"] for r in rows if not r["enabled"]}


def publish(db, cfg, item):
    item = validate(item)
    ref = reference(item["id"],item["version"])
    entries, disabled = catalog(db,True)
    if ref in entries:
        raise ValueError("publish a new version")
    entries[ref] = item
    releases = resolve(entries,[ref])
    if disabled.intersection(releases) or minimum(releases)!=item["tier"]:
        raise ValueError("unavailable or higher-tier dependency")
    configure(deepcopy(cfg),releases)
    db.execute("INSERT INTO at_catalog(ref,manifest) VALUES(%s,%s)",(ref,Jsonb(item)))
    return ref


def minimum(releases):
    return max((r["tier"] for r in releases.values()),key=TIERS.index)


def access(releases, disabled, policy):
    if disabled.intersection(releases):
        return "withdrawn"
    if policy["plan"] not in TIERS or TIERS.index(minimum(releases))>TIERS.index(policy["plan"]):
        return "upgrade"
    if not policy["workflows"] and any(r["kind"]=="workflow" for r in releases.values()):
        return "workflows disabled"
    return "available"


def usage(db):
    """Count direct workspace pins by release and stored subscription plan."""
    return db.execute("""SELECT release.value AS ref,plan,count(*) AS installations
        FROM at_spaces CROSS JOIN LATERAL jsonb_each_text(plugins) AS release
        GROUP BY release.value,plan ORDER BY release.value,plan""").fetchall()


def active(db, roots, policy):
    # Read only installed releases and their exact transitive pins in one snapshot.
    rows = db.execute("""WITH RECURSIVE pinned(ref,manifest,enabled) AS (
        SELECT ref,manifest,enabled FROM at_catalog WHERE ref=ANY(%s)
        UNION
        SELECT c.ref,c.manifest,c.enabled FROM pinned AS p
        CROSS JOIN LATERAL jsonb_each_text(p.manifest->'requires') AS d
        JOIN at_catalog c ON c.ref=d.key || '@' || d.value
    ) SELECT * FROM pinned""",(list(roots.values()),)).fetchall()
    entries = {r["ref"]:r["manifest"] for r in rows}
    disabled = {r["ref"] for r in rows if not r["enabled"]}
    enabled = [ref for ref in roots.values()
               if access(resolve(entries,[ref]),disabled,policy)=="available"]
    return resolve(entries,enabled)


def listing(store, cfg, w, actor):
    with store.connect() as db:
        policy = store.require_admin(db,w,actor)
        roots = policy.get("installed",{})
        entries, disabled = catalog(db)
        installed = resolve(entries,roots.values())
        result = []
        for ref,item in entries.items():
            if ref in disabled and ref not in installed:
                continue
            group = resolve(entries,[ref])
            status = access(group,disabled,policy)
            try:
                configure(deepcopy(cfg),group)
            except ValueError:
                status = "unsupported host"
            if ref not in installed and status=="available":
                try:
                    resolve(entries,{**roots,item["id"]:ref}.values())
                except ValueError:
                    status = "conflict"
            result.append(dict(item,ref=ref,status=status,installed=ref in installed,
                               direct=ref in roots.values(),active=ref in policy.get("plugins",{})))
        return result


def change(store,cfg,w,actor,operation,ref):
    with store.connect() as db:
        policy = store.require_admin(db,w,actor)
        roots = dict(policy.get("installed",{}))
        entries, disabled = catalog(db)
        if ref not in entries:
            raise ValueError("unknown plugin")
        name = entries[ref]["id"]
        if operation=="install":
            if access(resolve(entries,[ref]),disabled,policy)!="available":
                raise Forbidden("release unavailable")
            roots[name] = ref
            releases = resolve(entries,roots.values())
            configure(deepcopy(cfg),releases)
        elif operation=="remove" and roots.get(name)==ref:
            del roots[name]
        else:
            raise ValueError("remove dependent plugins first")
        if roots!=policy.get("installed",{}):
            db.execute("UPDATE at_spaces SET plugins=%s,version=version+1 WHERE workspace=%s",
                       (Jsonb(roots),w))
            store.log(db,w,actor,"plugin_"+operation,ref)
        return {"installed":roots}
