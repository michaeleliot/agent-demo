from pathlib import Path
import json
import threading
import uuid
import os
import shlex
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

if Path(".env").exists():
    for line in Path(".env").read_text().splitlines():
        k, _, v = line.partition("=")
        if (
            k in ("AWS_REGION", "AWS_BEARER_TOKEN_BEDROCK", "MERIDIAN_MODEL")
            and v.strip()
        ):
            os.environ.setdefault(k, shlex.split(v)[0])
from .runtime import BASE, MODEL, REGION, Run, files
from . import dream
from .company import TASKS, CASES, seed, directory
from .evaluation import score

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)
lock = threading.Lock()
active = None
dreaming = False
queue = []
if not (BASE / "reference").exists():
    seed(BASE / "reference", "A")
people = directory(BASE / "reference")


def start():
    global active
    active = queue.pop(0)
    threading.Thread(target=worker, args=(active,), daemon=True).start()


def worker(run):
    global active
    run.run()
    with lock:
        active = None
        if queue:
            start()


def history():
    rows = []
    for p in sorted(
        (BASE / "runs").glob("*/state.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    ):
        s = json.loads(p.read_text())
        if s["status"] == "running" and (not active or s["id"] != active.id):
            if (s.get("pending") or {}).get("kind") == "learning" and s.get("answer"):
                s["memory_changes"] = s["pending"]["payload"]
                s.update(status="archived", pending=None)
            else:
                s.update(status="interrupted", pending=None)
        if s["arm"] in ("fresh", "experienced") and s["status"] == "complete":
            s["score"] = score(s)
        rows.append(s)
    return rows


@app.get("/")
def index():
    return HTMLResponse(Path(__file__).with_name("index.html").read_text())


@app.get("/state")
def state():
    with lock:
        rows = history()
        return dict(
            tasks=TASKS,
            dreaming=dreaming,
            draft=dream.pending(BASE),
            handbook=dream.shared(BASE),
            colleague=files(BASE / "agent-b"),
            delegated=(BASE / "identity-review.json").exists(),
            people=people,
            model=MODEL,
            configured=bool(os.getenv("AWS_BEARER_TOKEN_BEDROCK")),
            active=active.id if active else None,
            history=rows,
            workspace=files(BASE / "workspace"),
            docs=files(BASE / "reference" / "docs"),
            staged=active.view() if active else {},
        )


@app.post("/action")
def action(body: dict, request: Request):
    global dreaming
    if request.headers.get("x-meridian") != "1":
        raise HTTPException(403)
    if body.get("op") == "dream":
        with lock:
            if active or dreaming or dream.pending(BASE):
                raise HTTPException(409, "Finish the active run or review the pending draft first.")
            if body.get("confirm") is not True:
                raise HTTPException(400, "Confirm sharing the notes with Bedrock.")
            dreaming = True
        try:
            dream.draft(BASE, MODEL, REGION)
            return {}
        except Exception as exc:
            raise HTTPException(400, f"Draft failed ({type(exc).__name__}). Handbook unchanged.") from exc
        finally:
            with lock:
                dreaming = False
    with lock:
        try:
            op = body["op"]
            if op == "respond":
                active.respond(
                    body["ticket"], body["user"], body["decision"], body["text"]
                )
                return {}
            if active or dreaming:
                raise ValueError("Finish the current run first")
            if op == "publish":
                dream.publish(BASE, body["ticket"], body["text"])
                return {}
            if op == "discard":
                if (dream.pending(BASE) or {}).get("id") != body["ticket"]:
                    raise ValueError("Draft changed")
                (BASE / "dreams" / "pending.json").unlink()
                return {}
            if op == "revoke":
                if body["user"] != "E03":
                    raise ValueError("Select Identity to revoke")
                (BASE / "identity-review.json").unlink(missing_ok=True)
                return {}
            if op == "reset":
                archive = BASE / "archive" / uuid.uuid4().hex
                archive.mkdir(parents=True)
                for k in ["runs", "workspace", "agent-b", "organization", "dreams", "identity-review.json"]:
                    if (BASE / k).exists():
                        (BASE / k).rename(archive / k)
                return {}
            user = body["user"]
            if user not in people:
                raise ValueError("Unknown employee")
            if op == "pair":
                case = body["case"]
                if case not in CASES:
                    raise ValueError("Unknown case")
                rows = history()
                if not all(
                    any(
                        r["arm"] == "practice"
                        and r["task"] == t
                        and r["status"] == "complete"
                        for r in rows
                    )
                    for t in TASKS[:-1]
                ):
                    raise ValueError("Complete the first four assignments first.")
                if any(
                    r["arm"] == "practice"
                    and (
                        r["task"] == TASKS[-1]
                        or r["task"].startswith(
                            "We've received an observation that several terminated employees"
                        )
                    )
                    and (r.get("memory_saved") or r.get("confirmed"))
                    for r in rows
                ):
                    raise ValueError(
                        "Final assignment knowledge already saved. Reset and repeat onboarding before comparison."
                    )
                pair = uuid.uuid4().hex
                for arm, mem in [
                    ("fresh", {}),
                    ("experienced", files(BASE / "workspace")),
                ]:
                    run = Run(BASE, TASKS[-1], user, case=case, arm=arm, memory=mem)
                    run.state["pair"] = pair
                    queue.append(run)
            elif op == "diagnostic" and body["task"].strip():
                queue.append(
                    Run(BASE, body["task"], user, body["examples"], arm="diagnostic")
                )
            elif op == "colleague" and body["task"].strip():
                queue.append(Run(BASE, body["task"], user, arm="colleague"))
            elif op == "run" and body["task"].strip():
                queue.append(Run(BASE, body["task"], user, body["examples"]))
            else:
                raise ValueError("Enter an assignment")
            start()
            return {}
        except (KeyError, TypeError, AttributeError, ValueError) as e:
            raise HTTPException(400, str(e))


@app.get("/demo")
def demo():
    return RedirectResponse("/#demo")
