"""DuckDuckGo news search, as a CrewAI tool.

CrewAI ships no DuckDuckGo tool - its only web-search option is the paid
SerperDevTool - so this wraps the `ddgs` package (the maintained successor to
`duckduckgo-search`, which was frozen in July 2025).

Every result is truncated before it reaches the model. Tool output is the single
biggest input-token driver in a research crew: an untruncated search result set
is what turns a 3k-token task into a 30k-token one.
"""
import sys
import time
from pathlib import Path
from typing import Type

from crewai.tools import BaseTool
from ddgs import DDGS
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).parent.parent))

MAX_RESULTS = 8       # hard cap, regardless of what the agent asks for
SNIPPET_CHARS = 200   # per-result truncation


class NewsSearchInput(BaseModel):
    query: str = Field(..., description="Search query, e.g. 'Indian startup funding'")
    max_results: int = Field(
        6, description=f"Results to return (1-{MAX_RESULTS}). Keep it small."
    )


class DuckDuckGoNewsTool(BaseTool):
    name: str = "duckduckgo_news_search"
    description: str = (
        "Search DuckDuckGo News for recent articles. Returns headline, source, "
        "publication date, URL and a short snippet. Use one focused query per "
        "call - broad queries return noise. Results are from the last day where "
        "possible."
    )
    args_schema: Type[BaseModel] = NewsSearchInput

    def _run(self, query: str, max_results: int = 6) -> str:
        n = max(1, min(int(max_results), MAX_RESULTS))

        results = []
        for attempt in range(3):
            try:
                results = list(
                    DDGS().news(query=query, region="in-en", timelimit="d", max_results=n)
                )
                break
            except Exception as exc:  # DDG throttles hard and without warning
                if attempt == 2:
                    # Return the failure as text: a raise here kills the whole
                    # crew run, but a message lets the agent try another query.
                    return f"Search failed for '{query}' after 3 attempts: {exc}"
                time.sleep(2 * (attempt + 1))

        if not results:
            return f"No news found in the last 24h for '{query}'. Try a broader query."

        lines = []
        for r in results:
            snippet = (r.get("body") or "").strip().replace("\n", " ")[:SNIPPET_CHARS]
            lines.append(
                f"- HEADLINE: {r.get('title', 'untitled')}\n"
                f"  SOURCE: {r.get('source', 'unknown')} | DATE: {r.get('date', 'unknown')}\n"
                f"  URL: {r.get('url', '')}\n"
                f"  SNIPPET: {snippet}"
            )
        return "\n".join(lines)


if __name__ == "__main__":
    tool = DuckDuckGoNewsTool()
    print("Testing DuckDuckGo news search...\n")
    print(tool.run(query="Indian startup funding", max_results=4))
