import hashlib
import json
import math
from urllib.request import Request, build_opener
from ..providers import NoRedirect
from ..modules.retrieval import tokens


def normalize(vector, dim):
    if len(vector) != dim or not all(type(n) in (float, int) and math.isfinite(n) for n in vector):
        raise ValueError("invalid embedding values or dimensions")
    length = math.hypot(*vector)
    if not length or not math.isfinite(length):
        raise ValueError("empty embedding")
    return [n / length for n in vector]


def hashed(texts, cfg):
    result = []
    for text in texts:
        vector = [0] * cfg["dimensions"]
        for word in tokens(text) or {text.casefold()}:
            bucket = int.from_bytes(hashlib.blake2s(word.encode(), digest_size=8).digest(), "big")
            vector[bucket % len(vector)] += 1
        result.append(vector)
    return result


def ollama(texts, cfg):
    body = {"model": cfg["embedding_model"], "input": texts, "truncate": False}
    req = Request(cfg["embedding_url"], json.dumps(body).encode(), {"Content-Type": "application/json"})
    with build_opener(NoRedirect).open(req, timeout=20) as response:
        raw = response.read(8_000_001)
    if len(raw) > 8_000_000:
        raise ValueError("oversized embedding response")
    return json.loads(raw)["embeddings"]


def embed(texts, provider, cfg):
    vectors = []
    for start in range(0, len(texts), 16):
        batch = texts[start:start+16]
        output = provider(batch, cfg)
        if len(output) != len(batch):
            raise ValueError("incomplete embedding response")
        vectors.extend(normalize(v, cfg["dimensions"]) for v in output)
    return vectors
