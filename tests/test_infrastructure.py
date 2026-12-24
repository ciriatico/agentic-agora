import json
import sqlite3

import httpx
import pytest
from conftest import profile

from agora.application.ports import Event, EventKind, ModelError, ModelInfo, Prompt, ToolError
from agora.domain.entities import Language, NotFoundError, Post, TopicKind
from agora.infrastructure.event_bus import MAX_PENDING, EventBus
from agora.infrastructure.ollama import OllamaModel
from agora.infrastructure.sqlite.database import MIGRATIONS, open_database
from agora.infrastructure.sqlite.save_points import SqliteSavePoints
from agora.infrastructure.sqlite.storage import SqliteStorage
from agora.infrastructure.web_tools import web_tools

PROMPT = Prompt("system", "user", 0.7, 100)


async def collect(handler):
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        model = OllamaModel(client, "http://ollama", "m", 4096)
        return [chunk async for chunk in model.stream(PROMPT)]


async def test_ollama_streams_text_and_speed():
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        lines = [
            {"message": {"content": "Hi"}},
            {"message": {"content": ""}, "done": True, "eval_count": 30, "eval_duration": 5e8},
        ]
        return httpx.Response(200, text="\n".join(map(json.dumps, lines)))

    chunks = await collect(handler)
    assert "".join(c.text for c in chunks) == "Hi"
    assert chunks[-1].tokens_per_second == pytest.approx(60)
    assert sent["think"] is False
    assert sent["options"]["num_ctx"] == 4096


