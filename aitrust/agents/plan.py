import json
import tomllib
from ..connectors import validate, operation
from ..knowledge import identifier


def local(base, value):
    path = (base / value).resolve()
    if not path.is_relative_to(base):
        raise ValueError("workflow path outside project")
    return path


def configure(cfg, base):
    settings = cfg["workflow"]
    journal = local(base, settings["journal"])
    if (journal in (cfg["operations"]["audit"], cfg["retrieval"]["source"])
            or journal.is_relative_to(cfg["knowledge"]["directory"])):
        raise ValueError("choose a separate workflow journal")
    settings["journal"] = journal
    if not settings["plan"]:
        return
    path = local(base, settings["plan"])
    plan = tomllib.loads(path.read_text(encoding="utf-8"))
    if set(plan) - {"name", "steps", "connectors"}:
        raise ValueError("unknown workflow field")
    identifier(plan["name"])
    for name, conn in plan.get("connectors", {}).items():
        identifier(name)
        validate(conn)
        if conn["kind"] == "openapi":
            spec = local(path.parent, conn["spec"])
            conn["binding"] = operation(json.loads(spec.read_text(encoding="utf-8")), conn["operation"])
    settings["definition"] = plan


def validate_plan(engine):
    cfg = engine.cfg["workflow"]
    plan = cfg.get("definition")
    if not plan:
        raise ValueError("select a workflow configuration")
    if not 1 <= cfg["approval_ttl_seconds"] <= 86400:
        raise ValueError("approval lifetime must be between 1 second and 1 day")
    if cfg["runtime"] not in ("native", "langgraph") or not 1 <= cfg["timeout_seconds"] <= 120:
        raise ValueError("invalid runtime or timeout")
    connectors = plan.get("connectors", {})
    if set(connectors) & engine.reg.agents.keys():
        raise ValueError("connector shadows a local agent")
    seen = {"question"}
    external = 0
    if not 1 <= len(plan["steps"]) <= min(cfg["max_steps"], 64):
        raise ValueError("step limit exceeded or empty workflow")
    for step in plan["steps"]:
        if set(step) != {"id", "agent", "inputs"}:
            raise ValueError("invalid step fields")
        name, agent = identifier(step["id"]), identifier(step["agent"])
        if name in seen or agent not in cfg["allowed"]:
            raise ValueError("duplicate step or unauthorized agent")
        refs = step["inputs"]
        if not isinstance(refs, list) or not refs or not set(refs) <= seen or len(refs) != len(set(refs)):
            raise ValueError("use distinct inputs from earlier steps only")
        if agent in connectors:
            external += 1
        elif agent not in engine.reg.agents:
            raise ValueError("unregistered agent")
        seen.add(name)
    if external > cfg["max_external_calls"]:
        raise ValueError("external call limit exceeded")
    return plan
