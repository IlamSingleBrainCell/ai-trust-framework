"""Run from the project root with python -m examples.custom."""
from aitrust import Engine, Registry, load

def documents(question, settings):
    return [{"id":"guide", "text":"Demo policy"}] if "guide" in question else []

def summarize(question, documents, settings):
    return "Summary of " + documents[0]["text"]

plugins = Registry()
plugins.retrievers["custom"] = documents
plugins.models["summary"] = summarize
plugins.tools["count"] = lambda question, docs: len(docs)
cfg = load()
cfg["retrieval"]["provider"] = "custom"
cfg["model"]["provider"] = "summary"
cfg["operations"]["max_remote_calls"] = 1
cfg["policy"]["tools"] = ["count"]
app = Engine(cfg, plugins)
print(app.run("guide"))
print(app.run("guide", tool="count"))
