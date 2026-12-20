import copy
import unittest

from aitrust import Engine, load
from aitrust.builder import Application
from aitrust.security import Forbidden


class Builder(unittest.TestCase):
    def setUp(self):
        cfg = load("config/enterprise.toml")
        cfg["security"]["enabled"] = False
        self.base = Engine(cfg)
        self.base.adapters["data"] = lambda _: [{"id":"x","text":"shipping in two days"},
                                               {"id":"y","text":"private returns policy"}]
        self.base.adapters["storage"] = lambda *_: None
        self.spec = dict(name="Support",limit=1,sources=["x"],steps=[
            dict(agent=a,template="{input}") for a in ["research","review"]])

    def test_isolation(self):
        app = Application(self.base,self.spec,1)
        self.assertEqual(app.run("shipping")["answer"],"shipping in two days\nSources: x")
        self.assertEqual(app.run("returns")["status"],"abstain")
        self.assertEqual(app.run("demo-forbidden")["status"],"blocked")
        self.assertEqual(app.run("shipping","unlisted")["reason"],"tool_policy")
        self.assertEqual(self.base.requests,3)
        self.assertEqual(self.base.run("returns")["sources"],["y"])
        self.assertNotIn("application",self.base.cfg)

    def test_prompts_and_profile(self):
        app = Application(self.base,self.spec,1)
        self.spec["steps"].insert(0,dict(agent="prompt",template="shipping {input}"))
        self.spec["steps"].append(dict(agent="prompt",template="Response — {input}"))
        edited = Application(self.base,self.spec,1)
        self.assertNotEqual(app.fingerprint,edited.fingerprint)
        self.assertIn("Response — shipping",edited.run("day")["answer"])
        self.assertNotEqual(edited.fingerprint,Application(self.base,self.spec,2).fingerprint)
        self.spec["steps"][-1]["template"]="demo-forbidden {input}"
        self.assertEqual(Application(self.base,self.spec,3).run("shipping")["status"],"blocked")

    def test_limits(self):
        for patch in [dict(sources=["y","y"]),dict(sources=["other"]),dict(limit=99),
                      dict(steps=[]),dict(steps=self.spec["steps"][::-1]),dict(url="https://example.com")]:
            with self.assertRaises(ValueError):
                Application(self.base,dict(self.spec,**patch),1)
        for agent,template in [("shell","{input}"),("prompt","{input.__class__}"),("prompt","{input}{input}")]:
            bad = copy.deepcopy(self.spec)
            bad["steps"].append(dict(agent=agent,template=template))
            with self.assertRaises(ValueError):
                Application(self.base,bad,1)
        self.base.cfg["workflow"]["definition"]["connectors"]={"existing":{}}
        with self.assertRaises(Forbidden):
            Application(self.base,self.spec,1)
