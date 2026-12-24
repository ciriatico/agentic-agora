"""Tools that query the internet. They only read: none publishes anything or opens pages."""

import html
import re
from collections.abc import Sequence
from typing import Any

import httpx

from agora.application.ports import ToolError
from agora.domain.entities import Language
from agora.domain.tools import ToolInfo, ToolResult

MAX_RESULTS = 5
MAX_CHARS = 400
TIMEOUT = 12
USER_AGENT = "agentic-agora"
SEARCH_LANGUAGES = {Language.ENGLISH: "en-US", Language.PORTUGUESE: "pt-BR"}


class SearchTool:
    """Searches on SearXNG, which runs next to the forum and queries several engines."""

    def __init__(self, client: httpx.AsyncClient, url: str, category: str, info: ToolInfo) -> None:
        self._client = client
        self._url = url
        self._category = category
        self._info = info

    @property
    def info(self) -> ToolInfo:
        return self._info

    async def run(self, query: str, language: Language) -> Sequence[ToolResult]:
        params = {
            "q": query,
            "categories": self._category,
            "format": "json",
            "language": SEARCH_LANGUAGES[language],
        }
        data = await _get_json(self._client, f"{self._url}/search", params)
        return [
            _result(r.get("title"), r.get("content"), r.get("url"))
            for r in data.get("results", [])[:MAX_RESULTS]
        ]


class WikipediaTool:
    """Wikipedia only answers programs that say how to reach whoever runs them."""

    info = ToolInfo("wikipedia", "Wikipedia", "Summaries of Wikipedia articles.", online=True)

    def __init__(self, client: httpx.AsyncClient, contact: str) -> None:
        self._client = client
        self._user_agent = f"{USER_AGENT} ({contact})"

    async def run(self, query: str, language: Language) -> Sequence[ToolResult]:
        params: dict[str, str | int] = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": 3,
            "prop": "extracts",
            "exintro": 1,
            "explaintext": 1,
        }
        site = f"https://{language}.wikipedia.org"
        data = await _get_json(self._client, f"{site}/w/api.php", params, self._user_agent)
        pages = data.get("query", {}).get("pages", {}).values()
        return [
            _result(p["title"], p.get("extract"), f"{site}/?curid={p['pageid']}", 900)
            for p in sorted(pages, key=lambda p: p["index"])
        ]


def web_tools(
    client: httpx.AsyncClient, search_url: str, wikipedia_contact: str = ""
) -> list[SearchTool | WikipediaTool]:
    web = ToolInfo("web_search", "Web search", "Results from several search engines.", online=True)
    news = ToolInfo("news", "News", "Recent news about a subject.", online=True)
    tools: list[SearchTool | WikipediaTool] = [
        SearchTool(client, search_url, "general", web),
        SearchTool(client, search_url, "news", news),
    ]
    if wikipedia_contact:
        tools.append(WikipediaTool(client, wikipedia_contact))
    return tools


async def _get_json(
    client: httpx.AsyncClient, url: str, params: Any, user_agent: str = USER_AGENT
) -> dict[str, Any]:
    headers = {"User-Agent": user_agent}
    try:
        response = await client.get(url, params=params, headers=headers, timeout=TIMEOUT)
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise ToolError("The lookup failed ({error}).", error=type(error).__name__) from error
    return data if isinstance(data, dict) else {}


def _result(title: Any, text: Any, url: Any, max_chars: int = MAX_CHARS) -> ToolResult:
    link = str(url or "")
    return ToolResult(
        _plain(title)[:200],
        _plain(text)[:max_chars],
        link if link.startswith(("https://", "http://")) else "",
    )


def _plain(value: Any) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", str(value or ""))).split())
