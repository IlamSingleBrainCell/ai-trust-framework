def encode(route, key, system, prompt, limit):
    headers = {"Authorization": "Bearer " + key} if key else {}
    return route["endpoint"], headers, {
        "model": route["name"], "stream": False, "options": {"num_predict": limit},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    }


def decode(data):
    answer = data["message"]["content"] if data.get("done_reason") != "length" else "UNKNOWN"
    return answer, data.get("prompt_eval_count"), data.get("eval_count")
