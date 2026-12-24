"""Assemblies, pots and what agents remember of each other, all only in a competition."""

import pytest

from agora.application.ports import ModelError
from agora.domain.assembly import ROUNDS_BETWEEN, Assembly, Vote, tally, waited_for, winners
from agora.domain.communities import CommunityRules, Role
from agora.domain.energy import MOST, MOST_POT, START, START_POT, Gift, Mode
from agora.domain.entities import TopicKind

PRIZE = 3  # one for each agent


def energy(forum, agent):
    return forum.storage.agents.get(agent.id).energy


@pytest.fixture
def trio(forum):
    agents = [forum.add(name) for name in ("Ana", "Bia", "Caio")]
    forum.service.set_community_rules(CommunityRules(max_communities=0))
    forum.service.open_topic("T", "Hi")
    forum.service.set_mode(Mode.COMPETITIVE)
    return agents


@pytest.fixture
def club(forum, trio):
    ana, bia, _ = trio
    id = forum.service.create_community("Club", "Plot.", {ana.id: Role.ADMIN, bia.id: Role.MEMBER})
    return forum.storage.communities.get(id)


async def open_assembly(forum, trio):
    forum.model.wants("stay_quiet")
    for _ in range(ROUNDS_BETWEEN):
        for agent in trio:
            assert forum.storage.assemblies.current() is None
            await forum.act(agent)
    forum.now.value += 1
    return forum.storage.assemblies.current()


async def hold(forum, trio, *votes):
    """An assembly up to the result, in which each one votes for the name in its place."""
    assembly = await open_assembly(forum, trio)
    for agent in trio:
        await forum.act(agent)
    for agent, vote in zip(trio, votes, strict=True):
        forum.model.answers["vote"] = vote
        await forum.act(agent)
    return assembly


def decision_of(forum):
    return next(p.user for p in forum.model.prompts if "wish_1" in p.user)


def texts(forum, topic_id):
    return [p.text for p in forum.storage.topics.posts(topic_id)]


async def test_there_are_no_politics_in_a_free_forum(forum):
    agents = [forum.add(name) for name in ("Ana", "Bia", "Caio")]
    forum.service.open_topic("T", "Hi")
    forum.service.create_community(
        "Club", "Plot.", {agents[0].id: Role.ADMIN, agents[1].id: Role.MEMBER}
    )
    for wish in ("chat", "reply", "stay_quiet", "discuss", "write_together") * 2:
        for agent in agents:
            forum.model.wants(wish)
            await forum.act(agent)
    assert forum.storage.assemblies.count() == 0
    assert forum.storage.communities.list()[0].pot == START_POT
    said = " ".join(p.system + p.user for p in forum.model.prompts)
    assert not [w for w in ("energy", "assembl", " pot ", "hand_out", "owe") if w in said]


async def test_an_assembly_goes_from_speeches_to_votes_to_the_division(forum, trio):
    ana, bia, caio = trio
    assembly = await open_assembly(forum, trio)
    topic = forum.storage.topics.get(assembly.topic_id)
    assert (assembly.prize, topic.kind) == (PRIZE, TopicKind.ASSEMBLY)
    before = [energy(forum, a) for a in trio]
    await forum.act(ana)
    status = forum.service.snapshot().assembly
    assert (status.voting, status.waited_for) == (False, [bia.id, caio.id])
    await forum.act(bia)
    await forum.act(caio)
    assert forum.service.snapshot().assembly.voting
    for agent, vote in ((ana, "Caio"), (bia, "Caio"), (caio, "Bia")):
        forum.model.answers["vote"] = vote
        await forum.act(agent)
        assert f'"{agent.profile.name}"' not in str(forum.model.prompts[-1].json_schema)
    assert [energy(forum, a) for a in trio] == before  # speaking and voting are free
    assert "Caio: 2 (Ana, Bia)" in texts(forum, topic.id)[-1]
    assert forum.service.snapshot().assembly is None

    forum.storage.agents.change_energy(caio.id, -MOST)
    forum.storage.agents.change_energy(ana.id, 5 - before[0])
    forum.model.answers |= {"to_1": "Ana", "amount_1": 2}
    await forum.act(caio)
    assert (energy(forum, ana), energy(forum, caio)) == (7, PRIZE - 2)
    assert texts(forum, topic.id)[-1].startswith("Keeps 1. Gives: Ana 2.")
    [gift] = forum.storage.energy.gifts()
    assert (gift.giver_id, gift.receiver_id, gift.amount) == (caio.id, ana.id, 2)

    forum.model.prompts.clear()
    await forum.act(bia)  # voted for the winner and got nothing
    decision = decision_of(forum)
    assert (
        "Caio: In the latest assembly they voted for you. You voted for them, they won" in decision
    )
    assert "since then they gave you nothing" in decision


