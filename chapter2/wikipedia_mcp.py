"""Expose the Wikipedia lookup over MCP using stdio."""

import httpx
from mcp.server.fastmcp import FastMCP

from chapter1.agent import search_wikipedia


mcp = FastMCP("wikipedia")


@mcp.tool()
async def wikipedia_search(query: str) -> list[dict[str, str]]:
    """Find English Wikipedia articles and return titles, URLs, and snippets."""
    query = query.strip()
    if not 1 <= len(query) <= 200:
        raise ValueError("Search query must be between 1 and 200 characters.")
    async with httpx.AsyncClient(timeout=20.0) as client:
        hits = await search_wikipedia(client, query)
    return [hit.model_dump() for hit in hits]


if __name__ == "__main__":
    mcp.run(transport="stdio")
