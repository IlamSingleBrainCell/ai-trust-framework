"""Run with uvicorn examples.integrations.support:app while the sandbox is running."""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from aitrust.client import APIError, Client

app = FastAPI()
client = Client("http://127.0.0.1:8092", "sandbox")


class Request(BaseModel):
    question: str = Field(min_length=1,max_length=1200)


@app.post("/api/support")
def support(request: Request):
    try:
        return client.ask(request.question)
    except (APIError, OSError) as exc:
        raise HTTPException(502,"upstream unavailable") from exc