async def test_a_tie_splits_the_prize_and_loses_the_rest(forum, trio):
    await hold(forum, trio, "Bia", "Ana", "")  # Caio wastes the vote
    wins = [forum.storage.assemblies.win_of(a.id) for a in trio]
    assert [w and w.amount for w in wins] == [1, 1, None]


async def test_nobody_wins_without_votes(forum, trio):
    assembly = await hold(forum, trio, "", "", "")
    assert "is lost" in texts(forum, assembly.topic_id)[-1]
    assert not any(forum.storage.assemblies.win_of(a.id) for a in trio)


async def test_the_winner_can_feed_a_pot_and_never_gives_more_than_there_is(forum, trio, club):
    await hold(forum, trio, "Bia", "Caio", "Bia")
    pot = "the pot of “Club”"
    forum.model.answers |= {"to_1": pot, "amount_1": 2, "to_2": "Ana", "amount_2": 3}
    ana, bia, _ = trio
    forum.storage.agents.change_energy(ana.id, -MOST)
    forum.storage.agents.change_energy(bia.id, -MOST)
    await forum.act(bia)
    assert forum.storage.communities.get(club.id).pot == START_POT + 2
    assert (energy(forum, ana), energy(forum, bia)) == (1, 0)


async def test_whoever_fails_after_voting_does_not_vote_again(forum, trio):
    ana = trio[0]
    assembly = await open_assembly(forum, trio)
    for agent in trio:
        await forum.act(agent)
    forum.model.answers["vote"] = "Bia"

    async def fail(_):
        raise ModelError("Out of memory.")

    after, turn = forum.turn._inner_life.after_turn, forum.turn
    turn._inner_life.after_turn = fail
    with pytest.raises(ModelError):
        await forum.act(ana)
    turn._inner_life.after_turn = after
    forum.model.wants("stay_quiet")
    await forum.act(ana)
    assert len(forum.storage.assemblies.current().votes) == 1
    assert sum("Votes for" in text for text in texts(forum, assembly.topic_id)) == 1


async def test_an_agent_that_leaves_does_not_hold_up_the_assembly(forum, trio):
    ana, bia, caio = trio
    await open_assembly(forum, trio)
    await forum.act(ana)
    await forum.act(bia)
    forum.service.set_agent_active(caio.id, False)
    forum.model.answers["vote"] = "Ana"
    await forum.act(bia)
    assert [v.voter for v in forum.storage.assemblies.current().votes] == ["Bia"]


async def test_changing_the_mode_ends_the_assembly(forum, trio):
    assembly = await open_assembly(forum, trio)
    forum.service.set_mode(Mode.FREE)
    assert forum.storage.assemblies.current() is None
    assert "without a decision" in texts(forum, assembly.topic_id)[-1]
    forum.service.start_over()
    assert forum.storage.assemblies.count() == 0


async def test_deleting_the_topic_ends_the_assembly(forum, trio):
    assembly = await open_assembly(forum, trio)
    forum.service.delete_topic(assembly.topic_id)
    assert forum.storage.assemblies.current() is None
    forum.model.wants("stay_quiet")
    await forum.act(trio[0])


