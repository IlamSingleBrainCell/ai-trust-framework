"""Common question contract for the isolated developer server and workspace API."""
import json

from fastapi import Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ConfigDict, Field


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    question: str = Field(min_length=1, examples=["shipping"])
    tool: str | None = None


class Answer(BaseModel):
    model_config = ConfigDict(extra="allow")
    status: str
    trace: str
    answer: str | None = None
    sources: list[str] | None = None
    reason: str | None = None


def frames(result):
    def frame(event):
        return "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"

    # Only send approved output. Never forward unchecked provider deltas.
    if result["status"] == "ok":
        text = result["answer"]
        for offset in range(0, len(text), 24):
            yield frame({"type":"delta","text":text[offset:offset+24]})
    metadata = {k:v for k,v in result.items() if k != "answer"}
    yield frame({"type":"done","result":metadata})


def questions(app, invoke, *, authenticated):
    deps = [Depends(HTTPBearer(auto_error=False))] if authenticated else []
    errors = {503: {"description":"Provider unavailable"}}
    if authenticated:
        errors.update({401:{"description":"Invalid token"},403:{"description":"Access denied"},
                       429:{"description":"Daily quota exhausted"}})

    @app.post("/v1/{workspace}/ask", dependencies=deps, responses=errors, response_model=Answer)
    def ask(workspace: str, body: Question, request: Request):
        """Return the validated answer, sources and request trace."""
        result = invoke(workspace, request, body.model_dump(exclude_none=True))
        return JSONResponse(result, status_code=503 if result["status"] == "error" else 200)

    @app.post("/v1/{workspace}/stream", dependencies=deps, response_class=StreamingResponse,
              responses={**errors,200:{"description":"Validated delta events followed by done",
                                       "content":{"text/event-stream":{"schema":{"type":"string"}}}}})
    def stream(workspace: str, body: Question, request: Request):
        """Stream approved text only. Blocked and abstaining results have no text events."""
        result = invoke(workspace, request, body.model_dump(exclude_none=True))
        if result["status"] == "error":
            return JSONResponse(result, status_code=503)
        return StreamingResponse(frames(result), media_type="text/event-stream",
                                 headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})
