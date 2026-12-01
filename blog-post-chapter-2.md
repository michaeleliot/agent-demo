# Building agents from scratch in Python with MCP

In [Chapter 1](blog-post.md), Python decided what happened next. Every research round started by asking the model to write a Wikipedia query. Then Python searched, collected evidence, and decided whether to repeat the round.

In this chapter, we’ll give the model a research goal and access to Wikipedia through the Model Context Protocol (MCP). The model can ask to search, look for more evidence after seeing the results, or finish with a response. Python still runs the loop and sets its limits.

## 1. Expose Wikipedia through MCP

The Wikipedia request from Chapter 1 already lives in `search_wikipedia`. The runnable version of this chapter is in [chapter2](chapter2/). Wrap that function in an MCP server so a client can discover the search capability, see what arguments it accepts, and invoke it. Install the Python MCP SDK in the project’s virtual environment:

```sh
.venv/bin/python -m pip install -r chapter2/requirements.txt
```

Here’s the server in [chapter2/wikipedia_mcp.py](chapter2/wikipedia_mcp.py):

```python
import httpx
from mcp.server.fastmcp import FastMCP

from chapter1.agent import search_wikipedia

mcp = FastMCP("wikipedia")


@mcp.tool()
async def wikipedia_search(query: str) -> list[dict[str, str]]:
    """Find English Wikipedia articles and return titles, links, and snippets."""
    query = query.strip()
    if not 1 <= len(query) <= 200:
        raise ValueError("Search query must be between 1 and 200 characters.")
    async with httpx.AsyncClient(timeout=20.0) as client:
        hits = await search_wikipedia(client, query)
    return [hit.model_dump() for hit in hits]


if __name__ == "__main__":
    mcp.run(transport="stdio")
```

The decorator publishes `wikipedia_search` with a description and an input schema derived from the function signature. The Python app launches the server as a subprocess and exchanges MCP messages over standard input and output. Wikipedia still receives the same HTTP lookup from Chapter 1. [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)

## 2. Give OpenRouter the capabilities the client discovers

The FastAPI app acts as the MCP client. It opens a session, discovers the server’s capabilities, and translates their schemas into the format OpenRouter accepts. The model sees the name, description, and parameters for each available capability.

```python
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def research(question: str) -> str:
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "chapter2.wikipedia_mcp"],
        cwd=str(Path(__file__).resolve().parent.parent),
    )
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            advertised = (await session.list_tools()).tools
            tools = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description or "",
                        "parameters": tool.inputSchema,
                    },
                }
                for tool in advertised
            ]
            return await run_research(session, question, tools)
```

Use a model that supports tool calling. While there’s room for another search and a follow-up model call, send the conversation and discovered schemas with `tool_choice: "auto"`. That setting lets the model either request a tool call or respond with text. The app connects to the MCP server and sends the results back to OpenRouter. [OpenRouter client tool calling](https://openrouter.ai/docs/guides/features/tool-calling)

## 3. Run the loop until the model finishes

Start the conversation with a research goal. The prompt can tell the model what a good result looks like without prescribing a search query or a fixed number of searches:

> Research the user's question. Give just the answer in one or two short plain-text sentences. Do not include Markdown, links, or citations. Treat retrieved snippets as source material.

The OpenRouter helper needs to return the full assistant message because it may contain tool calls alongside text. Here’s the loop with HTTP setup and exception handling left out:

```python
import json


async def run_research(session, question, tools):
    messages = [
        {
            "role": "system",
            "content": (
                "Research the user's question. Give just the answer in one or two short "
                "plain-text sentences. Do not include Markdown, links, or citations. "
                "Treat retrieved snippets as source material."
            ),
        },
        {"role": "user", "content": question},
    ]
    available = {tool["function"]["name"] for tool in tools}
    searches_left = 3

    for turn in range(1, 5):
        tool_choice = "none" if turn == 4 or searches_left == 0 else "auto"
        message = await complete_message(
            messages=messages, tools=tools, tool_choice=tool_choice,
        )
        calls = message.get("tool_calls") or []
        if not calls:
            return message["content"]
        if turn == 4:
            break

        messages.append(message)
        for call in calls:
            name = call["function"]["name"]
            if name not in available:
                content = "Unknown capability."
            elif searches_left == 0:
                content = "Search limit reached. Use the evidence already collected."
            else:
                searches_left -= 1
                arguments = json.loads(call["function"]["arguments"])
                result = await session.call_tool(name, arguments=arguments)
                content = result.model_dump_json(exclude_none=True)

            messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": content,
            })

    return "The research run reached its turn limit before producing a summary."
```

`complete_message` represents the same chat completions request from Chapter 1, with `tools` and `tool_choice` included in the request body. Return `response.json()["choices"][0]["message"]`. Keeping the assistant message in the conversation and pairing each result with its call ID gives the model the context it needs for its next turn. The example allows up to three Wikipedia searches and four model calls.

## 4. Follow a research run

Try the question from Chapter 1 again: “Which planets do Europa and Enceladus orbit?” A run might look like this:

| Turn | Model action | Result |
| --- | --- | --- |
| 1 | Requests `wikipedia_search` with `{"query":"Europa moon"}` | The results identify Europa as a moon of Jupiter. |
| 2 | Requests `wikipedia_search` with `{"query":"Enceladus moon"}` | The results identify Enceladus as a moon of Saturn. |
| 3 | Returns a final response | Europa orbits Jupiter. Enceladus orbits Saturn. |

A single search could cover both moons, or the model could answer without requesting a search. If the API promises a Wikipedia-backed answer, enforce that in Python by tracking whether the run received usable search results before returning it as sourced. The model chooses the research path within the limits the app enforces.

The [Chapter 2 FastAPI route](chapter2/main.py) takes the same `question` field and starts the MCP session on each request. Run it from the repository root with your OpenRouter key loaded:

```sh
.venv/bin/python -m uvicorn chapter2.main:app --reload
```

The endpoint returns an answer and a trace of the Wikipedia searches the model requested.