async def test_ollama_errors_become_model_errors():
    def refuse(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(ModelError, match="Could not reach"):
        await collect(refuse)
    with pytest.raises(ModelError, match="model not found"):
        await collect(lambda _: httpx.Response(404, json={"error": "model not found"}))
    with pytest.raises(ModelError, match="out of memory"):
        await collect(lambda _: httpx.Response(200, text='{"error": "out of memory"}'))


async def test_ollama_lists_the_models_that_write():
    def handler(request):
        if request.url.path == "/api/tags":
            names = ["writer", "embedder", "Another"]
            return httpx.Response(200, json={"models": [{"name": n, "size": 5} for n in names]})
        name = json.loads(request.content)["model"]
        kind = "embedding" if name == "embedder" else "completion"
        return httpx.Response(200, json={"capabilities": [kind]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        models = await OllamaModel(client, "http://ollama", "m", 4096).installed()
    assert models == [ModelInfo("Another", 5), ModelInfo("writer", 5)]


def test_database_persists_and_seeds_only_once(tmp_path):
    path = tmp_path / "new" / "forum.db"
    db = open_database(path)
    first = SqliteStorage(db)
    first.agents.seed([profile("Ana")], 1)
    first.agents.delete(first.agents.list()[0].id)
    first.topics.add("T", Post("Me", "Hi", 1), TopicKind.STORY)
    db.close()

    db = open_database(path)
    second = SqliteStorage(db)
    second.agents.seed([profile("Ana")], 2)
    assert second.agents.list() == []
    assert second.topics.list()[0].kind is TopicKind.STORY
    db.close()


def test_migration_keeps_old_data_and_starts_the_history(tmp_path):
    old = sqlite3.connect(tmp_path / "f.db")
    old.executescript(
        MIGRATIONS[0]
        + """
        PRAGMA user_version = 1;
        INSERT INTO agents (name, age, persona, temperature, memory)
            VALUES ('Ana', 30, 'P', 1, 'M');
        INSERT INTO topics (title) VALUES ('T');
        INSERT INTO posts (topic_id, agent_id, author, text, created_at)
            VALUES (1, 1, 'Ana', 'Oi', 5);
    """
    )
    old.close()
    db = open_database(tmp_path / "f.db")
    storage = SqliteStorage(db)
    storage.agents.seed([profile("Another")], 9)
    [agent] = storage.agents.list()
    assert (agent.profile.memory, agent.post_count, agent.last_turn_at) == ("M", 1, 5)
    assert [e.persona for e in storage.agents.events(agent.id)] == ["P"]
    assert storage.topics.posts(1)[0].thought == ""
    assert storage.topics.get(1).kind is TopicKind.DISCUSSION
    db.close()


def test_a_forum_that_played_the_game_of_languages_still_opens(tmp_path):
    old = sqlite3.connect(tmp_path / "f.db")
    old.executescript(
        "".join(MIGRATIONS[:9])
        + """
        PRAGMA user_version = 9;
        UPDATE settings SET mode = 'competitive', language_pace = 'alongside';
        INSERT INTO communities (name, purpose) VALUES ('Club', 'P');
        INSERT INTO rivals VALUES (1);
        INSERT INTO code_words (community_id, word, meaning, author, created_at)
            VALUES (1, 'zar', 'the poet', 'Ana', 1);
    """
    )
    old.close()
    db = open_database(tmp_path / "f.db")
    storage = SqliteStorage(db)
    assert storage.preferences.get().mode == "competitive"
    assert [c.name for c in storage.communities.list()] == ["Club"]
    tables = {row["name"] for row in db.execute("SELECT name FROM sqlite_master")}
    assert not tables & {"rivals", "code_rounds", "code_words"}
    db.close()


def test_gifts_told_in_old_histories_are_recovered(tmp_path):
    old = sqlite3.connect(tmp_path / "f.db")
    old.executescript(
        "".join(MIGRATIONS[:11])
        + """
        PRAGMA user_version = 11;
        INSERT INTO agents (name, age, persona, temperature, memory)
            VALUES ('Ana', 30, 'P', 1, ''), ('Bia', 30, 'P', 1, '');
        INSERT INTO life_events
            (agent_id, agent_name, kind, text, created_at, post_count, persona)
            VALUES (1, 'Ana', 'energy', 'Deu energia a Bia.', 7, 0, ''),
                   (2, 'Bia', 'energy', 'Recebeu energia de Ana.', 7, 0, ''),
                   (2, 'Bia', 'energy', 'Gave energy to Ana.', 8, 0, '');
    """
    )
    old.close()
    db = open_database(tmp_path / "f.db")
    gifts = SqliteStorage(db).energy.gifts()
    assert [(g.giver_id, g.receiver_id, g.at) for g in gifts] == [(1, 2, 7), (2, 1, 8)]
    db.close()


def test_missing_rows_raise_not_found():
    storage = SqliteStorage(open_database(":memory:"))
    for action in (
        lambda: storage.agents.get(1),
        lambda: storage.agents.set_memory(1, "x"),
        lambda: storage.agents.delete(1),
        lambda: storage.topics.delete(1),
        lambda: storage.communities.get(1),
        lambda: storage.communities.remove_member(1, 1),
        lambda: storage.workshop.artifact(1),
        lambda: storage.reports.delete(1),
        lambda: storage.topics.add_post(1, Post("Me", "Hi", 1)),
    ):
        with pytest.raises(NotFoundError):
            action()


def test_slow_subscriber_is_resynced_without_affecting_others():
    bus = EventBus()
    with bus.subscribe() as slow:
        for _ in range(MAX_PENDING):
            bus.publish(Event(EventKind.DRAFT))
        with bus.subscribe() as fresh:
            bus.publish(Event(EventKind.DRAFT))
            assert slow.qsize() == 1 and slow.get_nowait().kind is EventKind.FORUM
            assert fresh.get_nowait().kind is EventKind.DRAFT


def test_save_points_go_back_even_from_an_older_version(tmp_path):
    db = open_database(tmp_path / "f.db")
    storage, points = SqliteStorage(db), SqliteSavePoints(db, tmp_path / "saves")
    storage.topics.add("Before", Post("Me", "Hi", 1), TopicKind.DISCUSSION)
    points.save("Good moment", 5)
    storage.start_over(6, "Again")
    [point] = points.list()
    assert (point.name, point.created_at, point.posts) == ("Good moment", 5, 1)

    copy = sqlite3.connect(tmp_path / "saves" / f"{point.id}.db")
    copy.executescript("DROP TABLE tool_uses; DROP TABLE artifacts; DROP TABLE project_notes;")
    copy.close()
    points.restore(point.id)
    assert storage.topics.list()[0].title == "Before"
    db.close()

    db = open_database(tmp_path / "f.db")  # going back was written to the forum's file
    assert SqliteStorage(db).topics.list()[0].title == "Before"
    points.delete(point.id)
    assert not points.list()
    with pytest.raises(NotFoundError):
        points.restore("../f")
    db.close()


async def run_tool(name, handler, query="jealousy", language=Language.ENGLISH):
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        tools = web_tools(client, "http://search", "me@example.org")
        tool = next(t for t in tools if t.info.name == name)
        return await tool.run(query, language)


async def test_search_tools_return_plain_text():
    asked = {}

    def handler(request):
        asked.update(request.url.params)
        found = {"title": "<b>Hi</b> &amp; bye", "content": None, "url": "javascript:alert(1)"}
        return httpx.Response(200, json={"results": [found] * 9})

    results = await run_tool("news", handler)
    assert (asked["q"], asked["categories"]) == ("jealousy", "news")
    assert len(results) == 5
    assert (results[0].title, results[0].text, results[0].url) == ("Hi & bye", "", "")


async def test_wikipedia_is_only_offered_with_a_contact_and_receives_it():
    async with httpx.AsyncClient() as client:
        assert "wikipedia" not in {t.info.name for t in web_tools(client, "http://search")}
    sent = []

    def handler(request):
        sent.append(request.headers["user-agent"])
        return httpx.Response(200, json={})

    await run_tool("wikipedia", handler)
    await run_tool("news", handler)
    assert "me@example.org" in sent[0] and "me@example.org" not in sent[1]


async def test_wikipedia_keeps_the_search_order():
    pages = {
        "1": {"pageid": 1, "title": "Second", "extract": "B", "index": 2},
        "2": {"pageid": 2, "title": "First", "extract": "A", "index": 1},
    }
    results = await run_tool(
        "wikipedia", lambda _: httpx.Response(200, json={"query": {"pages": pages}})
    )
    assert [r.title for r in results] == ["First", "Second"]
    assert not await run_tool("wikipedia", lambda _: httpx.Response(200, json={}))


@pytest.mark.parametrize(
    "response", [httpx.Response(500), httpx.Response(200, text="<html>")], ids=["500", "html"]
)
async def test_failed_searches_become_tool_errors(response):
    with pytest.raises(ToolError):
        await run_tool("web_search", lambda _: response)
