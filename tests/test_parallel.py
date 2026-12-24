"""Several turns at the same time."""

import asyncio
import json
import random

import pytest
from conftest import drafts, until

from agora.application.live import Act, Place
from agora.application.ports import Event, EventKind, ModelError
from agora.domain.communities import CommunityRules, Role
from agora.domain.entities import LifeEventKind
from agora.domain.policies import pick_speaker
from agora.infrastructure.event_bus import EventBus
from agora.web import routes


def busy(forum) -> set[int]:
    return {act.agent_id for act in forum.live.acts}


async def settle() -> None:
    for _ in range(300):
        await asyncio.sleep(0)


def club_of(forum, *members, admins: int = 1) -> int:
    roles = [(a.id, Role.ADMIN if i < admins else Role.MEMBER) for i, a in enumerate(members)]
    return forum.storage.communities.add("Club", "To talk.", roles, forum.now.value)


async def start(forum, turns: int, agents: int, **changes: object):
    added = [forum.add(f"Agent {i}", **changes) for i in range(agents)]
    forum.service.set_parallel(turns)
    forum.model.hold = True
    forum.engine.set_running(True)
    await settle()
    return added


async def test_one_at_a_time_by_default(running):
    await start(running, running.storage.preferences.get().parallel, 7)
    assert len(running.live.acts) == 1


@pytest.mark.parametrize(("turns", "agents", "together"), [(3, 7, 3), (3, 4, 2), (8, 7, 4)])
async def test_no_more_than_allowed_nor_than_half_of_the_agents(running, turns, agents, together):
    await start(running, turns, agents)
    assert len(running.live.acts) == len(busy(running)) == together
    assert len(drafts(running.live)) == together
    running.model.gate.set()
    await until(lambda: len(running.storage.topics.list()) >= 1)
    running.engine.set_running(False)
    running.model.hold = False
    await until(lambda: not running.live.acts)


async def test_each_turn_is_canceled_alone(running):
    agents = await start(running, 3, 7)
    first, *others = running.live.acts
    running.service.set_agent_active(first.agent_id, False)
    await until(lambda: first not in running.live.acts)
    assert all(act in running.live.acts for act in others)
    assert len(agents) == 7
    running.engine.stop()
    await until(lambda: not running.live.acts)


async def test_only_agents_of_the_same_model_overlap(running):
    for i in range(4):
        running.add(f"Common {i}", model="fake" if i % 2 else "")  # the default, named or not
    odd = [running.add(f"Odd {i}", model="other").id for i in range(4)]
    running.service.set_parallel(4)
    running.engine.set_running(True)
    seen = set()
    for _ in range(3000):
        now = busy(running)
        assert not now or now <= set(odd) or not now & set(odd)
        seen |= now
        running.now.value += 1
        await asyncio.sleep(0)
    assert len(seen) == 8  # nobody is left out


async def test_who_waits_for_another_model_is_not_passed_over(running):
    await start(running, 3, 7)
    odd = running.add("Odd", model="other")
    running.service.ask_to_speak(odd.id)
    first = running.live.acts[0]
    running.service.set_agent_active(first.agent_id, False)
    await until(lambda: first not in running.live.acts)
    await settle()
    assert len(running.live.acts) == 2 and running.live.queue == [odd.id]
    running.model.gate.set()
    await until(lambda: odd.id in busy(running))
    assert busy(running) == {odd.id}


async def test_the_pause_counts_for_each_place(running):
    for i in range(7):
        running.add(f"Agent {i}")
    running.service.set_parallel(2)
    running.service.set_pause(5)
    running.engine.set_running(True)
    await settle()
    assert not running.live.acts
    acted = [a for a in running.storage.agents.list() if a.last_turn_at]
    assert len(acted) == 2
    running.now.value += 6
    running.engine.notify()
    await settle()
    assert len([a for a in running.storage.agents.list() if a.last_turn_at]) == 4


async def test_failures_do_not_multiply(running):
    running.model.error = ModelError("Ollama is down")
    for i in range(7):
        running.add(f"Agent {i}")
    running.service.set_parallel(3)
    running.engine.set_running(True)
    await settle()
    assert len(running.model.prompts) == 3 and running.live.error == "Ollama is down"
    running.model.error = None
    running.now.value += 11
    running.engine.notify()
    await until(running.storage.topics.list)
    assert running.live.error == ""


