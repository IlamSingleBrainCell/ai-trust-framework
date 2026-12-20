def retrieve_then_answer(question, retrieve, respond):
    return respond(retrieve(question))


def grounded(question, retrieve, respond):
    docs = retrieve(question)
    if not docs:
        return {"status": "abstain", "reason": "no_sources"}
    return respond(docs)


ADAPTERS = {"standard": retrieve_then_answer, "grounded": grounded}
