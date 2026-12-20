import json


def validate(records):
    if not isinstance(records, list):
        raise ValueError("expected an array of documents")
    ids = set()
    clean = []
    for row in records:
        if (not isinstance(row, dict) or not isinstance(row.get("id"), str)
                or not row["id"].strip() or row["id"] in ids
                or not isinstance(row.get("text"), str) or not row["text"].strip()):
            raise ValueError("invalid or duplicate knowledge record")
        ids.add(row["id"])
        clean.append({"id": row["id"], "text": row["text"]})
    return clean


def read_json(path):
    return validate(json.loads(path.read_text(encoding="utf-8")))


def read_lines(path):
    with path.open(encoding="utf-8") as stream:
        return validate([json.loads(line) for line in stream if line.strip()])


ADAPTERS = {"json": read_json, "jsonl": read_lines}
