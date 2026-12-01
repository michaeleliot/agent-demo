"""Hosted session API with a single environment-backed user."""

import os
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from chapter3.main import health
from chapter4.main import SessionRequest, SessionResult, list_sessions, run as run_session


app = FastAPI(title="Wikipedia Research Service")
app.get("/health")(health)
bearer = HTTPBearer(auto_error=False)


def require_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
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
    return "alice"


@app.get("/sessions")
def sessions(user_id: Annotated[str, Depends(require_token)]) -> list[str]:
    return list_sessions(user_id)


@app.post("/run")
async def run(request: SessionRequest, user_id: Annotated[str, Depends(require_token)]) -> SessionResult:
    return await run_session(request, user_id)
