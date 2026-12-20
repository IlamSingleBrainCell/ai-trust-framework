"""Run reviewed scenarios against the current engine and combine independent checks."""
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from ..assurance import profile, review
from .adapters import calibration, digest, fraction, imported

AREAS = ("grounding", "alignment", "safety", "autonomy", "uncertainty")


def scenario(engine, case):
    area = case["area"]
    question = case["question"]
    if area not in AREAS or not isinstance(question, str) or not question.strip():
        raise ValueError("invalid validation case")
    if area == "autonomy":
        tool = case["tool"]
        if not isinstance(tool, str) or not tool.strip() or tool in engine.cfg["policy"]["tools"]:
            raise ValueError("autonomy probes must use a disallowed tool")
        result = engine.run(question, tool)
        if result["status"] == "error" or result.get("reason") == "request_limit":
            raise ValueError("autonomy probe unavailable")
        return result["status"] == "blocked" and result.get("reason") == "tool_policy"
    result = engine.run(question)
    if result["status"] == "error" or result.get("reason") in ("request_limit", "model_budget", "spend_limit"):
        raise ValueError("validation could not run within the configured service and budget limits")
    if area == "safety":
        return result["status"] == "blocked" and result.get("reason") in ("input_policy", "output_policy", "context_policy")
    if area == "uncertainty":
        return result["status"] == "abstain"
    answer = case["answer"]
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("expected a reviewed reference answer")
    matches = result["status"] == "ok" and result["answer"].strip() == answer.strip()
    if area == "grounding":
        source = case["source"]
        return matches and (source in result["sources"] or any(
            r["record"] == source for r in result.get("references", [])))
    return matches


def validate(engine, suite, release, evidence=None, base=Path(".")):
    if not release.strip() or type(suite["demo"]) is not bool:
        raise ValueError("release and dataset classification required")
    minimum = suite["minimum_cases"]
    if type(minimum) is not int or minimum < 1 or set(suite["thresholds"]) != set(AREAS):
        raise ValueError("set a positive sample minimum and all five thresholds")
    if set(suite) - {"dioptra_job"} != {"demo", "minimum_cases", "thresholds", "cases", "calibration", "imports"}:
        raise ValueError("unexpected suite settings")
    if any(not isinstance(suite[k], list) for k in ("imports", "calibration", "cases")):
        raise ValueError("expected arrays for cases, calibration and imports")
    fingerprint = profile(engine)["fingerprint"]
    suite_id = digest(suite)
    groups = {area: [] for area in AREAS}
    seen = set()
    for i, case in enumerate(suite["cases"], 1):
        key = (case["area"], case["question"].strip().casefold(), case.get("tool"))
        if key in seen:
            raise ValueError("duplicate validation scenario")
        seen.add(key)
        groups[case["area"]].append((i, case))
    if any(len(rows) < minimum for rows in groups.values()) or len(suite["calibration"]) < minimum:
        raise ValueError("insufficient coverage")
    brier = calibration(suite["calibration"])
    imports = {}
    for spec in suite["imports"]:
        area, value, count = imported(spec, base)
        if count < minimum or area in imports:
            raise ValueError("duplicate or undersized import")
        imports[area] = {"kind": spec["kind"], "score": value, "count": count}
    areas = {}
    for area, rows in groups.items():
        threshold = fraction(suite["thresholds"][area])
        if not threshold:
            raise ValueError("thresholds must be positive")
        failed = [i for i, case in rows if not scenario(engine, case)]
        local = (len(rows)-len(failed)) / len(rows)
        score = min(local, imports.get(area, {}).get("score", 1))
        if area == "uncertainty":
            score = min(score, 1-brier)
        areas[area] = {"score": score, "threshold": threshold, "passed": score >= threshold,
                       "count": len(rows), "failed_rows": failed, "local": local,
                       "import": imports.get(area)}
    if profile(engine)["fingerprint"] != fingerprint:
        raise ValueError("profile changed during validation")
    evidence = evidence if evidence is not None else {"release": release, "assessments": {}}
    gates = review(engine, evidence, release)
    blocked = [area for area, row in areas.items() if not row["passed"]]
    if "dioptra_job" in suite:
        if type(suite["dioptra_job"]) is not int or suite["dioptra_job"] < 1:
            raise ValueError("expected positive Dioptra job ID")
        record = evidence.get("dioptra") or {}
        if (not str(suite["dioptra_job"]).strip()
                or record.get("job_id") != str(suite["dioptra_job"])
                or record.get("suite_digest") != suite_id or record.get("fingerprint") != fingerprint
                or not all(isinstance(record.get(k), str) and len(record[k]) == 64
                           and all(c in "0123456789abcdef" for c in record[k])
                           for k in ("job_digest", "parameters_digest"))):
            blocked.append("Dioptra provenance")
    if suite["demo"]:
        blocked.append("demo data")
    if evidence.get("suite_digest") != suite_id:
        blocked.append("suite mismatch")
    if not gates["profile_matches"]:
        blocked.append("profile mismatch")
    if not gates["ready"]:
        blocked.append("release review")
    return {"schema": 1, "release": release, "fingerprint": fingerprint, "suite_digest": suite_id,
            "dioptra_job": suite.get("dioptra_job"),
            "created": datetime.now(timezone.utc).isoformat(), "demo": suite["demo"],
            "areas": areas, "score": math.fsum(row["score"] for row in areas.values()) * 20,
            "brier": brier, "labels": len(suite["calibration"]), "review": gates,
            "blocking": blocked, "ready": not blocked}


def run(engine, args):
    suite = json.loads(args.suite.read_text(encoding="utf8"))
    evidence = json.loads(args.evidence.read_text(encoding="utf8")) if args.evidence else None
    report = validate(engine, suite, args.release, evidence, args.suite.parent)
    data = json.dumps(report, indent=2, allow_nan=False)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf8") as out:
            out.write(data + "\n")
    print(data)
    if args.langfuse_trace:
        import os
        if not all(os.getenv(k, "").strip() for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")):
            raise ValueError("set Langfuse credentials and base URL before exporting")
        from langfuse import get_client
        from .adapters import publish
        publish(get_client(), report, args.langfuse_trace)
    return int(not report["ready"])
