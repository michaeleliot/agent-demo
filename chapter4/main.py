"""Authenticated research API with durable, user-owned sessions."""

import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from chapter1.main import RunRequest
from chapter3.agent import ResearchResult
from chapter3.main import health, run_with_history
from .store import SessionChanged, SessionNotFound, SessionStore


app = FastAPI(title="Wikipedia Research Sessions")
app.get("/health")(health)
bearer = HTTPBearer(auto_error=False)
RUN_TIMEOUT_SECONDS = 90


class SessionRequest(RunRequest):
    session_id: UUID | None = None


class SessionResult(ResearchResult):
    session_id: UUID


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials is not None:
        user_id = SessionStore.from_env().user_for_token(credentials.credentials)
        if user_id is not None:
            return user_id
    raise HTTPException(
        status_code=401, detail="Invalid or missing bearer token.",
        headers={"WWW-Authenticate": "Bearer"},
    )


@app.get("/sessions")
def list_sessions(user_id: Annotated[str, Depends(current_user)]) -> list[str]:
    return SessionStore.from_env().list_sessions(user_id)


@app.post("/run")
async def run(request: SessionRequest, user_id: Annotated[str, Depends(current_user)]) -> SessionResult:
    store = SessionStore.from_env()
    session_id = str(request.session_id) if request.session_id is not None else None
    revision, history = 0, ()
    if session_id is not None:
        try:
            revision, history = await asyncio.to_thread(store.load, user_id, session_id)
        except SessionNotFound as exc:
            raise HTTPException(status_code=404, detail="Session not found.") from exc

    try:
        result = await asyncio.wait_for(
            run_with_history(request.question, history=history), timeout=RUN_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Research run timed out.") from exc

    try:
        session_id = await asyncio.to_thread(
            store.append, user_id, session_id, revision, request.question, result.answer,
        )
    except SessionChanged as exc:
        raise HTTPException(status_code=409, detail="Session changed. Retry the turn.") from exc
    return SessionResult(session_id=session_id, **result.model_dump())
