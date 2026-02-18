from __future__ import annotations

import httpx
from pydantic import BaseModel

from agent_loop import Tool


class WebSearchInput(BaseModel):
    query: str
    count: int = 5


class WebSearchTool(Tool):
    name = "web_search"
    description = "Search the web using Brave Search API. Returns titles, URLs, and snippets."
    input_model = WebSearchInput

    def __init__(self, api_key: str):
        self.api_key = api_key

    async def execute(self, query: str, count: int = 5) -> str:
        if not self.api_key:
            return "Error: BRAVE_API_KEY not configured."

        async with httpx.AsyncClient() as client:
            try:
                resp = await client.get(
                    "https://api.search.brave.com/res/v1/web/search",
                    params={"q": query, "count": count},
                    headers={
                        "Accept": "application/json",
                        "X-Subscription-Token": self.api_key,
                    },
                    timeout=15.0,
                )
                resp.raise_for_status()
            except httpx.HTTPStatusError as e:
                return f"Search API error: {e.response.status_code} {e.response.text[:200]}"
            except httpx.RequestError as e:
                return f"Search request failed: {e}"

        data = resp.json()
        results = data.get("web", {}).get("results", [])
        if not results:
            return "No results found."

        lines = []
        for r in results[:count]:
            title = r.get("title", "")
            url = r.get("url", "")
            snippet = r.get("description", "")
            lines.append(f"**{title}**\n{url}\n{snippet}\n")

        return "\n".join(lines).strip()
