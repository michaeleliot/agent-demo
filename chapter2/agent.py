"""Let the model decide whether to request a Wikipedia lookup."""

import json
import sys
from pathlib import Path
from typing import Literal

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError
from pydantic import BaseModel

from chapter1.agent import ModelResponseError, OPENROUTER_URL


MAX_SEARCHES = 3
MAX_MODEL_CALLS = 4


class SearchStep(BaseModel):
    query: str
    result: str
    is_error: bool = False


class ResearchResult(BaseModel):
    answer: str
    status: Literal["completed", "limit_reached"]
    model_calls: int
    searches: list[SearchStep]


async def run_research(
    client: httpx.AsyncClient, session: ClientSession, api_key: str, model: str, question: str
) -> ResearchResult:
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
        if tool.name == "wikipedia_search"
    ]
    available = {tool["function"]["name"] for tool in tools}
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
    searches: list[SearchStep] = []

    for model_calls in range(1, MAX_MODEL_CALLS + 1):
        response = await client.post(
            OPENROUTER_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "messages": messages,
                "tools": tools,
                "tool_choice": (
                    "none" if model_calls == MAX_MODEL_CALLS or len(searches) == MAX_SEARCHES
                    else "auto"
                ),
            },
        )
        response.raise_for_status()
        try:
            message = response.json()["choices"][0]["message"]
            calls = message.get("tool_calls") or []
            answer = message.get("content")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ModelResponseError("Invalid assistant message") from exc

        if not calls:
            if not isinstance(answer, str) or not answer.strip():
                raise ModelResponseError("Empty assistant answer")
            return ResearchResult(
                answer=answer.strip(), status="completed",
                model_calls=model_calls, searches=searches,
            )
        if model_calls == MAX_MODEL_CALLS:
            break

        messages.append(message)
        for call in calls:
            try:
                call_id = call["id"]
                function = call["function"]
                name = function["name"]
            except (KeyError, TypeError) as exc:
                raise ModelResponseError("Invalid tool call") from exc

            if name not in available:
                content = "Unknown capability."
            elif len(searches) >= MAX_SEARCHES:
                content = "Search limit reached. Use the evidence already collected."
            else:
                try:
                    arguments = json.loads(function["arguments"])
                    query = arguments["query"]
                    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 200:
                        raise ValueError("Invalid query")
                except (ValueError, KeyError, TypeError):
                    content = "Pass a query string between 1 and 200 characters."
                else:
                    try:
                        result = await session.call_tool(name, arguments={"query": query})
                        content = result.model_dump_json(exclude_none=True)
                        is_error = result.isError
                    except McpError:
                        content = "Wikipedia lookup failed."
                        is_error = True
                    searches.append(SearchStep(query=query, result=content, is_error=is_error))

            messages.append({"role": "tool", "tool_call_id": call_id, "content": content})

    return ResearchResult(
        answer="The research run reached its turn limit before producing a summary.",
        status="limit_reached", model_calls=MAX_MODEL_CALLS, searches=searches,
    )


async def research(
    client: httpx.AsyncClient, api_key: str, model: str, question: str
) -> ResearchResult:
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "chapter2.wikipedia_mcp"],
        cwd=str(Path(__file__).resolve().parent.parent),
    )
    failure: httpx.HTTPError | ModelResponseError | McpError
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            try:
                await session.initialize()
                return await run_research(client, session, api_key, model, question)
            except (httpx.HTTPError, ModelResponseError, McpError) as exc:
                # Exit the MCP task groups before propagating the request error.
                failure = exc
    raise failure
