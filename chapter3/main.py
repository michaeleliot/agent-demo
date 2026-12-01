"""FastAPI entry point for the MCP Wikipedia researcher."""

import os

import httpx
from fastapi import FastAPI, HTTPException
from mcp.shared.exceptions import McpError

from chapter1.agent import ModelResponseError
from chapter1.main import RunRequest
from .agent import ResearchResult, research


app = FastAPI(title="Wikipedia Researcher with Rules, Skills, and Hooks")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/run")
async def run(request: RunRequest) -> ResearchResult:
    return await run_with_history(request.question)


async def run_with_history(
    question: str, *, history: tuple[tuple[str, str], ...] = (),
) -> ResearchResult:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="OpenRouter API key is missing.")
    model = os.getenv("OPENROUTER_MODEL", "openrouter/free")
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            return await research(client, api_key, model, question, history=history)
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="OpenRouter timed out.") from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            raise HTTPException(status_code=429, detail="OpenRouter rate limit reached.") from exc
        raise HTTPException(status_code=502, detail="OpenRouter rejected the request.") from exc
    except (httpx.RequestError, ModelResponseError) as exc:
        raise HTTPException(status_code=502, detail="OpenRouter returned no usable result.") from exc
    except McpError as exc:
        raise HTTPException(status_code=502, detail="Wikipedia MCP request failed.") from exc
