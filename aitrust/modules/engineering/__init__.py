"""Evaluate a model revision on labelled, offline examples."""
import hashlib
import json


def benchmark(predict, cases, revision):
    if not revision.strip() or not cases:
        raise ValueError("revision and evaluation examples required")
    results = []
    for case in cases:
        result = predict(case["question"])
        passed = result["status"] == case["status"]
        if case["status"] == "ok":
            passed = (passed and bool(case["contains"]) and case["contains"] in result["answer"]
                      and (case["source"] in result["sources"] or any(
                          ref["record"] == case["source"] for ref in result.get("references", [])
                      )))
        results.append(bool(passed))
    fingerprint = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()
    return {"revision": revision, "dataset": fingerprint, "cases": len(results),
            "passed": sum(results), "failed_rows": [i for i, ok in enumerate(results, 1) if not ok]}


ADAPTERS = {"benchmark": benchmark}
