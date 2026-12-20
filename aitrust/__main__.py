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
    commands.add_parser("ingest")
    forget = commands.add_parser("forget")
    forget.add_argument("session")
    commands.add_parser("serve")
    commands.add_parser("check")
    commands.add_parser("modules")
    commands.add_parser("usage")
    evaluate = commands.add_parser("evaluate")
    evaluate.add_argument("--dataset", type=Path, default=Path("knowledge/evaluation.json"))
    gate = commands.add_parser("gate")
    gate.add_argument("evidence", type=Path)
    gate.add_argument("--release", required=True)
    args = parser.parse_args()
    try:
        engine = Engine(load(args.config))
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
                app.serve_forever()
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
