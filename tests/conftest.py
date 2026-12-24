import asyncio
import json
import random
import re
from collections.abc import AsyncGenerator, Callable, Iterator, Sequence
from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest

from agora.application.assembly import assemble
from agora.application.live import LiveStatus
from agora.application.ports import Chunk, ModelInfo, Prompt, ToolError
from agora.domain.entities import AgentProfile, Language
from agora.domain.tools import ToolInfo, ToolResult
from agora.infrastructure.event_bus import EventBus
from agora.infrastructure.sqlite.database import open_database
from agora.infrastructure.sqlite.save_points import SqliteSavePoints
from agora.infrastructure.sqlite.storage import SqliteStorage


@dataclass
class FakeModel:
    """Fills in the requested fields with `answers`; whatever is missing is left empty.

    With `hold`, stops after writing a text until it is canceled or the gate opens.
    """

    name: str = "fake"
    answers: dict[str, object] = field(
        default_factory=lambda: {
            "wish_1": "reply",
            "wish_2": "discuss",
            "thought": "I want to speak.",
            "title": "Subject",
            "project": "Write something",
            "tool": "web",
            "query": "jealousy",
            "text": "A sample post.",
        }
    )
    plain: str = "Some free text."  # answers requests without JSON: memory and reports
    error: Exception | None = None
    hold: bool = False
    gate: asyncio.Event = field(default_factory=asyncio.Event)
    closed: int = 0
    prompts: list[Prompt] = field(default_factory=list)

    async def installed(self) -> Sequence[ModelInfo]:
        return [ModelInfo("fake", 1), ModelInfo("other", 2)]

    async def stream(self, prompt: Prompt) -> AsyncGenerator[Chunk, None]:
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        try:
            text = self.plain
            if prompt.json_schema:
                text = json.dumps(
                    {
                        key: self._answer(key[2:], schema)
                        for key, schema in prompt.json_schema["properties"].items()
                    }
                )
            for piece in re.findall(r"(?s).{1,7}", text):
                await asyncio.sleep(0)  # as in a real one, others get to act meanwhile
                yield Chunk(piece)
            if self.hold and (not prompt.json_schema or "_text" in text):
                await self.gate.wait()
            yield Chunk("", 60.0)
        finally:
            self.closed += 1

    def wants(self, *actions: str, **answers: object) -> None:
        """The actions it wants the most, strongest wish first."""
        first, second = (*actions, "")[:2]
        self.answers |= {"wish_1": first, "wish_2": second} | answers

    def _answer(self, name: str, schema: dict[str, object]) -> object:
        return self.answers.get(name, 0 if schema["type"] == "integer" else "")


@dataclass
class FakeTool:
    info: ToolInfo = field(default_factory=lambda: ToolInfo("web", "Web", "Search.", online=True))
    results: Sequence[ToolResult] = (ToolResult("Found", "A fact.", "https://example.org"),)
    fails: bool = False

    async def run(self, query: str, language: Language) -> Sequence[ToolResult]:
        if self.fails:
            raise ToolError("No internet.")
        return self.results


def profile(name: str = "Ana", **changes: object) -> AgentProfile:
    return AgentProfile(**{"name": name, "age": 30, "persona": "Curious.", **changes})  # type: ignore[arg-type]


def drafts(live: LiveStatus) -> list[str]:
    return [act.draft for act in live.acts if act.draft]


async def until(condition: Callable[[], object]) -> None:
    async with asyncio.timeout(2):
        while not condition():
            await asyncio.sleep(0)


@pytest.fixture
def forum(tmp_path) -> Iterator[SimpleNamespace]:
    """The whole forum, with a fake model and internet, a database in memory and a manual clock."""
    now = SimpleNamespace(value=1000.0)
    db = open_database(":memory:")
    storage, model, tool = SqliteStorage(db), FakeModel(), FakeTool()
    built = assemble(
        storage=storage,
        save_points=SqliteSavePoints(db, tmp_path / "saves"),
        model=model,
        tools=[tool],
        publisher=EventBus(),
        clock=lambda: now.value,
        rng=random.Random(1),
    )

    def add(name: str = "Ana", **changes: object):
        return storage.agents.get(built.service.add_agent(profile(name, **changes)))

    async def act(agent, **options: bool) -> None:
        now.value += 1
        await built.turn.execute(storage.agents.get(agent.id), **options)
        built.service.live.acts.clear()  # what the engine does at the end of a turn

    yield SimpleNamespace(
        storage=storage,
        model=model,
        tool=tool,
        live=built.service.live,
        engine=built.engine,
        turn=built.turn,
        service=built.service,
        now=now,
        desk=built.service._desk,
        add=add,
        act=act,
    )
    db.close()


@pytest.fixture
async def running(forum):
    task = asyncio.create_task(forum.engine.run())
    yield forum
    task.cancel()
    await asyncio.wait({task})
