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


def profile(engine, mapping="trust/modules.json", catalog="trust/controls.json"):
    """Bind approval to config and knowledge content without copying secrets."""
    import hashlib
    controls = json.loads(Path(mapping).read_text(encoding="utf-8"))
    rows = json.loads(Path(catalog).read_text(encoding="utf-8"))["controls"]
    if (set(controls) != set(engine.selected)
            or not all(isinstance(v, list) and v for v in controls.values())
            or {key for keys in controls.values() for key in keys} != {row["id"] for row in rows}):
        raise ValueError("invalid module control mapping")
    cfg = {k: dict(v) for k, v in engine.cfg.items()}
    if not cfg.get("telemetry", {}).get("enabled"):
        cfg.pop("telemetry", None)
    if not cfg.get("security", {}).get("enabled"):
        cfg.pop("security", None)  # Preserve compatibility with V1.3 pending approvals.
    cfg["retrieval"]["source"] = (cfg.get("enterprise", {}).get("source_digest")
                                  or hashlib.sha256(cfg["retrieval"]["source"].read_bytes()).hexdigest())
    cfg["operations"]["audit"] = cfg["operations"]["audit"].name
    if "workflow" in cfg:
        cfg["workflow"]["journal"] = cfg["workflow"]["journal"].name
    knowledge = None
    if "knowledge" in cfg:
        cfg["knowledge"]["directory"] = cfg["knowledge"]["directory"].name
    if engine.index:
        knowledge = engine.index.summary(engine.index.read())
    signature = json.dumps([cfg, controls, rows, knowledge], sort_keys=True).encode()
    routes = [{"id": item["id"], "provider": item["provider"], "model": item["name"]}
              for item in cfg.get("routing", {}).get("routes", [])]
    return {"fingerprint": hashlib.sha256(signature).hexdigest(), "routes": routes, "knowledge": knowledge,
            "modules": {area: {"adapter": name, "controls": controls[area]}
                        for area, name in engine.selected.items()}}


def review(engine, evidence, release):
    current = profile(engine)
    result = assess(evidence, release)
    blocked = {key for gate in result["gates"] for key in gate["blocking_controls"]}
    result["profile_matches"] = current["fingerprint"] == evidence.get("fingerprint")
    result["blocked_modules"] = [
        area for area, item in current["modules"].items() if blocked.intersection(item["controls"])
    ]
    result["ready"] = result["ready"] and result["profile_matches"]
    return result
