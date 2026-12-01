# Building agents from scratch in Python as a hosted service

In [Chapter 3](blog-post-chapter-3.md), we ran the Wikipedia researcher from a local terminal. Now we’ll deploy it as an HTTPS service. A caller can send a question to `POST /run` and get the same answer and research trace we saw locally.

We’ll deploy one FastAPI service on Render. The service starts the Wikipedia MCP subprocess when it handles a research request and talks to it over standard input and output. The caller only needs the FastAPI URL and a service token.

## 1. Decide what the service exposes

[The Chapter 4 app](chapter4/main.py) reuses the Chapter 3 handler. It leaves `GET /health` open so Render can check whether FastAPI responds without running the researcher. It requires a bearer token for `POST /run` before starting the MCP subprocess or making an OpenRouter call.

The app uses two secrets. `OPENROUTER_API_KEY` belongs on the server and is used for model calls. `RESEARCH_API_TOKEN` is what an authorized caller sends to our API. Keep both in environment variables.

The API also gives each research request a 90-second deadline. Chapter 3’s search and model call limits still apply. The deadline covers elapsed time across the whole run, including retries and slow responses.

## 2. Deploy to Render

The repository’s [Render Blueprint](render.yaml) describes the web service. The build uses Chapter 3’s dependencies because the hosted app reuses its researcher and MCP server. The start command binds Uvicorn to the port Render supplies:

```sh
pip install -r chapter3/requirements.txt
python -m uvicorn chapter4.main:app --host 0.0.0.0 --port "$PORT"
```

### Push the project to GitHub

If the project is still local, create an empty private GitHub repository. From the project root, confirm that Git ignores `.env` and `.venv/`. Then stage the project files and review the staged filenames before committing.

```sh
git check-ignore .env .venv/
git add .gitignore README.md blog-post*.md requirements.txt chapter1 chapter2 chapter3 chapter4 render.yaml
git diff --cached --name-only
git commit -m "Add Wikipedia researcher and Render deployment"
```

Replace `YOUR-ACCOUNT/YOUR-REPO` with your repository path. If `origin` already points to the desired repository, skip the first command. Use your branch name if it differs from `main`.

```sh
git remote add origin https://github.com/YOUR-ACCOUNT/YOUR-REPO.git
git push -u origin main
```

### Create the Blueprint in Render

1. Open the Render dashboard and choose **New → Blueprint**. Connect GitHub if prompted and grant Render access to the repository. [Render dashboard](https://dashboard.render.com/)
2. Select **Connect** next to the repo. Enter a Blueprint name, choose the branch you pushed, and use the default Blueprint path, `render.yaml`.
3. Check that the plan lists one Python web service on the **Free** plan. Enter your OpenRouter key for `OPENROUTER_API_KEY` when prompted. The Blueprint already sets `OPENROUTER_MODEL` to `openrouter/free` and asks Render to generate `RESEARCH_API_TOKEN`.
4. Click **Deploy Blueprint**. Open the newly created **wikipedia-researcher** service and watch its deploy logs. Once it goes live, copy the HTTPS URL shown on the service page.
5. Open **Environment** on that same service page and copy the generated `RESEARCH_API_TOKEN` for the next step. This is the token to send to `POST /run`.

[Render Blueprint setup](https://render.com/docs/infrastructure-as-code) · [Blueprint environment variables](https://render.com/docs/blueprint-spec#environment-variables)

## 3. Call the hosted API

Paste the HTTPS URL from the Render dashboard in place of the example URL, then check that the process is responding:

```sh
SERVICE_URL='https://your-service.onrender.com'
curl -fsS "$SERVICE_URL/health"
```

That returns `{"status":"ok"}`. Now set `RESEARCH_API_TOKEN` in your shell and send a research request:

```sh
curl -sS -w '\nHTTP %{http_code}\n' "$SERVICE_URL/run" \
  -H "Authorization: Bearer $RESEARCH_API_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"question":"Which planets do Europa and Enceladus orbit?"}'
```

The response includes the short answer and the search and skill trace. Send the same request without the authorization header and the API returns `401`. The health check tests FastAPI. The authenticated request tests the rest of the path through OpenRouter, MCP, and Wikipedia.

## 4. Know what happens when a dependency fails

The Chapter 3 retry handles a transient failure inside one lookup. The hosted service also needs to consider what happens across requests. If Wikipedia stays unavailable, every new request can trigger its own failed search and retry.

A circuit breaker can track repeated failures, temporarily skip calls to Wikipedia, and allow a probe after a cooldown. To cover multiple requests, keep that state outside the per-request MCP subprocess. One web process can hold it in memory. Multiple workers or instances need shared state if they should make the same decision about whether to call Wikipedia. This deployment uses the existing retry and the request deadline. A circuit breaker is a separate extension.
