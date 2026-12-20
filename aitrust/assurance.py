import json
from pathlib import Path


def assess(evidence, release, catalog="trust/controls.json"):
    data = json.loads(Path(catalog).read_text(encoding="utf-8"))
    expected = {f"{prefix}-{n:02}" for prefix in ("TDI","ABS","GCA","CA","UER") for n in range(1,7)}
    rows = data["controls"]
    if (len(rows) != 30 or {c["id"] for c in rows} != expected or
            len(data["gates"]) != 6 or {c["gate"] for c in rows} != set(range(1,7))):
        raise ValueError("incomplete control catalog")
    if not release.strip() or evidence["release"] != release:
        raise ValueError("release mismatch")
    results = []
    for number, name in enumerate(data["gates"], 1):
        missing = []
        for c in rows:
            if c["gate"] != number:
                continue
            record = evidence["assessments"].get(c["id"], {})
            if record.get("status") != "pass" or not all(
                isinstance(record.get(k), str) and record[k].strip() for k in ("reviewer","evidence")
            ):
                missing.append(c["id"])
        results.append({"gate": name, "blocking_controls": missing})
    return {"release": release, "ready": not any(x["blocking_controls"] for x in results), "gates": results}
