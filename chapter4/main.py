"""Hosted HTTP entry point for the Chapter 3 researcher."""

import asyncio
import os
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from chapter1.main import RunRequest
from chapter3.agent import ResearchResult
from chapter3.main import health, run as run_research


app = FastAPI(title="Wikipedia Research Service")
app.get("/health")(health)
bearer = HTTPBearer(auto_error=False)
RUN_TIMEOUT_SECONDS = 90


def require_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    expected = os.getenv("RESEARCH_API_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="Research service token is missing.")
    if credentials is None or not compare_digest(
        credentials.credentials.encode(), expected.encode()
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


@app.post("/run", dependencies=[Depends(require_token)])
async def run(request: RunRequest) -> ResearchResult:
    try:
        return await asyncio.wait_for(run_research(request), timeout=RUN_TIMEOUT_SECONDS)
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Research run timed out.") from exc
