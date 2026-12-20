"""Small synchronous workspace client, using only the standard library."""
import json
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener

from .knowledge import identifier
from .security.services import NoRedirect, validate_url


class APIError(Exception):
    def __init__(self, status):
        self.status = status
        super().__init__(f"AI Trust request failed (HTTP {status})")


class Client:
    def __init__(self, base_url, workspace, token=None, *, timeout=30):
        validate_url(base_url)
        self.url = base_url.rstrip("/") + "/v1/" + identifier(workspace)
        self._token = token
        self.timeout = timeout

    def _post(self, action, body):
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = "Bearer " + self._token
        req = Request(self.url + "/" + action, json.dumps(body).encode(), headers)
        try:
            return build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=self.timeout)
        except HTTPError as exc:
            exc.close()
            raise APIError(exc.code) from None

    def _json(self, action, **body):
        with self._post(action, body) as response:
            return json.load(response)

    def ask(self, question, *, tool=None):
        return self._json("ask", question=question, tool=tool)

    def stream(self, question, *, tool=None):
        with self._post("stream", {"question":question, "tool":tool}) as response:
            if response.headers.get_content_type() != "text/event-stream":
                raise ValueError("expected an event stream")
            for line in response:
                if line.startswith(b"data: "):
                    event = json.loads(line[6:])
                    yield event
                    if event["type"] == "done":
                        return
            raise EOFError("stream closed before done")

    def start(self, question):
        return self._json("start", question=question)

    def status(self, run_id):
        return self._json("status", run_id=run_id)

    def decide(self, run_id, approval_id, *, approve):
        if type(approve) is not bool:
            raise ValueError("explicit boolean decision required")
        return self._json("approve" if approve else "reject", run_id=run_id, approval_id=approval_id)
