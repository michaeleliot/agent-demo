# Building agents from scratch in Python as a hosted service

In [Chapter 4](blog-post-chapter-4.md), we added users and resumable SQLite sessions to the Wikipedia researcher. Now we’ll host the API over HTTPS. We’ll deploy a free service first, then cover the storage configuration for a deployment that keeps sessions. A caller can send a question to `POST /run` and get the same answer and research trace we saw locally.

We’ll deploy one FastAPI service on Render. The service starts the Wikipedia MCP subprocess when it handles a research request and talks to it over standard input and output. The caller only needs the FastAPI URL and a service token.

## 1. Decide what the service exposes

The free Blueprint runs the [Chapter 5 app](chapter5/main.py), which reuses the session routes from Chapter 4. It leaves `GET /health` open so Render can check whether FastAPI responds without running the researcher. It requires Alice’s bearer token for `POST /run` and `GET /sessions`.

The app uses two secrets. `OPENROUTER_API_KEY` belongs on the server and is used for model calls. Render generates and stores `RESEARCH_API_TOKEN` in the service environment. The hosted app checks the caller’s bearer token directly against that value. Every authorized request uses `alice` as its session owner. SQLite stores the owner on each session, and the hosted app uses no SQLite user row or token hash.

**Sessions on the free service won’t survive a redeploy.** Render’s default filesystem is ephemeral. The environment token still works after a redeploy. Old session IDs return `404`. [Render persistent disks](https://render.com/docs/disks)

The API also gives each research request a 90-second deadline. Chapter 3’s search and model call limits still apply. The deadline covers elapsed time across the whole run, including retries and slow responses.

## 2. Deploy to Render

The repository’s [Render Blueprint](render.yaml) describes the web service. The build uses Chapter 3’s dependencies because the hosted app reuses its researcher and MCP server. The start command binds Uvicorn to the port Render supplies:

```sh
pip install -r chapter3/requirements.txt
python -m uvicorn chapter5.main:app --host 0.0.0.0 --port "$PORT"
```

### Push the project to GitHub

If the project is still local, create an empty private GitHub repository. From the project root, confirm that Git ignores `.env` and `.venv/`. Then stage the project files and review the staged filenames before committing.

```sh
git check-ignore .env .venv/
git add .gitignore README.md blog-post*.md requirements.txt chapter1 chapter2 chapter3 chapter4 chapter5 render.yaml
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

### Try the same conversation in Swagger

Open `/docs` on your Render service. Click **Authorize** and paste the value
of `RESEARCH_API_TOKEN` by itself. Under **POST /run**, click **Try it out**
and send the first question from Chapter 4:

```json
{"question":"Which planets do Europa and Enceladus orbit?"}
```

Copy the `session_id` from the response. Replace the example UUID below with
that ID, then submit the follow-up through **POST /run**:

```json
{
  "session_id": "00000000-0000-4000-8000-000000000000",
  "question": "Which one has water plumes?"
}
```

The follow-up response keeps the same session ID. The researcher uses the saved
turn to resolve which moons “one” refers to. Try **GET /sessions** to see the
session ID in Alice’s list. Requests to either route without a valid token
return `401`.

## 4. Deploy with persistent sessions

To retain sessions across deploys, create a paid Render web service with a persistent disk mounted
at `/var/data`. Render’s default filesystem is ephemeral, and only files under
the disk mount survive restarts and redeploys. A disk belongs to one service
instance. [Render persistent disks](https://render.com/docs/disks)

Use the same build command, start command, and health check. Set
`OPENROUTER_API_KEY`, a generated `RESEARCH_API_TOKEN`, and
`RESEARCH_DB_PATH=/var/data/sessions.sqlite3` in the service environment.
Authorize with the research token. After deployment,
start a session and reuse its ID on a follow-up. Redeploy and repeat the
follow-up with the same ID to verify that the history survived.

## 5. Know what happens when a dependency fails

The Chapter 3 retry handles a transient failure inside one lookup. The hosted service also needs to consider what happens across requests. If Wikipedia stays unavailable, every new request can trigger its own failed search and retry.

A circuit breaker can track repeated failures, temporarily skip calls to Wikipedia, and allow a probe after a cooldown. To cover multiple requests, keep that state outside the per-request MCP subprocess. One web process can hold it in memory. Multiple workers or instances need shared state if they should make the same decision about whether to call Wikipedia. This deployment uses the existing retry and the request deadline. A circuit breaker is a separate extension.
