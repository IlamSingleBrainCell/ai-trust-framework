def invoke(model, question, docs, settings):
    value = model(question, docs, settings)
    if not isinstance(value, str):
        raise ValueError("invalid provider response")
    return value


ADAPTERS = {"in_process": invoke}
