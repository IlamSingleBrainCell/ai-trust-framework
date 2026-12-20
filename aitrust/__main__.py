import os
import argparse
import json
from pathlib import Path
from . import Engine, load
from .api import server
from .modules.finops.report import events, summarize
from .assurance import profile, review


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", help="partial TOML overlay")
    commands = parser.add_subparsers(dest="command", required=True)
    ask = commands.add_parser("ask")
    ask.add_argument("question")
    ask.add_argument("--tool")
    ask.add_argument("--session")
    flow = commands.add_parser("workflow")
    actions = flow.add_subparsers(dest="action", required=True)
    start = actions.add_parser("start")
    start.add_argument("question")
    start.add_argument("--actor")
    actions.add_parser("status").add_argument("run_id")
    for name in ("approve", "reject"):
        decision = actions.add_parser(name)
        decision.add_argument("run_id")
        decision.add_argument("approval_id")
        decision.add_argument("--reviewer")
    commands.add_parser("ingest")
    forget = commands.add_parser("forget")
    forget.add_argument("session")
    commands.add_parser("serve")
    commands.add_parser("check")
    commands.add_parser("modules")
    commands.add_parser("usage")
    commands.add_parser("operations")
    evaluate = commands.add_parser("evaluate")
    evaluate.add_argument("--dataset", type=Path, default=Path("knowledge/evaluation.json"))
    gate = commands.add_parser("gate")
    gate.add_argument("evidence", type=Path)
    gate.add_argument("--release", required=True)
    validate = commands.add_parser("validate")
    validate.add_argument("--suite", type=Path, default=Path("trust/suite.json"))
    validate.add_argument("--release", required=True)
    validate.add_argument("--evidence", type=Path)
    validate.add_argument("--report", type=Path)
    validate.add_argument("--langfuse-trace")
    centre = commands.add_parser("centre")
    centre.add_argument("report", type=Path)
    centre.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()
    try:
        if args.command == "centre":
            import uvicorn
            from .centre.web import application
            uvicorn.run(application(args.report), host="127.0.0.1", port=args.port)
            return 0
        engine = Engine(load(args.config))
        if args.command == "validate":
            from .centre import run
            return run(engine, args)
        security = engine.cfg["security"]
        if security["enabled"] and args.command in ("ask", "workflow"):
            if any(getattr(args, field, None) is not None for field in ("actor", "reviewer", "session")):
                parser.error("secure requests use token identities and do not accept sessions")
            body = {k: v for k, v in vars(args).items()
                    if k in ("question", "tool", "run_id", "approval_id") and v is not None}
            result = engine.security.request(os.environ.get(security["access_token_env"], ""),
                                             getattr(args, "action", "ask"), body)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return {"ok": 0, "completed": 0, "pending": 3}.get(result["status"], 1)
        if args.command == "workflow":
            from .agents import Workflow
            workflow = Workflow(engine)
            if args.action == "start":
                result = workflow.start(args.question, args.actor)
            elif args.action == "status":
                result = workflow.status(args.run_id)
            else:
                result = workflow.decision(args.run_id, args.approval_id, args.reviewer,
                                           args.action == "approve")
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["status"] == "completed" else (3 if result["status"] == "pending" else 1)
        if args.command == "ingest":
            if not engine.index:
                parser.error("select indexed retrieval")
            print(json.dumps(engine.index.build(), indent=2))
            return 0
        if args.command == "forget":
            from .knowledge import identifier
            if not engine.memory:
                parser.error("enable memory")
            engine.memory.forget(identifier(args.session))
            return 0
        if args.command == "operations":
            from .operations.report import report
            print(json.dumps(report(engine), indent=2))
            return 0
        if args.command == "usage":
            records = events(engine.cfg["operations"]["audit"], engine.selected["storage"])
            print(json.dumps(summarize(records), indent=2))
            return 0
        if args.command == "modules":
            print(json.dumps(profile(engine), indent=2))
            return 0
        if args.command == "evaluate":
            cases = json.loads(args.dataset.read_text(encoding="utf-8"))
            report = engine.adapters["engineering"](engine.run, cases, engine.cfg["model"]["name"])
            report["fingerprint"] = profile(engine)["fingerprint"]
            print(json.dumps(report, indent=2))
            return int(bool(report["failed_rows"]))
        if args.command == "gate":
            result = review(engine, json.loads(args.evidence.read_text(encoding="utf-8")), args.release)
            print(json.dumps(result, indent=2))
            return 0 if result["ready"] else 1
        if args.command == "serve":
            engine.check()
            with server(engine) as app:
                metrics = engine.ops.metrics
                listener = metrics.serve(engine.ops.cfg["metrics_port"]) if metrics else None
                try:
                    app.serve_forever()
                finally:
                    if listener:
                        listener[0].shutdown()
                        listener[0].server_close()
        elif args.command == "ask":
            result = engine.run(args.question, args.tool, session=args.session)
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["status"] == "ok" else 1
        else:
            engine.check()
            print("Configuration and retrieval loaded")
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
