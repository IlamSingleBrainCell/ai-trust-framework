"""Declarative marketplace SDK. All executable handlers belong to the host."""
import re
from copy import deepcopy

from .knowledge import identifier

TIERS = ("starter", "team", "enterprise")
OPTIONS = {"model": ("extractive","first"), "retrieval": ("keyword","jaccard"),
           "experience": ("plain","numbered"), "workflow": ("reviewed","support")}


def reference(name, version):
    identifier(name)
    if not isinstance(version,str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,7})(?:\.(?:0|[1-9][0-9]{0,7})){2}",version):
        raise ValueError("expected a pinned major.minor.patch version")
    return name+"@"+version


def plugin(name, version, description, kind, adapter, *, tier="starter", requires=None):
    """Build a JSON-serializable release for operator review."""
    return validate(dict(id=name, version=version, description=description, kind=kind,
                         adapter=adapter, tier=tier, requires={} if requires is None else requires))


def validate(item):
    fields = {"id","version","description","kind","adapter","tier","requires"}
    if not isinstance(item,dict) or set(item) != fields:
        raise ValueError("invalid manifest fields")
    reference(item["id"],item["version"])
    text = item["description"]
    if not isinstance(text,str) or not text.strip() or len(text)>180 or not text.isprintable():
        raise ValueError("invalid description")
    kind,adapter = item["kind"],item["adapter"]
    if not isinstance(kind,str) or kind not in (*OPTIONS,"route"):
        raise ValueError("unknown capability")
    if kind == "route":
        identifier(adapter)
    elif adapter not in OPTIONS[kind]:
        raise ValueError("unapproved adapter")
    if item["tier"] not in TIERS or (kind=="workflow" and item["tier"]=="starter"):
        raise ValueError("invalid minimum edition")
    deps = item["requires"]
    if not isinstance(deps,dict) or len(deps)>4 or item["id"] in deps:
        raise ValueError("invalid dependencies")
    for name,version in deps.items():
        reference(name,version)
    return deepcopy(item)


def resolve(catalog, roots):
    """Closure of exact pins with one provider per capability."""
    selected, visiting, slots = {}, set(), set()

    def visit(ref):
        if ref in selected:
            return
        if ref in visiting or len(visiting)>=8 or ref not in catalog:
            raise ValueError("missing, cyclic or overly deep dependency")
        item = validate(catalog[ref])
        if reference(item["id"],item["version"]) != ref:
            raise ValueError("release mismatch")
        visiting.add(ref)
        for name,version in item["requires"].items():
            visit(reference(name,version))
        visiting.remove(ref)
        slot = "model" if item["kind"]=="route" else item["kind"]
        if slot in slots or any(x["id"]==item["id"] for x in selected.values()):
            raise ValueError("conflicting capabilities or versions")
        slots.add(slot)
        selected[ref] = item

    for ref in sorted(roots):
        visit(ref)
    return selected


def configure(cfg, releases):
    """Apply approved bindings to a private workspace configuration."""
    for item in releases.values():
        kind,adapter = item["kind"],item["adapter"]
        if kind=="model":
            if cfg["model"]["provider"]=="managed":
                raise ValueError("managed deployments require approved routes")
            cfg["model"]["provider"] = adapter
        elif kind=="route":
            routes = [r for r in cfg["routing"]["routes"] if r["id"]==adapter]
            if cfg["model"]["provider"]!="managed" or len(routes)!=1:
                raise ValueError("route unavailable")
            cfg["routing"]["routes"] = routes
        elif kind=="retrieval":
            cfg["retrieval"]["provider"] = adapter
        elif kind=="experience":
            cfg["modules"]["experience"] = adapter
        elif kind=="workflow":
            workflow = cfg["workflow"]
            if not workflow["plan"] or workflow["definition"].get("connectors"):
                raise ValueError("only local workflow deployments support templates")
            agents = ["research","review"] + (["compose"] if adapter=="support" else [])
            if not set(agents)<=set(workflow["allowed"]) or len(agents)>workflow["max_steps"]:
                raise ValueError("template outside host permissions")
            steps = [{"id":agent,"agent":agent,"inputs":[agents[i-1] if i else "question"]}
                     for i,agent in enumerate(agents)]
            workflow["definition"] = {"name":item["id"],"steps":steps}


DEFAULTS = [
    plugin("citations","1.0.0","Number source references in answers.","experience","numbered"),
    plugin("similarity","1.0.0","Rank passages by Jaccard similarity.","retrieval","jaccard"),
    plugin("first-passage","1.0.0","Return the highest-ranked local passage.","model","first"),
    plugin("reviewed-answer","1.0.0","Research and review an answer with sources.","workflow","reviewed",
           tier="team",requires={"citations":"1.0.0"}),
    plugin("support-reply","1.0.0","Research, review and compose a support reply.","workflow","support",
           tier="team",requires={"citations":"1.0.0"}),
]
