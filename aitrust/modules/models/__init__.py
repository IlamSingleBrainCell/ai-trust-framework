def extractive(question, docs, model):
    return " ".join(d["text"] for d in docs)


def first(question, docs, model):
    return docs[0]["text"] if docs else "UNKNOWN"
