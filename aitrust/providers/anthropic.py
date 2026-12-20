def encode(route, key, system, prompt, limit):
    return route["endpoint"], {"x-api-key": key, "anthropic-version": "2023-06-01"}, {
        "model": route["name"], "system": system, "max_tokens": limit,
        "messages": [{"role": "user", "content": prompt}]
    }


def decode(data):
    usage = data.get("usage") or {}
    answer = "".join(part["text"] for part in data["content"] if part["type"] == "text")
    if data.get("stop_reason") in ("refusal", "max_tokens"):
        answer = "UNKNOWN"
    return answer, usage.get("input_tokens"), usage.get("output_tokens")
