# Building agents from scratch with users and sessions

In [Chapter 3](blog-post-chapter-3.md), every request to the Wikipedia researcher began with an empty conversation. In this chapter we’ll give each caller a stable identity and let them resume a conversation. “Which one has water plumes?” can then refer to the moons we discussed on the previous turn.

## 1. Identify the caller

[The Chapter 4 API](chapter4/main.py) uses FastAPI’s `HTTPBearer` security dependency. It extracts the token from the `Authorization: Bearer <token>` header and adds the **Authorize** button to the interactive API docs. Our `current_user` dependency hashes the token, looks up that hash in SQLite, and returns the matching user ID. The database stores only a SHA-256 hash of each randomly generated token. You can rotate a token while keeping the same ID and retaining that user’s sessions.

The client supplies a question and, optionally, a session ID. Python derives the owner from the bearer token and checks ownership before loading history. A session ID belonging to another user gets the same `404` as an unknown session ID.

Here’s the core of `current_user`. FastAPI calls it as a dependency before running the route:

```python
bearer = HTTPBearer(auto_error=False)


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials is not None:
        user_id = SessionStore.from_env().user_for_token(credentials.credentials)
        if user_id is not None:
            return user_id
    raise HTTPException(
        status_code=401,
        detail="Invalid or missing bearer token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
```

## 2. Save the conversation

[The SQLite store](chapter4/store.py) has three tables. A user row holds their stable ID and token hash. A session row holds its ID, owner, and revision. A turn row holds the question and answer in order. A request without a session ID creates a session when its research run returns. A request with an ID loads the ten most recent turns and includes them as user and assistant messages before the new question. All saved turns remain in SQLite.

We keep the database transaction short. Python reads the current revision and closes the connection before calling the model. When the run returns, it appends the turn only if the revision still matches. If two requests used the same history, the first write wins and the other request gets `409`. Retrying the turn loads the updated history.

The schema stores users, their sessions, and the turns in each session:

```sql
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS turns (
    session_id TEXT NOT NULL REFERENCES sessions(id),
    number INTEGER NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    PRIMARY KEY (session_id, number)
);
```

When resuming, the store selects the session by both ID and owner. When saving, this update checks the revision and owner in the same statement. The update and turn insert run in one transaction:

```python
updated = db.execute(
    """UPDATE sessions SET revision = revision + 1
       WHERE id = ? AND user_id = ? AND revision = ?""",
    (session_id, user_id, revision),
)
if updated.rowcount != 1:
    raise SessionChanged

db.execute(
    "INSERT INTO turns (session_id, number, question, answer) VALUES (?, ?, ?, ?)",
    (session_id, revision + 1, question, answer),
)
```

## 3. Pass saved turns into the agent loop

Here’s the FastAPI handler with timeout and exception handling left out. SQLite calls run in worker threads so the async handler can still serve other requests:

```python
class SessionRequest(RunRequest):
    session_id: UUID | None = None


@app.post("/run")
async def run(
    request: SessionRequest, user_id: Annotated[str, Depends(current_user)]
) -> SessionResult:
    store = SessionStore.from_env()
    session_id = str(request.session_id) if request.session_id is not None else None
    revision, history = 0, ()
    if session_id is not None:
        revision, history = await asyncio.to_thread(store.load, user_id, session_id)

    result = await run_with_history(request.question, history=history)
    session_id = await asyncio.to_thread(
        store.append, user_id, session_id, revision, request.question, result.answer,
    )
    return SessionResult(session_id=session_id, **result.model_dump())
```

The loaded history reaches the existing loop in [`chapter3/agent.py`](chapter3/agent.py). It goes after the system message and before the new question:

```python
for earlier_question, earlier_answer in history:
    messages.extend([
        {"role": "user", "content": earlier_question},
        {"role": "assistant", "content": earlier_answer},
    ])
messages.append({"role": "user", "content": question})
```

When the user asks “Which one has water plumes?”, the model sees the previous question about Europa and Enceladus and the answer it gave.

## 4. Start and resume a session

With `OPENROUTER_API_KEY` in your local `.env`, run from the repository root.
The command `.venv/bin/python -m chapter4.users alice` runs the token setup
script for the user ID `alice`. It generates a random bearer token, stores
its SHA-256 hash under `alice` in SQLite, and prints the token to your
terminal. Copy that printed value for Swagger. Running the command again
replaces Alice’s token and preserves her sessions.

```sh
.venv/bin/python -m pip install -r chapter3/requirements.txt
set -a
. ./.env
set +a
.venv/bin/python -m chapter4.users alice
.venv/bin/python -m uvicorn chapter4.main:app --reload
```

Open [the local API docs](http://127.0.0.1:8000/docs), click **Authorize**, and paste Alice’s token. Send this to `POST /run`:

```json
{"question":"Which planets do Europa and Enceladus orbit?"}
```

Copy `session_id` from the response and send it back with the follow-up:

```json
{
  "session_id": "00000000-0000-4000-8000-000000000000",
  "question": "Which one has water plumes?"
}
```

Replace the example UUID with the returned ID. `GET /sessions` lists the IDs owned by the caller. Stop and restart the server, then send another question with the same ID to see that the conversation is still there.

## 5. Keep sessions across restarts

Locally, SQLite writes to `.research-data/sessions.sqlite3`. You can set
`RESEARCH_DB_PATH` to choose where it lives. In [Chapter 5](blog-post-chapter-5.md),
we’ll see where that file needs to live when the API runs on a hosting platform.
