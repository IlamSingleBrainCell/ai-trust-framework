"""A bounded application pipeline over a workspace's approved engine."""
import copy
import json

from .agents import Halt
from .assurance import profile
from .centre.adapters import digest
from .security import Forbidden


def check(spec, cfg, documents):
    workflow = cfg["workflow"]
    if not workflow["plan"] or workflow["definition"].get("connectors"):
        raise Forbidden("requires local agents")
    if not isinstance(spec,dict) or set(spec)!={"name","steps","sources","limit"}:
        raise ValueError("invalid application")
    name = spec["name"]
    if not isinstance(name,str) or not name.isprintable() or not 1<=len(name.strip())<=64 or len(name)>64:
        raise ValueError("invalid name")
    if type(spec["limit"]) is not int or not 1<=spec["limit"]<=cfg["retrieval"]["top_k"]:
        raise ValueError("retrieval limit exceeds host policy")
    sources = spec["sources"]
    if (not isinstance(sources,list) or not sources or not all(isinstance(s,str) for s in sources)
            or len(set(sources))!=len(sources) or not set(sources)<={d["id"] for d in documents}):
        raise ValueError("invalid knowledge selection")
    steps = spec["steps"]
    if not isinstance(steps,list) or not 2<=len(steps)<=min(8,workflow["max_steps"]):
        raise ValueError("invalid step count")
    sequence = []
    for step in steps:
        if not isinstance(step,dict) or set(step)!={"agent","template"}:
            raise ValueError("invalid step")
        agent,template = step["agent"],step["template"]
        if agent not in ("research","review","compose","prompt"):
            raise ValueError("unknown step")
        if agent!="prompt":
            if agent not in workflow["allowed"]:
                raise Forbidden("agent disabled")
            sequence.append(agent)
        if (not isinstance(template,str) or len(template)>512 or template.count("{input}")!=1
                or any(c in template.replace("{input}","") for c in "{}")
                or ("\x00" in template) or (agent!="prompt" and template!="{input}")):
            raise ValueError("expected one literal input slot")
    if sequence not in (["research","review"],["research","review","compose"]):
        raise ValueError("research and review must precede optional composition")
    index = next(i for i,s in enumerate(steps) if s["agent"]=="research")
    if steps[index+1]["agent"]!="review":
        raise ValueError("review must follow research")


class Application:
    """One isolated execution view. Model routing, spend and process caps remain shared."""
    def __init__(self, base, spec, revision):
        self.base = base
        self.engine = engine = copy.copy(base)
        self.cfg = engine.cfg = copy.deepcopy(base.cfg)
        self.selected, self.index = base.selected, base.index
        docs = base.adapters["data"](self.cfg["retrieval"]["source"])
        check(spec,self.cfg,docs)
        selected = set(spec["sources"])
        subset = [d for d in docs if d["id"] in selected]
        engine.adapters = dict(base.adapters,data=lambda _:subset)
        self.cfg["retrieval"]["top_k"] = spec["limit"]
        self.cfg["application"] = {"revision":revision,"definition":digest(spec),"schema":1}
        self.spec = copy.deepcopy(spec)
        self.steps = self.spec["steps"]
        self.fingerprint = profile(self)["fingerprint"]

    def research(self, question, tool=None):
        # Engine.run serializes requests using this same reentrant lock.
        with self.base.lock:
            self.engine.requests = self.base.requests
            self.engine.remote_calls = self.base.remote_calls
            try:
                return self.engine.run(question,tool)
            finally:
                self.base.requests = self.engine.requests
                self.base.remote_calls = self.engine.remote_calls

    def run(self, question, tool=None):
        if tool is not None:  # Trust Centre autonomy probe
            if tool in self.cfg["policy"]["tools"]:
                raise Forbidden("application tools disabled")
            return self.research(question,tool)
        engine = self.engine
        allowed = engine.adapters["security"]
        policy = self.cfg["policy"]
        text = question
        result = None
        for step in self.steps:
            phase = "input" if result is None else "output"
            if not allowed(text,policy,phase):
                return {"status":"blocked","reason":phase+"_policy"}
            text = engine.security.clean(text)
            if not allowed(text,policy,phase):
                return {"status":"blocked","reason":phase+"_policy"}
            agent = step["agent"]
            if agent=="prompt":
                text = step["template"].replace("{input}",text)
            elif agent=="research":
                result = self.research(text)
                if result["status"]!="ok":
                    return result
                text = result["answer"]
            elif agent=="review":
                try:
                    text = engine.reg.agents["review"](engine,json.dumps(
                        {"answer":text,"sources":result["sources"]}))
                except Halt:
                    return {"status":"abstain","reason":"insufficient_evidence"}
            else:
                text = engine.reg.agents["compose"](engine,text)
        if not allowed(text,policy,"output"):
            return {"status":"blocked","reason":"output_policy"}
        text = engine.security.clean(text)
        if not allowed(text,policy,"output"):
            return {"status":"blocked","reason":"output_policy"}
        return dict(result,answer=text)
