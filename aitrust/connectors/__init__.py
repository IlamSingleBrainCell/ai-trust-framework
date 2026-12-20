"""Approved text integrations. Model output never selects a target or operation."""
import asyncio
import json
import os
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

from ..providers import NoRedirect


def operation(spec, operation_id):
    """Restrict OpenAPI imports to one fixed path and one string field."""
    if not spec.get("openapi", "").startswith("3."):
        raise ValueError("OpenAPI 3 required")
    matches = [(path, verb, body) for path, methods in spec["paths"].items()
               for verb, body in methods.items() if verb in ("get", "post")
               and body.get("operationId") == operation_id]
    if len(matches) != 1:
        raise ValueError("expected one matching OpenAPI operation")
    path, method, body = matches[0]
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+", path) or ".." in path or "//" in path:
        raise ValueError("expected a fixed API path")
    if spec["paths"][path].get("parameters"):
        raise ValueError("path-level parameters unsupported")
    if method == "get":
        params = body["parameters"]
        if len(params) != 1 or params[0]["in"] != "query" or params[0]["schema"]["type"] != "string":
            raise ValueError("GET needs one string query parameter")
        field = params[0]["name"]
    else:
        schema = body["requestBody"]["content"]["application/json"]["schema"]
        if body.get("parameters") or schema["type"] != "object" or len(schema["properties"]) != 1:
            raise ValueError("POST needs one JSON property")
        field, item = next(iter(schema["properties"].items()))
        if item["type"] != "string":
            raise ValueError("expected a string property")
    return {"method": method.upper(), "path": path, "field": field}


def validate(conn):
    fields = {"mcp": {"tool", "field"}, "a2a": set(), "webhook": set(),
              "openapi": {"operation", "spec"}}
    kind = conn["kind"]
    if kind not in fields or set(conn) - (fields[kind] | {"kind", "endpoint", "key_env"}):
        raise ValueError("unknown connector or setting")
    if not fields[kind] <= conn.keys() or not all(isinstance(v, str) and v.strip() for v in conn.values()):
        raise ValueError("missing connector fields")
    url = urlsplit(conn["endpoint"])
    if (not url.hostname or url.username is not None or url.query or url.fragment
            or any(c.isspace() or c == chr(92) for c in conn["endpoint"])
            or not (url.scheme == "https" or (url.scheme == "http" and url.hostname in
                    {"localhost", "127.0.0.1", "::1"}))):
        raise ValueError("expected HTTPS or loopback HTTP without credentials or query")
    if "key_env" in conn and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", conn["key_env"]):
        raise ValueError("expected a credential variable name")


async def mcp_call(conn, text, headers, timeout):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    async with asyncio.timeout(timeout):
        async with httpx.AsyncClient(headers=headers, timeout=timeout, follow_redirects=False,
                                     trust_env=False) as client:
            async with streamable_http_client(conn["endpoint"], http_client=client) as (reader, writer, _):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    reply = await session.call_tool(conn["tool"], {conn["field"]: text})
                    if reply.isError:
                        raise ValueError("MCP tool failed")
                    return "\n".join(p.text for p in reply.content if p.type == "text")


def invoke(conn, text, key, timeout):
    headers = {"Idempotency-Key": key, "Accept": "application/json"}
    if "key_env" in conn:
        token = os.getenv(conn["key_env"])
        if not token:
            raise ValueError("missing connector credential")
        headers["Authorization"] = "Bearer " + token
    kind = conn["kind"]
    url = conn["endpoint"]
    if kind == "mcp":
        headers.pop("Accept")
        headers.pop("Idempotency-Key")
        return asyncio.run(mcp_call(conn, text, headers, timeout))
    if kind == "openapi":
        op = conn["binding"]
        url = url.rstrip("/") + op["path"]
        payload = {op["field"]: text}
        if op["method"] == "GET":
            url += "?" + urlencode(payload)
            payload = None
    elif kind == "a2a":
        headers["A2A-Version"] = "1.0"
        payload = {"message": {"messageId": key, "role": "ROLE_USER", "parts": [{"text": text}]}}
    elif kind == "webhook":
        payload = {"text": text, "event_id": key}
    else:
        raise ValueError("unsupported connector")
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    with build_opener(NoRedirect).open(Request(url, data, headers), timeout=timeout) as response:
        raw = response.read(65537)
    if len(raw) > 65536:
        raise ValueError("response too large")
    if not raw and kind == "webhook":
        return "accepted"
    result = json.loads(raw)
    if kind == "a2a":
        message = result["message"]
        if message["role"] != "ROLE_AGENT":
            raise ValueError("expected an immediate agent reply")
        return "\n".join(p["text"] for p in message["parts"] if "text" in p)
    return json.dumps(result, ensure_ascii=False, allow_nan=False)
