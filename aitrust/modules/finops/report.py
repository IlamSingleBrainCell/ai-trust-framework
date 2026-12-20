"""Aggregate only managed gateway attempts from the current local audit store."""
import json
import sqlite3
from contextlib import closing
from decimal import Decimal


def events(path, storage):
    if storage not in ("jsonl", "sqlite"):
        raise ValueError("usage supports jsonl and sqlite only")
    if not path.is_file():
        return
    if storage == "jsonl":
        with path.open(encoding="utf-8") as source:
            for line in source:
                yield json.loads(line)
    else:
        try:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                for (payload,) in db.execute("SELECT payload FROM events"):
                    yield json.loads(payload)
        except sqlite3.Error as exc:
            raise ValueError("cannot read SQLite audit store") from exc


def summarize(records):
    totals = {}
    for event in records:
        for item in event.get("attempts", []):
            key = (item["provider"], item["route"])
            row = totals.setdefault(key, {
                "provider": key[0], "route": key[1], "attempts": 0, "errors": 0,
                "known_input_tokens": 0, "known_output_tokens": 0, "unknown_usage": 0,
                "unpriced_attempts": 0, "estimated_subtotal_usd": Decimal(0),
            })
            row["attempts"] += 1
            row["errors"] += item["status"] == "error"
            if item["input_tokens"] is None or item["output_tokens"] is None:
                row["unknown_usage"] += 1
            else:
                row["known_input_tokens"] += item["input_tokens"]
                row["known_output_tokens"] += item["output_tokens"]
            if item["estimated_usd"] is None:
                row["unpriced_attempts"] += 1
            else:
                row["estimated_subtotal_usd"] += Decimal(item["estimated_usd"])
    return [dict(row, estimated_subtotal_usd=str(row["estimated_subtotal_usd"]))
            for row in totals.values()]