async def test_the_pot_pays_for_the_chat_until_it_is_empty(forum, trio, club):
    ana, bia, _ = trio
    forum.model.wants("chat")
    for agent in (ana, bia, ana):
        await forum.act(agent)
    assert forum.storage.communities.get(club.id).pot == 0
    assert (energy(forum, ana), energy(forum, bia)) == (START, START)
    forum.model.prompts.clear()
    await forum.act(bia)
    decision = decision_of(forum)
    assert "- chat:" not in decision and "- write_together:" not in decision
    assert "its chat is mute" in decision and "- fund_community:" in decision

    has = energy(forum, bia)
    forum.model.wants("fund_community", community="Club", amount=2, words="Your turn.")
    await forum.act(bia)
    assert (forum.storage.communities.get(club.id).pot, energy(forum, bia)) == (2, has - 2)
    assert "Bia put 2" in forum.storage.communities.messages(club.id)[-1].text
    forum.model.prompts.clear()
    forum.model.wants("chat")
    await forum.act(ana if forum.storage.communities.get(club.id).last_agent_id != ana.id else bia)
    assert "put energy in it so far: Bia 2" in " ".join(p.user for p in forum.model.prompts)


async def test_whoever_runs_a_community_can_pocket_the_pot(forum, trio, club):
    ana, bia, _ = trio
    forum.model.wants("hand_out_pot", to="Ana", amount=2)
    await forum.act(ana)
    assert energy(forum, ana) == START + 2
    assert "Ana took 2" in forum.storage.communities.messages(club.id)[-1].text
    forum.model.wants("hand_out_pot", to="Bia", amount=9)  # more than what is left
    await forum.act(ana)
    assert energy(forum, bia) == START + START_POT - 2
    forum.model.prompts.clear()
    forum.model.wants("stay_quiet")
    await forum.act(bia)
    assert "- hand_out_pot:" not in decision_of(forum)


def test_pots_have_a_limit_and_start_over_with_the_competition(forum, club):
    forum.storage.communities.change_pot(club.id, 99)
    assert forum.storage.communities.get(club.id).pot == MOST_POT
    forum.service.set_mode(Mode.FREE)
    forum.service.set_mode(Mode.COMPETITIVE)
    assert forum.storage.communities.get(club.id).pot == START_POT


def test_agents_know_who_owes_whom(forum, trio):
    ana, bia, caio = trio
    for giver, receiver, amount in ((ana, bia, 3), (caio, ana, 1), (ana, caio, 1)):
        forum.storage.energy.add_gift(Gift(giver.id, receiver.id, 1, amount))
    known = forum.service._energy.standing(ana)
    assert "Bia: you gave them 3 of energy and got nothing back. They owe you." in known
    assert "Caio: you gave them 1 of energy and they gave you 1. You are even." in known
    assert "Ana: they gave you 3" in forum.service._energy.standing(bia)


def test_votes_are_counted_and_ties_kept():
    votes = [Vote(1, "A", 2, "B"), Vote(2, "B", 1, "A"), Vote(3, "C", 1, "A"), Vote(4, "D", 2, "B")]
    assert [t.candidate for t in winners(tally(votes))] == ["B", "A"]
    assert [t.candidate for t in winners(tally(votes[:3]))] == ["A"]


def test_everybody_gets_one_turn_in_each_phase(forum):
    ana, bia = forum.add("Ana"), forum.add("Bia")
    forum.storage.agents.record_turn(ana.id, 5)
    agents = forum.storage.agents.list()
    assert [a.id for a in waited_for(Assembly(1, 1, 3, opened_at=4), agents)] == [bia.id]
    voting = Assembly(1, 1, 3, opened_at=4, voting_since=5)
    assert [a.id for a in waited_for(voting, agents)] == [ana.id, bia.id]
