import unittest
from aitrust import load, Engine
from aitrust.agents.plan import validate_plan
from aitrust.marketplace import DEFAULTS, configure, plugin, reference, resolve, validate


class Marketplace(unittest.TestCase):
    def setUp(self):
        self.catalog = {reference(i["id"],i["version"]):i for i in DEFAULTS}

    def test_allowlist(self):
        for patch in [dict(version="latest"),dict(id="../code"),dict(adapter="indexed"),
                      dict(kind="security"),dict(url="https://example.invalid"),
                      dict(requires={"x":"*"}),dict(tier="custom"),dict(adapter=["plain"])]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate(dict(DEFAULTS[0],**patch))

    def test_dependency_resolution(self):
        selected = resolve(self.catalog,["reviewed-answer@1.0.0","citations@1.0.0"])
        self.assertEqual(list(selected),["citations@1.0.0","reviewed-answer@1.0.0"])
        for roots in [["unknown@1.0.0"],["reviewed-answer@1.0.0","support-reply@1.0.0"]]:
            with self.assertRaises(ValueError):
                resolve(self.catalog,roots)
        self.catalog["citations@1.0.0"] = dict(DEFAULTS[0],requires={"reviewed-answer":"1.0.0"})
        with self.assertRaises(ValueError):
            resolve(self.catalog,["reviewed-answer@1.0.0"])

    def test_bindings(self):
        cfg = load("config/enterprise.toml")
        configure(cfg,resolve(self.catalog,["reviewed-answer@1.0.0","first-passage@1.0.0","similarity@1.0.0"]))
        self.assertEqual(cfg["modules"]["experience"],"numbered")
        self.assertEqual(cfg["retrieval"]["provider"],"jaccard")
        self.assertEqual(cfg["model"]["provider"],"first")
        cfg["security"]["enabled"]=False
        self.assertEqual(validate_plan(Engine(cfg))["steps"][-1]["agent"],"review")

    def test_route_isolation(self):
        cfg = load("config/enterprise.toml")
        route = plugin("approved","1.0.0","Approved route","route","one")
        with self.assertRaises(ValueError):
            configure(cfg,{"approved":route})
        cfg["model"]["provider"]="managed"
        cfg["routing"]["routes"]=[{"id":"one"},{"id":"two"}]
        configure(cfg,{"approved":route})
        self.assertEqual(cfg["routing"]["routes"],[{"id":"one"}])
        with self.assertRaises(ValueError):
            configure(cfg,{"first":DEFAULTS[2]})
