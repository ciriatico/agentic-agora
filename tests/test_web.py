import json
import re

import pytest
from conftest import FakeModel
from fastapi.testclient import TestClient

from agora.application.live import Place
from agora.application.ports import Event, EventKind
from agora.infrastructure.event_bus import EventBus
from agora.infrastructure.settings import Settings
from agora.web import routes
from agora.web.app import create_app

AGENT = {"name": "Ana", "age": 30, "persona": "Curious."}


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(database_path=tmp_path / "f.db"), lambda *_: FakeModel())
    with TestClient(app, base_url="http://localhost") as client:
        yield client


def test_serves_the_page_and_its_modules(client):
    assert "Agentic Agora" in client.get("/").text
    assert client.get("/scripts/main.js").headers["cache-control"] == "no-cache"
    assert "javascript" in client.get("/scripts/main.js").headers["content-type"]


def test_every_image_and_font_of_the_page_is_served(client):
    texts = [client.get(path).text for path in ("/", "/style.css")]
    assets = set(re.findall(r'"(/(?:brand|fonts)/[^"]+)"', "".join(texts)))
    faces = {"speaking", "thinking", "listening", "quiet", "bored", "anthropologist"}
    assets |= {f"/brand/faces/{face}.svg" for face in faces}
    assert len(assets) > 10
    assert all(client.get(asset).status_code == 200 for asset in assets)


def test_agent_lifecycle(client):
    agent_id = client.post("/api/agents", json=AGENT).json()["id"]
    url = f"/api/agents/{agent_id}"
    assert client.put(url, json={**AGENT, "name": "Bia"}).status_code == 204
    assert client.put(f"{url}/active", json={"active": False}).status_code == 204
    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 404


def test_topics_and_replies(client):
    topic_id = client.post("/api/topics", json={"title": "T", "text": "Hi"}).json()["id"]
    url = f"/api/topics/{topic_id}"
    assert client.post(f"{url}/posts", json={"text": "Again"}).status_code == 201
    assert [p["text"] for p in client.get(f"{url}/posts").json()] == ["Hi", "Again"]
    assert client.delete(url).status_code == 204
    assert client.get(f"{url}/posts").status_code == 404


@pytest.mark.parametrize(
    ("body", "message"), [({**AGENT, "age": 17}, "age must"), ({**AGENT, "age": "x"}, "age")]
)
def test_invalid_agents_get_a_readable_message(client, body, message):
    response = client.post("/api/agents", json=body)
    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_other_sites_are_rejected(client):
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400
    blocked = client.post("/api/agents/1/turns", headers={"origin": "https://evil.example"})
    assert blocked.status_code == 403
    allowed = client.post("/api/agents/1/turns", headers={"origin": "http://localhost"})
    assert allowed.status_code == 202


def test_history_studies_and_reports(client):
    agent_id = client.post("/api/agents", json=AGENT).json()["id"]
    assert client.get(f"/api/agents/{agent_id}/history").json()[0]["kind"] == "birth"
    study = {"subject": "agent", "subject_id": agent_id}
    assert client.post("/api/studies", json=study).status_code == 202
    assert client.post("/api/studies", json={"subject": "agent"}).status_code == 422
    assert client.delete("/api/studies").status_code == 204
    assert client.get("/api/reports/99").status_code == 404


def test_reset(client):
    client.post("/api/topics", json={"title": "T", "text": "Hi"})
    assert client.post("/api/reset", json={"mode": "competitive"}).status_code == 204
    assert client.get("/api/topics/1/posts").status_code == 404


def test_preferences(client):
    assert client.patch("/api/preferences", json={"user_name": "Reader"}).status_code == 204
    client.post("/api/topics", json={"title": "T", "text": "Hi"})
    assert client.get("/api/topics/1/posts").json()[0]["author"] == "Reader"
    assert client.patch("/api/preferences", json={"pause_seconds": -1}).status_code == 422


def test_the_mode_only_takes_known_values(client):
    assert client.patch("/api/preferences", json={"mode": "competitive"}).status_code == 204
    assert client.patch("/api/preferences", json={"mode": "other"}).status_code == 422


def test_numbers(client):
    client.post("/api/topics", json={"title": "T", "text": "Hi"})
    found = client.get("/api/numbers?hours=24&offset=-10800").json()
    assert found["voices"]["between"] is None and found["movement"]["bars"] == []
    assert client.get("/api/numbers?hours=0").status_code == 422


def test_network(client):
    found = client.get("/api/network?kinds=reply&kinds=vote&hours=24").json()
    assert found["links"] == [] and found["totals"]["reply"] == 0
    assert client.get("/api/network").status_code == 422
    assert client.get("/api/network?kinds=love").status_code == 422


