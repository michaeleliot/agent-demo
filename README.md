# Build agents from scratch

- [Chapter 1](blog-post.md) runs a fixed research loop in `chapter1/`.
- [Chapter 2](blog-post-chapter-2.md) lets the model decide when to search.
  The FastAPI app and MCP server live in `chapter2/`.
- [Chapter 3](blog-post-chapter-3.md) adds tool-specific rules, a loadable
  comparison skill, and search hooks in `chapter3/`.

## Run locally

Use Python 3.10 or newer and an [OpenRouter API key](https://openrouter.ai/keys).
Set `OPENROUTER_API_KEY` in your shell, then run:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn chapter1.main:app --reload
```

The default model is `openrouter/free`, which can route each call to a different
free model. To use the same model throughout the walkthrough, set
`OPENROUTER_MODEL` to an available `:free` model. See the [OpenRouter free model catalog](https://openrouter.ai/collections/free-models).

To run Chapter 2 instead, use a model that supports tool calling and run these
commands from the repository root. The API starts its MCP server automatically.

```sh
python -m pip install -r chapter2/requirements.txt
python -m uvicorn chapter2.main:app --reload
```

To run Chapter 3, use the same environment setup and run:

```sh
python -m pip install -r chapter3/requirements.txt
python -m uvicorn chapter3.main:app --reload
```

## Send a request

```sh
curl -sS http://127.0.0.1:8000/run \
  -H 'Content-Type: application/json' \
  -d '{"question":"Which planets do Europa and Enceladus orbit?"}'
```

Chapter 1 returns the latest `search_query`, accumulated Wikipedia `results`,
the `answer`, verification `status`, `model_calls`, and a `rounds` trace. The
trace shows each query, its hits, and its verdict. If the budget runs out before
a summary passes verification, the status is `insufficient_evidence`. Chapter 2 returns an answer, status, model call count,
and a trace of the searches the model requested. Chapter 3 also reports loaded
skills and search hook events.

## Deploy on Render

Connect the repository to a Python Web Service on Render. Use
`pip install -r requirements.txt` as the build command and
`uvicorn chapter1.main:app --host 0.0.0.0 --port $PORT` as the start command. Add
`OPENROUTER_API_KEY` as a server environment variable and set the health check
path to `/health`. Replace the local URL in the curl example with the service URL.
Each request uses the server's OpenRouter quota.

For Chapter 2, install from `chapter2/requirements.txt` and use
`chapter2.main:app` as the Uvicorn app.

## Run Chapter 4

[Chapter 4](blog-post-chapter-4.md) adds individual bearer tokens and resumable
SQLite sessions. Issue a token with `python -m chapter4.users alice` and start
`chapter4.main:app` from the repository root. The post shows how to start, resume, and list sessions.

## Host Chapter 5

[Chapter 5](blog-post-chapter-5.md) covers hosting on Render. The free Blueprint
starts `chapter5.main:app`, which authenticates with `RESEARCH_API_TOKEN` and
uses Alice as the session owner. Free-tier sessions are lost on redeploy. The
chapter also shows how to keep them on a persistent disk.
