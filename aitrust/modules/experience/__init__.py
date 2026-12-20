def answer(text, docs):
    return {"status": "ok", "answer": text, "sources": [d["id"] for d in docs]}


def numbered(text, docs):
    return {**answer(text, docs), "citations": [
        {"number": index, "id": doc["id"]} for index, doc in enumerate(docs, 1)
    ]}


ADAPTERS = {"plain": answer, "numbered": numbered}
