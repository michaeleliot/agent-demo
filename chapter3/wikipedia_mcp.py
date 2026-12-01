"""Expose the Wikipedia lookup over MCP using stdio."""

import asyncio
import logging

import httpx
from mcp.server.fastmcp import FastMCP

from chapter1.agent import SearchHit, WikipediaError, search_wikipedia


mcp = FastMCP("wikipedia")
logger = logging.getLogger(__name__)


async def search_with_recovery(client: httpx.AsyncClient, query: str) -> list[SearchHit]:
    try:
        return await search_wikipedia(client, query)
    except WikipediaError as exc:
        cause = exc.__cause__
        retryable = isinstance(cause, (httpx.TimeoutException, httpx.NetworkError))
        if isinstance(cause, httpx.HTTPStatusError):
            retryable = cause.response.status_code in (502, 503, 504)
        if not retryable:
            raise
        logger.warning("Transient Wikipedia error; retrying lookup once", exc_info=True)

    await asyncio.sleep(0.25)
    hits = await search_wikipedia(client, query)
    logger.info("Wikipedia lookup recovered on retry")
    return hits


@mcp.tool()
async def wikipedia_search(query: str) -> list[dict[str, str]]:
    """Find English Wikipedia articles and return titles, URLs, and snippets.

    Use a likely article title or a few keywords. Search for one subject
    at a time when a combined query gives results for only one subject.
    If a lookup misses the requested fact, try a more specific query.
    """
    query = query.strip()
    if not 1 <= len(query) <= 200:
        raise ValueError("Search query must be between 1 and 200 characters.")
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            hits = await asyncio.wait_for(search_with_recovery(client, query), timeout=18.0)
    except (WikipediaError, asyncio.TimeoutError) as exc:
        logger.exception("Wikipedia lookup failed")
        raise ValueError("Wikipedia lookup failed. Use earlier evidence if it is sufficient.") from exc
    return [hit.model_dump() for hit in hits]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    mcp.run(transport="stdio")
