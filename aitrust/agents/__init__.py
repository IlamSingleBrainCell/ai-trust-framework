"""A bounded workflow runner for host-registered agents and reviewed external calls."""
import hashlib
import json
import time
import uuid
from typing import TypedDict

from .journal import Journal
from .plan import validate_plan
from ..assurance import profile
from ..connectors import invoke
from ..knowledge import identifier


class Halt(Exception):
    pass


def research(engine, text):
    result = engine.run(text)
    if result["status"] != "ok":
        raise Halt(result["status"])
    return json.dumps({"answer": result["answer"], "sources": result["sources"]}, ensure_ascii=False)


def review_answer(engine, text):
    draft = json.loads(text)
    if not draft["sources"] or not draft["answer"].strip():
        raise Halt("abstain")
    return draft["answer"] + "\nSources: " + ", ".join(draft["sources"])


def compose(engine, text):
    return "Support reply\n" + text.strip()


AGENTS = {"research": research, "review": review_answer, "compose": compose}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


class GraphState(TypedDict):
    run: dict


class Workflow:
    def __init__(self, engine):
        self.engine = engine
        self.cfg = engine.cfg["workflow"]
        self.plan = validate_plan(engine)
        if self.cfg["runtime"] == "langgraph":
            from langgraph.graph import StateGraph  # Verify dependency before saving a run.
        self.steps = self.plan["steps"]
        self.connectors = self.plan.get("connectors", {})
        self.tenant = identifier(engine.cfg["knowledge"]["tenant"])
        self.journal = getattr(engine, "journal", None) or Journal(self.cfg["journal"], self.tenant, engine.security.cipher)

    def fingerprint(self):
        return profile(self.engine)["fingerprint"]

    def allowed(self, value, phase):
        return self.engine.adapters["security"](value, self.engine.cfg["policy"], phase)

    def start(self, question, actor):
        identifier(actor)
        if not self.allowed(question, "input"):
            return {"status": "blocked", "reason": "input_policy"}
        cleaned = self.engine.security.clean(question)
        if cleaned != question and not self.allowed(cleaned, "input"):
            return {"status": "blocked", "reason": "input_policy"}
        question = cleaned
        state = {"workflow": self.plan["name"], "id": uuid.uuid4().hex, "revision": 0, "cursor": 0, "actor": actor,
                 "fingerprint": self.fingerprint(), "values": {"question": question}}
        self.journal.save(state, "running", "start", actor)
        return self.advance(state)

    def status(self, run_id):
        state = self.journal.read(run_id)
        result = {k: state[k] for k in ("id", "workflow", "status", "cursor", "revision")}
        if state["status"] == "completed":
            result["answer"] = state["values"][state["final_step"]]
        elif state["status"] == "pending":
            result["approval"] = state["approval"]
        return result

    def decision(self, run_id, approval_id, reviewer, approve):
        identifier(reviewer)
        state = self.journal.read(run_id)
        if state["status"] != "pending" or type(approve) is not bool:
            raise ValueError("expected a pending approval and boolean decision")
        if reviewer == state["actor"]:
            raise ValueError("an independent reviewer is required")
        approval = state["approval"]
        if approval_id != approval["id"]:
            raise ValueError("approval does not match this request")
        if not approve:
            self.journal.save(state, "rejected", approval["step"], reviewer)
        elif time.time() >= approval["expires"] or self.fingerprint() != state["fingerprint"]:
            self.journal.save(state, "expired", approval["step"], reviewer)
        else:
            step = self.steps[state["cursor"]]
            if approval != self.preview(state, step, approval["expires"]):
                raise ValueError("approval does not match this request")
            # Claim once, before I/O. Never retry an uncertain side effect.
            self.journal.save(state, "dispatching", step["id"], reviewer)
            try:
                output = invoke(self.connectors[step["agent"]], approval["payload"],
                                approval_id, self.cfg["timeout_seconds"])
            except Exception:
                self.journal.save(state, "uncertain", step["id"], reviewer)
            else:
                self.finish(state, step, output, reviewer)
                if state["status"] == "running":
                    return self.advance(state)
        return self.status(run_id)

    def payload(self, state, step):
        return "\n".join(state["values"][ref] for ref in step["inputs"])

    def preview(self, state, step, expires):
        conn = self.connectors[step["agent"]]
        details = {"run": state["id"], "step": step["id"], "connector": step["agent"],
                   "kind": conn["kind"], "endpoint": conn["endpoint"], "expires": expires,
                   "operation": conn.get("binding", conn.get("tool", conn["kind"])),
                   "field": conn.get("field"),
                   "payload": self.payload(state, step), "fingerprint": state["fingerprint"]}
        return dict(details, id=digest(details))

    def finish(self, state, step, output, actor):
        if not self.allowed(output, "output"):
            self.journal.save(state, "blocked", step["id"], actor)
            return
        try:
            cleaned = self.engine.security.clean(output)
        except ValueError:
            self.journal.save(state, "error", step["id"], actor)
            return
        if cleaned != output and not self.allowed(cleaned, "output"):
            self.journal.save(state, "blocked", step["id"], actor)
            return
        output = cleaned
        state["final_step"] = step["id"]
        state["values"][step["id"]] = output
        state["cursor"] += 1
        status = "completed" if state["cursor"] == len(self.steps) else "running"
        self.journal.save(state, status, step["id"], actor)

    def process(self, state):
        step = self.steps[state["cursor"]]
        actor = state["actor"]
        text = self.payload(state, step)
        if not self.allowed(text, "input"):
            self.journal.save(state, "blocked", step["id"], actor)
        elif step["agent"] in self.connectors:
            expires = time.time() + self.cfg["approval_ttl_seconds"]
            state["approval"] = self.preview(state, step, expires)
            self.journal.save(state, "pending", step["id"], actor)
        else:
            try:
                output = self.engine.reg.agents[step["agent"]](self.engine, text)
            except Halt as exc:
                self.journal.save(state, str(exc), step["id"], actor)
            except Exception:
                self.journal.save(state, "error", step["id"], actor)
            else:
                self.finish(state, step, output, actor)
        return state

    def advance(self, state):
        if self.cfg["runtime"] == "langgraph":
            from langgraph.graph import StateGraph, START, END
            graph = StateGraph(GraphState)
            graph.add_node("step", lambda data: {"run": self.process(data["run"])})
            graph.add_edge(START, "step")
            graph.add_conditional_edges("step", lambda data:
                                        "step" if data["run"]["status"] == "running" else END)
            graph.compile().invoke({"run": state}, {"recursion_limit": len(self.steps)+3})
        else:
            while state["status"] == "running":
                self.process(state)
        return self.status(state["id"])