def turn_of(forum, agent) -> asyncio.Task[None]:
    """As the engine does it, with an act of its own."""
    work = forum.turn.execute(forum.storage.agents.get(agent.id))
    return asyncio.create_task(work, context=forum.desk.live.context_of(Act()))


async def meanwhile(forum, agent, change) -> None:
    """Something happens while the agent writes."""
    forum.model.hold, forum.model.gate = True, asyncio.Event()
    turn = asyncio.create_task(forum.act(agent))
    await until(lambda: drafts(forum.live) or turn.done())
    change()
    forum.model.gate.set()
    await turn
    forum.model.hold = False


async def test_an_expelled_member_no_longer_speaks_there(forum):
    ana, bia, caio = forum.add(), forum.add("Bia"), forum.add("Caio")
    club = club_of(forum, bia, ana, caio)
    forum.model.wants("chat", text="This is a secret.")
    await meanwhile(forum, ana, lambda: forum.desk.storage.communities.remove_member(club, ana.id))
    assert "This is a secret." not in [m.text for m in forum.service.messages(club)]


async def test_two_do_not_write_the_same_part(forum):
    ana, bia, caio = forum.add(), forum.add("Bia"), forum.add("Caio")
    club = club_of(forum, ana, bia, caio)
    forum.model.wants(
        "write_together", title="Fog", kind="story", project="A trip.", text="It was a dark night."
    )
    await forum.act(ana)
    forum.model.hold = True
    turns = [turn_of(forum, agent) for agent in (bia, caio)]
    await until(lambda: len(drafts(forum.live)) == 2)
    forum.model.gate.set()
    await asyncio.gather(*turns)
    assert forum.storage.communities.get(club).work.written == 2
    late = [
        a
        for a in (bia, caio)
        if LifeEventKind.SILENCE in {e.kind for e in forum.storage.agents.events(a.id)}
    ]
    assert len(late) == 1


async def test_two_do_not_found_the_same_community(forum):
    agents = [forum.add(), forum.add("Bia")]
    forum.service.set_community_rules(CommunityRules(acts_before_founding=0))
    forum.model.wants("found_community", name="Club", purpose="To talk.")
    await asyncio.gather(*(turn_of(forum, agent) for agent in agents))
    assert len(forum.storage.communities.list()) == 1


async def test_the_drafts_of_all_reach_the_page(forum, monkeypatch):
    monkeypatch.setattr(routes, "KEEP_ALIVE_SECONDS", 0.01)
    board, bus = forum.desk.live, EventBus()
    monkeypatch.setattr(board, "_publisher", bus)
    stream = routes._event_stream(forum.service, bus)
    page: dict[int, str] = {}

    async def read() -> None:
        while not (message := await anext(stream)).startswith(":"):
            kind, data = (line.split(": ", 1)[1] for line in message.strip().split("\n"))
            content = json.loads(data)
            if kind == "draft":
                for id, text in content.items():
                    page[int(id)] += text
            else:
                acts = (content["live"] if kind == "forum" else content)["acts"]
                page.clear()
                page.update({act["id"]: act["draft"] for act in acts})

    await read()
    acts = [Act(), Act()]
    contexts = [board.context_of(act) for act in acts]
    for number, context in enumerate(contexts, 1):
        context.run(board.start_turn, number)
        context.run(board.start_writing, Place.TOPIC, "T", 1)
    rng, texts = random.Random(2), ["", ""]
    for _ in range(200):
        i = rng.randrange(2)
        texts[i] += rng.choice(["a", "bc", " d"])
        contexts[i].run(board.show_draft, texts[i])
        if rng.random() < 0.1:
            bus.publish(Event(rng.choice([EventKind.FORUM, EventKind.LIVE])))
        if rng.random() < 0.3:
            await read()
    await read()
    assert page == {act.id: text for act, text in zip(acts, texts, strict=True)}
    await stream.aclose()


def test_with_nobody_busy_the_draw_is_the_same_as_before(forum):
    agents = [forum.add(f"Agent {i}") for i in range(5)]
    drawn = {pick_speaker(agents, random.Random(seed)).id for seed in range(50)}
    assert drawn == {a.id for a in agents[:3]}
