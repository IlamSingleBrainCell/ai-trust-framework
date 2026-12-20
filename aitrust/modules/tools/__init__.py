import json


def lookup(question, docs):
    return [d["id"] for d in docs]


def read_only(handler, question, docs):
    return json.dumps(handler(question, docs), ensure_ascii=False, allow_nan=False)


ADAPTERS = {"read_only": read_only}
