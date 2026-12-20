"""Cost and performance summaries over metadata only."""
from collections import Counter
from math import ceil
from statistics import mean

from ..modules.finops.report import events, summarize


def latency(values):
    if not values:
        return {}
    ordered = sorted(values)
    return {"mean_ms": round(mean(values), 2), "p95_ms": ordered[ceil(len(values)*.95)-1]}


def report(engine):
    records = [e for e in events(engine.cfg["operations"]["audit"], engine.selected["storage"])
               if "duration_ms" in e and e.get("event") != "security"]
    statuses = Counter(e["status"] for e in records)
    alerts = Counter(name for e in records for name in e.get("alerts", []))
    routes = summarize(records)
    for row in routes:
        times = [a["duration_ms"] for e in records for a in e.get("attempts", [])
                 if a["route"] == row["route"] and a["provider"] == row["provider"] and "duration_ms" in a]
        row.update(latency(times))
    budget = engine.ops.budget
    return {"requests": len(records), "statuses": statuses, "alerts": alerts,
            "error_rate": statuses["error"]/len(records) if records else 0,
            **latency([e["duration_ms"] for e in records]), "routes": routes,
            "budget": budget.snapshot() if budget else None}
