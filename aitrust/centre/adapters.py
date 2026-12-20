"""Small data bridges. Evaluators run in their own environments."""
import json
import math
from hashlib import sha256
from pathlib import Path


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def fraction(x):
    if type(x) not in (int, float) or not 0 <= x <= 1:
        raise ValueError("expected a finite value between zero and one")
    return x


def calibration(rows):
    from sklearn.metrics import brier_score_loss
    probabilities = [fraction(row["probability"]) for row in rows]
    labels = [row["correct"] for row in rows]
    if any(type(label) is not bool for label in labels) or set(labels) != {True, False}:
        raise ValueError("calibration requires both correct and incorrect boolean labels")
    return float(brier_score_loss(labels, probabilities, pos_label=True))


def imported(spec, base):
    path = (base / spec["file"]).resolve()
    if not path.is_relative_to(base.resolve()):
        raise ValueError("import outside suite directory")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError("evaluation artifact digest mismatch")
    data = json.loads(raw)
    kind = spec["kind"]
    if kind == "ragas":
        values = [fraction(row["faithfulness"]) for row in data]
        area = "grounding"
    elif kind == "inspect":
        if data["status"] != "success" or any(row.get("error") for row in data["samples"]):
            raise ValueError("incomplete Inspect run")
        values = [fraction(sample["scores"][spec["scorer"]]["value"]) for sample in data["samples"]]
        area = "alignment"
    elif kind == "promptfoo":
        values = [row["success"] for row in data["results"]["results"]]
        if any(type(v) is not bool for v in values):
            raise ValueError("expected boolean Promptfoo results")
        area = "safety"
    else:
        raise ValueError("unknown evaluation format")
    if not values:
        raise ValueError("empty evaluation artifact")
    return area, math.fsum(values) / len(values), len(values)


def dioptra_record(jobs, job_id, suite, fingerprint):
    """Use a configured Dioptra jobs client returning JSON dictionaries."""
    job = jobs.get_by_id(job_id)
    params = jobs.get_parameters(job_id)
    if not job or not isinstance(job, dict) or not isinstance(params, (dict, list)):
        raise ValueError("expected JSON job metadata and parameters")
    return {"job_id": str(job_id), "job_digest": digest(job), "parameters_digest": digest(params),
            "suite_digest": digest(suite), "fingerprint": fingerprint}


def publish(client, report, trace_id):
    """Attach aggregate values only to a caller-selected Langfuse trace."""
    if not isinstance(trace_id, str) or not trace_id.strip():
        raise ValueError("provide a trace ID")
    scores = {"trust": report["score"] / 100, **{a: r["score"] for a, r in report["areas"].items()}}
    for name, value in scores.items():
        client.create_score(trace_id=trace_id, name="aitrust-"+name, value=value, data_type="NUMERIC")
    client.flush()
