"""HTTP entry point for the Wikipedia researcher."""

import os
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, StringConstraints

from .agent import ModelResponseError, RunResult, WikipediaError, run_agent


app = FastAPI(title="Wikipedia Researcher")


class RunRequest(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/run")
async def run(request: RunRequest) -> RunResult:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="OpenRouter API key is missing.")

    model = os.getenv("OPENROUTER_MODEL", "openrouter/free")
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            return await run_agent(client, api_key, model, request.question)
    except WikipediaError as exc:
        raise HTTPException(status_code=502, detail="Wikipedia search failed.") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="OpenRouter timed out.") from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            detail = "OpenRouter rate limit reached."
            try:
                metadata = exc.response.json().get("error", {}).get("metadata") or {}
                provider = metadata.get("provider_name")
            except (ValueError, AttributeError):
                provider = None
            if isinstance(provider, str) and provider:
                detail = f"{provider} is rate-limiting requests for {model}. Try again shortly."
            raise HTTPException(status_code=429, detail=detail) from exc
        raise HTTPException(status_code=502, detail="OpenRouter rejected the request.") from exc
    except (httpx.RequestError, ModelResponseError) as exc:
        raise HTTPException(status_code=502, detail="OpenRouter returned no usable result.") from exc
