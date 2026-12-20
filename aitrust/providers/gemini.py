def encode(route, key, system, prompt, limit):
    url = route["endpoint"] + "/" + route["name"] + ":generateContent"
    return url, {"x-goog-api-key": key}, {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"maxOutputTokens": limit}
    }


def decode(data):
    usage = data.get("usageMetadata") or {}
    candidate = (data.get("candidates") or [{}])[0]
    parts = candidate.get("content", {}).get("parts", [])
    answer = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if candidate.get("finishReason", "STOP") != "STOP":
        answer = "UNKNOWN"
    return answer, usage.get("promptTokenCount"), usage.get("candidatesTokenCount")
