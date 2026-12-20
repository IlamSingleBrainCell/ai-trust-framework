"""OpenAI, Azure OpenAI v1, Mistral and custom Chat Completions endpoints."""


def encode(route, key, system, prompt, limit):
    provider = route["provider"]
    headers = {"api-key": key} if provider == "azure_openai" else {"Authorization": "Bearer " + key}
    field = "max_completion_tokens" if provider in ("openai", "azure_openai") else "max_tokens"
    body = {"model": route["name"], field: limit, "messages": [
        {"role": "system", "content": system}, {"role": "user", "content": prompt}
    ]}
    return route["endpoint"], headers, body


def decode(data):
    usage = data.get("usage") or {}
    choice = data["choices"][0]
    answer = choice["message"].get("content")
    if choice.get("finish_reason") in ("content_filter", "length") or choice["message"].get("refusal"):
        answer = "UNKNOWN"
    return answer, usage.get("prompt_tokens"), usage.get("completion_tokens")
