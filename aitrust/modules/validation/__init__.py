def answered(text, docs):
    return isinstance(text, str) and bool(text.strip()) and text.strip() != "UNKNOWN"


def verbatim(text, docs):
    return answered(text, docs) and any(text.strip() == row["text"].strip() for row in docs)


ADAPTERS = {"answered": answered, "verbatim": verbatim}
