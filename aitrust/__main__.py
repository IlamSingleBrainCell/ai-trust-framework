import argparse
import json
from pathlib import Path
from . import Engine, load
from .api import server
from .assurance import assess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", help="partial TOML overlay")
    commands = parser.add_subparsers(dest="command", required=True)
    ask = commands.add_parser("ask")
    ask.add_argument("question")
    ask.add_argument("--tool")
    commands.add_parser("serve")
    commands.add_parser("check")
    gate = commands.add_parser("gate")
    gate.add_argument("evidence", type=Path)
    gate.add_argument("--release", required=True)
    args = parser.parse_args()
    try:
        if args.command == "gate":
            result = assess(json.loads(args.evidence.read_text(encoding="utf-8")), args.release)
            print(json.dumps(result, indent=2))
            return 0 if result["ready"] else 1
        engine = Engine(load(args.config))
        if args.command == "serve":
            with server(engine) as app:
                app.serve_forever()
        elif args.command == "ask":
            result = engine.run(args.question, args.tool)
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["status"] == "ok" else 1
        else:
            engine.reg.retrievers[engine.retrieval]("check", engine.cfg["retrieval"])
            print("Configuration and retrieval loaded")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