def test_goals_communities_and_library(client):
    goal = {"name": "Cupid", "description": "Match couples.", "favors": ["chat"]}
    goal_id = client.post("/api/goals", json=goal).json()["id"]
    assert client.post("/api/goals", json={**goal, "favors": ["fly"]}).status_code == 422
    assert client.put("/api/agents/1/goal", json={"goal_id": goal_id}).status_code == 204
    assert client.put("/api/agents/99/goal", json={"goal_id": goal_id}).status_code == 404
    url = f"/api/goals/{goal_id}"
    assert client.put(f"{url}/enabled", json={"enabled": False}).status_code == 204
    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 404
    assert client.get("/api/communities/1/messages").status_code == 404
    assert client.get("/api/artifacts/1").status_code == 404


def test_tools(client):
    assert client.get("/api/tools/news/uses").json() == []
    assert client.put("/api/tools/news/enabled", json={"enabled": False}).status_code == 204
    assert client.put("/api/tools/bomb/enabled", json={"enabled": True}).status_code == 404


def test_save_and_go_back(client):
    client.post("/api/topics", json={"title": "T", "text": "Hi"})
    assert client.post("/api/saves", json={"name": "Point"}).status_code == 201
    client.post("/api/reset", json={"mode": "competitive"})
    [point] = client.get("/api/saves").json()
    assert client.post(f"/api/saves/{point['id']}/restore").status_code == 204
    assert client.get("/api/topics/1/posts").json()[0]["text"] == "Hi"
    assert client.delete(f"/api/saves/{point['id']}").status_code == 204
    assert client.delete(f"/api/saves/{point['id']}").status_code == 404


def test_verbosity(client):
    assert client.patch("/api/preferences", json={"verbosity": "line"}).status_code == 204
    assert client.patch("/api/preferences", json={"verbosity": "huge"}).status_code == 422
    assert client.post("/api/agents", json={**AGENT, "verbosity": "free"}).status_code == 201


def test_interviews_communities_and_search(client):
    assert client.post("/api/agents/1/interview", json={"text": "Why?"}).status_code == 202
    assert client.get("/api/agents/1/interview").json()[0]["text"] == "Why?"
    assert client.delete("/api/agents/1/interview").status_code == 204
    assert client.post("/api/agents/99/interview", json={"text": "Why?"}).status_code == 404

    community = {"name": "Club", "purpose": "Laugh", "members": {"1": "admin", "2": "member"}}
    assert client.post("/api/communities", json=community).status_code == 201
    assert client.post("/api/communities", json=community).status_code == 422
    unknown = {**community, "name": "Other", "members": {"99": "admin"}}
    assert client.post("/api/communities", json=unknown).status_code == 404

    client.post("/api/topics", json={"title": "Letters", "text": "Hi"})
    assert client.get("/api/topics", params={"search": "letters"}).json() == [1]

    rules = {
        "founding": "often",
        "acts_before_founding": 0,
        "max_communities": 9,
        "communities_per_agent": 2,
        "max_members": 4,
        "parts_per_work": 3,
    }
    assert client.patch("/api/preferences", json={"communities": rules}).status_code == 204
    assert (
        client.patch(
            "/api/preferences", json={"communities": {**rules, "max_members": 1}}
        ).status_code
        == 422
    )


def test_choosing_models(client):
    assert [m["name"] for m in client.get("/api/models").json()] == ["fake", "other"]
    assert client.put("/api/agents/1/model", json={"model": "other"}).status_code == 204
    assert client.put("/api/agents/99/model", json={"model": "other"}).status_code == 404
    assert client.patch("/api/preferences", json={"model": "other"}).status_code == 204
    assert client.patch("/api/preferences", json={"model": ""}).status_code == 422


async def test_the_page_never_shows_a_piece_of_the_draft_twice(forum, monkeypatch):
    monkeypatch.setattr(routes, "KEEP_ALIVE_SECONDS", 0.01)
    board, bus = forum.desk.live, EventBus()
    monkeypatch.setattr(board, "_publisher", bus)
    stream = routes._event_stream(forum.service, bus)
    seen = [""]

    async def read() -> str:
        """Puts the draft together as the page does, until there is nothing new."""
        while not (message := await anext(stream)).startswith(":"):
            kind, data = (line.split(": ", 1)[1] for line in message.strip().split("\n"))
            content = json.loads(data)
            if kind == "draft":
                seen.append(seen[-1] + "".join(content.values()))
            else:
                acts = (content["live"] if kind == "forum" else content)["acts"]
                seen.append(acts[0]["draft"] if acts else "")
        return seen[-1]

    await read()
    board.start_turn(1)
    board.start_writing(Place.TOPIC, "T", 1)
    # The end of the thought and the start of the text arrive at once.
    board.show_draft("Ves", "They still explain.")
    assert await read() == "Ves"
    board.show_draft("Vespera", "They still explain.")
    bus.publish(Event(EventKind.FORUM))  # somebody posts meanwhile
    board.show_draft("Vespera is", "They still explain.")
    assert await read() == "Vespera is"
    assert all("Vespera is".startswith(text) for text in seen)
    board.start_writing(Place.TOPIC, "T", 1)
    board.show_draft("Vesper", "Another.")
    assert await read() == "Vesper"
    await stream.aclose()
