"""The lookup tools of the agents."""

import re
from collections.abc import Sequence

from agora.application.ports import Storage, Tool
from agora.domain.entities import Language
from agora.domain.safety import BlockedContentError, ensure_adults_only
from agora.domain.tools import ToolInfo, ToolResult

MAX_RESULTS = 5
MAX_CHARS = 400


class ForumSearch:
    """Searches the forum itself: public topics and the library. It does not see private chats."""

    info = ToolInfo(
        "forum_search",
        "Forum search",
        "What has been said in the topics and in the works of the library.",
        online=False,
    )

    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    async def run(self, query: str, language: Language) -> Sequence[ToolResult]:
        words = [w for w in re.findall(r"\w+", query.casefold()) if len(w) > 3]
        works = [
            ToolResult(f"{a.title}, {a.kind} by {a.author}", a.text[:MAX_CHARS])
            for a in self._storage.workshop.artifacts()
            if any(w in f"{a.title} {a.text}".casefold() for w in words)
        ]
        posts = [
            ToolResult(f'{p.post.author}, in "{p.topic_title}"', p.post.text[:MAX_CHARS])
            for p in self._storage.topics.search(words, MAX_RESULTS)
        ]
        return [*works[:2], *posts][:MAX_RESULTS]


class Toolbox:
    def __init__(self, tools: Sequence[Tool], storage: Storage) -> None:
        self._tools = {tool.info.name: tool for tool in tools}
        self._storage = storage

    @property
    def all(self) -> list[ToolInfo]:
        return [tool.info for tool in self._tools.values()]

    @property
    def enabled(self) -> list[ToolInfo]:
        disabled = self._storage.preferences.get().disabled_tools
        return [info for info in self.all if info.name not in disabled]

    async def run(self, name: str, query: str) -> tuple[ToolResult, ...]:
        """Results that trip the safety guard are discarded."""
        language = self._storage.preferences.get().language
        return tuple(r for r in await self._tools[name].run(query, language) if _allowed(r))


def _allowed(result: ToolResult) -> bool:
    try:
        ensure_adults_only(result.title, result.text)
    except BlockedContentError:
        return False
    return True
