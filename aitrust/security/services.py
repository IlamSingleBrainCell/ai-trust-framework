"""Small JSON clients for trusted, administrator-selected services."""
import json
import os
import re
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class Unavailable(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def validate_url(url):
    target = urlsplit(url)
    local = target.hostname in {"localhost", "127.0.0.1", "::1"}
    if (not target.hostname or target.username is not None or target.query or target.fragment
            or not (target.scheme == "https" or local and target.scheme == "http")):
        raise ValueError("use HTTPS or loopback HTTP for security services")


def exchange(url, timeout, payload=None, headers=None):
    validate_url(url)
    try:
        data = None if payload is None else json.dumps(payload).encode()
        req = Request(url, data, {"Content-Type": "application/json", **(headers or {})})
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=timeout) as response:
            body = response.read(1048577)
            if response.status != 200 or len(body) > 1048576:
                raise ValueError
            return json.loads(body)
    except Exception:
        raise Unavailable("security service unavailable") from None


def checkpoint_key(cfg):
    import base64
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        if cfg["vault_url"]:
            token = os.environ[cfg["vault_token_env"]]
            if not token.strip():
                raise ValueError
            result = exchange(cfg["vault_url"], cfg["timeout_seconds"],
                              headers={"X-Vault-Token": token})
            key = result["data"]["data"]["checkpoint_key"]
        else:
            key = os.environ[cfg["checkpoint_key_env"]]
        raw = base64.b64decode(key, validate=True)
        if len(raw) != 32:
            raise ValueError
        return AESGCM(raw)
    except Exception:
        raise Unavailable("checkpoint key unavailable") from None


EMAIL = re.compile(r"[^\s@<>\x22]+@[^\s@<>\x22]+\.[a-zA-Z]{2,}")


def redact(cfg, value):
    if not isinstance(value, str) or not cfg["enabled"]:
        return value
    url = cfg["presidio_url"]
    if not url:
        return EMAIL.sub("[REDACTED]", value)
    matches = exchange(url, cfg["timeout_seconds"], {"language": "en", "text": value})
    if not isinstance(matches, list):
        raise Unavailable("invalid analyzer response")
    spans = []
    for item in matches:
        if not isinstance(item, dict):
            raise Unavailable("invalid analyzer response")
        start, end = item.get("start"), item.get("end")
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(value):
            raise Unavailable("invalid analyzer span")
        spans.append((start, end))
    parts, cursor = [], 0
    for start, end in sorted(spans):
        if start >= cursor:
            parts.extend([value[cursor:start], "[REDACTED]"])
        cursor = max(cursor, end)
    return EMAIL.sub("[REDACTED]", "".join(parts) + value[cursor:])
