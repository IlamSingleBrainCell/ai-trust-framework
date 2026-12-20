"""Trusted host provisioning and evaluation. Never expose this CLI to tenants."""
import argparse
import json
from pathlib import Path

from psycopg.types.json import Jsonb

from .. import load
from ..centre import validate
from ..modules.data import read_json
from . import application, Runtime, Store, actor_id


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config/enterprise.toml")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    commands.add_parser("customers")
    commands.add_parser("catalog")
    publish = commands.add_parser("publish-plugin")
    publish.add_argument("manifest",type=Path)
    for command in ("withdraw-plugin","restore-plugin"):
        commands.add_parser(command).add_argument("ref")
    notice = commands.add_parser("notify")
    notice.add_argument("workspace")
    notice.add_argument("message")
    create = commands.add_parser("create")
    create.add_argument("workspace")
    create.add_argument("--org", required=True)
    create.add_argument("--admin", required=True, help="identity provider subject")
    create.add_argument("--source", type=Path, required=True)
    create.add_argument("--plan", default="starter")
    plan = commands.add_parser("configure")
    plan.add_argument("workspace")
    plan.add_argument("--plan", required=True)
    plan.add_argument("--suspend", action="store_true")
    check = commands.add_parser("validate")
    check.add_argument("workspace")
    check.add_argument("--app-revision",type=int)
    check.add_argument("--release", required=True)
    check.add_argument("--suite", type=Path, required=True)
    check.add_argument("--evidence", type=Path)
    meter = commands.add_parser("meter")
    meter.add_argument("workspace")
    meter.add_argument("--day", required=True)
    meter.add_argument("--send",action="store_true")
    serve = commands.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8091)
    args = parser.parse_args()
    db = Store()
    cfg = load(args.config)
    if args.command == "init":
        db.init()
    elif args.command in ("catalog","publish-plugin","withdraw-plugin","restore-plugin"):
        from . import market
        with db.connect() as conn:
            if args.command == "catalog":
                entries, disabled = market.catalog(conn)
                print(json.dumps({"releases":entries,"withdrawn":sorted(disabled),
                                  "usage":market.usage(conn)},indent=2))
            elif args.command == "publish-plugin":
                if args.manifest.stat().st_size>16384:
                    parser.error("manifest exceeds 16 KiB")
                print(market.publish(conn,cfg,json.loads(args.manifest.read_text(encoding="utf-8"))))
            elif not conn.execute("UPDATE at_catalog SET enabled=%s WHERE ref=%s",
                                  (args.command=="restore-plugin",args.ref)).rowcount:
                parser.error("unknown release")
    elif args.command == "customers":
        from .customers import summary
        print(json.dumps(summary(db),default=str,indent=2))
    elif args.command == "notify":
        from .customers import notify
        if not 1 <= len(args.message.strip()) <= 500 or not args.message.isprintable():
            parser.error("supply a short plain text message")
        with db.connect() as conn:
            notify(conn,args.workspace,args.message)
            db.log(conn,args.workspace,"platform","notice","sent")
    elif args.command == "create":
        db.create(args.org,args.workspace,args.plan,actor_id(cfg["security"]["issuer"],args.admin),
                  read_json(args.source))
    elif args.command == "configure":
        db.configure(args.workspace,args.plan,not args.suspend)
    elif args.command == "meter":
        from .commercial import meter
        print(json.dumps(meter(db,args.workspace,args.day,send=args.send)))
    elif args.command == "serve":
        import uvicorn
        uvicorn.run(application(cfg,db),host=args.host,port=args.port)
    else:
        with db.connect() as conn:
            policy = db.policy(args.workspace,conn)
        engine = Runtime(cfg,db).engine(policy)
        if args.app_revision is not None:
            from .builder import entitled, revision
            entitled(policy)
            with db.connect() as conn:
                engine = revision(conn,engine,args.app_revision)
        evidence = json.loads(args.evidence.read_text()) if args.evidence else None
        result = validate(engine,json.loads(args.suite.read_text()),args.release,evidence,args.suite.parent)
        with db.connect() as conn:
            summary = {k:result[k] for k in ("release","score","demo","ready","created","suite_digest")}
            summary["areas"] = result["areas"]
            summary["gates"] = result["review"]["gates"]
            summary["blocking"] = result["blocking"]
            conn.execute("INSERT INTO at_scores(workspace,fingerprint,result) VALUES(%s,%s,%s)",
                         (args.workspace,result["fingerprint"],Jsonb(summary)))
        print(json.dumps(result,indent=2))
        return int(not result["ready"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
