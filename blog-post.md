# Building agents from scratch in Python

## 1. What we’re building

In the first post of this series, we’ll build a Wikipedia researcher that can run several searches in one HTTP request. We’ll start with a FastAPI endpoint that echoes a request, then make one model call through OpenRouter. Finally, we’ll wire those pieces into a bounded research loop:

**Research question → Search query → Wikipedia lookup → Summarize → Verify**

If verification finds a gap, the researcher goes back to search. If the summary passes, or we reach the search limit, the API returns a result.

The response will show the generated query, matching Wikipedia articles, the answer, and whether it passed verification.

Here’s how a two-round run can build up an answer to “Which planets do Europa and Enceladus orbit?” The queries and verdicts below come from a test with scripted responses.

| Round | Wikipedia query | New evidence | Verdict |
| --- | --- | --- | --- |
| 1 | `Europa` | Europa orbits Jupiter. | `insufficient_evidence` |
| 2 | `Enceladus` | Enceladus orbits Saturn. | `answered` |

The final answer combines the two results: Europa orbits Jupiter, and Enceladus orbits Saturn.

## 2. Set up a FastAPI server

To follow along from scratch, start in an empty directory. The finished version is in this repository, so use a separate directory for the starter example.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install fastapi uvicorn httpx
```

Create `main.py` with one route. FastAPI reads the JSON body into a Pydantic model and serializes the return value as JSON.

```python
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()


class RunRequest(BaseModel):
    question: str


@app.post("/run")
async def run(request: RunRequest):
    return {"question": request.question}
```

Start the server from the directory that contains `main.py`:

```sh
.venv/bin/python -m uvicorn main:app --reload
```

Leave the server running and send a request from a second terminal:

```sh
curl -sS http://127.0.0.1:8000/run \
  -H 'Content-Type: application/json' \
  -d '{"question":"Which planets do Europa and Enceladus orbit?"}'
```

You should get `{"question":"Which planets do Europa and Enceladus orbit?"}` back. You can also make the same request from [FastAPI’s interactive docs](http://127.0.0.1:8000/docs).

## 3. Make one model call with OpenRouter

Set `OPENROUTER_API_KEY` in the server’s environment. If you store the key in a local `.env` file, add that filename to `.gitignore` and load it before restarting Uvicorn:

```sh
set -a
. ./.env
set +a
.venv/bin/python -m uvicorn main:app --reload
```

Add `import os` and `import httpx` to `main.py`, then replace the body of the route with the code below. For this first call, ask the model to turn the question into a Wikipedia search query.

```python
async with httpx.AsyncClient(timeout=20.0) as client:
    response = await client.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"},
        json={
            "model": os.getenv("OPENROUTER_MODEL", "openrouter/free"),
            "messages": [
                {
                    "role": "system",
                    "content": "Write a short Wikipedia search query. Return only the query.",
                },
                {"role": "user", "content": request.question},
            ],
        },
    )
    response.raise_for_status()

query = response.json()["choices"][0]["message"]["content"].strip()
return {"search_query": query}
```

Send the same request again. This time you should get a query such as `Europa` or `Europa Enceladus`. OpenRouter’s free router picks an eligible free model for each call, so the wording can vary between runs. [OpenRouter Free Models Router](https://openrouter.ai/openrouter/free)

## 4. Connect the lookup, answer, and verification

The finished [agent.py](chapter1/agent.py) keeps the previous queries and collected snippets in memory. Each round starts by asking the model what to search for next. Once Wikipedia returns new evidence, the model writes a summary and a separate call checks it against the research question and all the snippets collected so far. [MediaWiki search endpoint](https://www.mediawiki.org/wiki/API:REST_API/Reference#Search_pages)

### Look up the query on Wikipedia

Here’s the lookup from `search_wikipedia`, with error handling omitted. The response model reads Wikipedia’s `pages` array. Each page has a `title`, a URL-friendly `key`, and an `excerpt` that can contain HTML highlighting.

```python
import re
from html import unescape
from urllib.parse import quote

response = await client.get(
    "https://en.wikipedia.org/w/rest.php/v1/search/page",
    params={"q": query, "limit": 3},
    headers={
        "User-Agent": "BuildingAgentsFromScratchBot/1.0 (https://github.com/michaeleliot/agent-demo)"
    },
)
response.raise_for_status()
pages = WikipediaSearchResponse.model_validate_json(response.content).pages

results = [
    SearchHit(
        title=page.title,
        url=f"https://en.wikipedia.org/wiki/{quote(page.key, safe='')}",
        excerpt=unescape(re.sub(r"<[^>]+>", "", page.excerpt)),
    )
    for page in pages
]
```

For `Europa`, the request path is `/w/rest.php/v1/search/page?q=Europa&limit=3`. The list comprehension turns each page key into an article link and cleans the snippet before it goes into the answer prompt. The OpenRouter authorization header is used only on OpenRouter requests.

### Run the sequence

Here’s the loop in pseudocode:

```text
for up to three search rounds:
    query = ask_model_for_query(question, prior_queries, evidence)
    hits = search_wikipedia(query)
    add new snippets from hits to evidence

    if no evidence was added:
        continue

    summary = ask_model_for_summary(question, evidence)
    verdict = ask_model_to_verify(question, evidence, summary)
    if verdict is answered:
        return the verified summary and research rounds

return insufficient_evidence and the research rounds
```

Python fixes the order and the budget. The model chooses the query, writes the summary, and checks if the evidence supports it. If a search adds nothing new, the next round tries a different query without spending calls on another summary and check.

Send the same question to the finished app:

```sh
curl -sS http://127.0.0.1:8000/run \
  -H 'Content-Type: application/json' \
  -d '{"question":"Which planets do Europa and Enceladus orbit?"}'
```

A run might search for Europa first, find only part of the answer, then search for Enceladus and combine evidence from both rounds. The response’s `rounds` array shows each query, the hits it found, and the verdict. A live model can also find enough evidence in its first search. Three searches and nine model calls are the upper bounds.

See the [README](README.md#deploy-on-render) to deploy the finished API and make it accessible outside your machine.
