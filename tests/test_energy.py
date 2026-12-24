import pytest

from agora.domain.actions import Action
from agora.domain.communities import Role
from agora.domain.energy import MOST, START, Mode, affordable
from agora.domain.entities import LifeEventKind


def energy(forum, agent):
    return forum.storage.agents.get(agent.id).energy


@pytest.fixture
def rivals(forum):
    """Two agents in a competitive forum, one of whom opened the only topic."""
    ana, bia = forum.add("Ana"), forum.add("Bia")
    forum.service.set_mode(Mode.COMPETITIVE)
    return ana, bia


async def test_a_free_forum_costs_nothing(forum):
    ana = forum.add()
    forum.service.open_topic("T", "Hi")
    await forum.act(ana)
    assert energy(forum, ana) == START
    assert all("costs energy" not in p.user for p in forum.model.prompts)


async def test_posting_costs_and_being_answered_yields(forum, rivals):
    ana, bia = rivals
    forum.model.wants("discuss")
    await forum.act(ana)
    assert energy(forum, ana) == START - 2
    forum.model.wants("reply")
    await forum.act(bia)
    assert (energy(forum, ana), energy(forum, bia)) == (START - 1, START - 2)
    forum.service.reply(1, "I read you.")  # the attention of the user counts too
    assert energy(forum, bia) == START - 1


async def test_support_moves_energy_and_is_remembered(forum, rivals):
    ana, bia = rivals
    forum.model.wants("discuss")
    await forum.act(ana)
    forum.model.wants("reply", supports="Ana")
    await forum.act(bia)
    assert (energy(forum, ana), energy(forum, bia)) == (START, START - 3)
    events = forum.storage.agents.events(ana.id)
    assert [e.text for e in events if e.kind is LifeEventKind.ENERGY] == ["Got energy from Bia."]


async def test_support_can_be_given_in_private(forum, rivals):
    ana, bia = rivals
    forum.service.create_community("Club", "Plot.", {ana.id: Role.ADMIN, bia.id: Role.MEMBER})
    forum.model.wants("chat", supports="Bia")
    await forum.act(ana)
    assert (energy(forum, ana), energy(forum, bia)) == (START - 1, START + 1)


async def test_without_energy_an_agent_rests_and_comes_back(forum, rivals):
    ana, _ = rivals
    forum.service.open_topic("T", "Hi")
    forum.storage.agents.change_energy(ana.id, 2 - START)
    forum.model.wants("reply")
    await forum.act(ana)
    assert energy(forum, ana) == 0
    assert "Ran out" in forum.storage.agents.events(ana.id)[-1].text
    forum.service.reply(1, "And then?")
    forum.storage.agents.change_energy(ana.id, -MOST)
    forum.model.wants("stay_quiet", "reply")
    forum.model.prompts.clear()
    await forum.act(ana)
    decision = next(p for p in forum.model.prompts if "wish_1" in p.user)
    assert "- reply:" not in decision.user and "You have 0 of" in decision.user
    assert energy(forum, ana) <= 1 and forum.storage.agents.get(ana.id).post_count == 1


async def test_whoever_the_user_calls_speaks_without_energy(forum, rivals):
    ana, _ = rivals
    forum.service.open_topic("T", "Hi")
    forum.storage.agents.change_energy(ana.id, -MOST)
    await forum.act(ana, must_post=True)
    assert forum.storage.agents.get(ana.id).post_count == 1
    assert energy(forum, ana) == 0


def test_everybody_enters_a_competition_with_the_same(forum, rivals):
    ana, _ = rivals
    forum.storage.agents.change_energy(ana.id, MOST)
    assert energy(forum, ana) == MOST
    forum.service.set_mode(Mode.COMPETITIVE)  # already in it: nothing changes
    assert energy(forum, ana) == MOST
    forum.service.set_mode(Mode.FREE)
    forum.service.set_mode(Mode.COMPETITIVE)
    assert energy(forum, ana) == START
    forum.storage.agents.change_energy(ana.id, 2)
    forum.service.start_over()
    assert energy(forum, ana) == START


def test_what_can_be_afforded():
    assert affordable([Action.REPLY, Action.FOUND, Action.TALK], 2) == {Action.REPLY, Action.TALK}
