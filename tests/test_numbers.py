import pytest

from agora.application.numbers import measure
from agora.domain.communities import CommunityRules, Message, Role
from agora.domain.energy import START, Mode
from agora.domain.entities import LifeEvent, LifeEventKind, Post, TopicKind
from agora.domain.numbers import (
    SAMPLE,
    Act,
    answers_to_invitations,
    compare_voices,
    likeness,
    meaningful_words,
    movement,
)

HOUR = 3600


def act(at, agent_id=1, text="Hi", private=False):
    return Act(at, agent_id, f"A{agent_id}", text, private)


def words(prefix, count=SAMPLE):
    """Made-up words, all different: numbers do not count as letters."""
    letters = "abcdefghij"
    return " ".join(prefix + "".join(letters[int(d)] for d in f"{i:03}") for i in range(count))


def test_bars_cover_everything_including_silence():
    found = movement([act(0), act(30), act(HOUR, private=True)], 0, HOUR)
    assert found.bar_seconds == 300
    assert [(b.posts, b.messages) for b in found.bars] == [(2, 0), *[(0, 0)] * 11, (0, 1)]


@pytest.mark.parametrize("days", [0, 1, 45, 4000])
def test_there_are_never_too_many_bars(days):
    acts = [act(1000), act(1000 + days * 24 * HOUR)]
    bars = movement(acts, acts[0].at, acts[-1].at).bars
    assert len(bars) <= 31 and sum(b.posts for b in bars) == 2


def test_long_bars_start_at_the_midnight_of_the_user():
    acts = [act(5 * 24 * HOUR), act(30 * 24 * HOUR)]
    offset = -3 * HOUR
    bars = movement(acts, acts[0].at, acts[-1].at, offset).bars
    assert all((b.at + offset) % (24 * HOUR) == 0 for b in bars)
    assert movement([], 0, 0).bars == []


def test_only_whoever_was_invited_answers_an_invitation():
    kinds = LifeEventKind
    story = [(1, kinds.JOINED), (1, kinds.INVITED), (1, kinds.DECLINED), (2, kinds.INVITED)]
    story += [(2, kinds.JOINED), (2, kinds.JOINED)]
    events = [LifeEvent(id, "A", kind, "", at) for at, (id, kind) in enumerate(story)]
    assert answers_to_invitations(events) == [(2, False), (4, True)]


def test_names_and_connecting_words_do_not_count():
    assert meaningful_words("Ana, the BODY is not que the corpo!", frozenset({"ana"})) == [
        "body",
        "corpo",
    ]


def test_likeness_goes_from_nothing_to_the_same():
    assert likeness(["a", "b"], ["c"]) == 0 == likeness([], ["a"])
    assert likeness(["a", "b", "a", "b"], ["b", "a"]) == pytest.approx(1)


def test_voices_are_compared_with_the_others_and_with_themselves():
    same, own = words("same"), words("own")
    texts = [(1, same), (2, same), (3, own)] * 2
    acts = [act(i, id, text) for i, (id, text) in enumerate(texts)]
    found = compare_voices(acts, {1: "A1", 2: "A2", 3: "A3", 4: "Silent"})
    assert found.between == pytest.approx(1 / 3)
    assert found.within == pytest.approx(1)
    assert [v.agent_id for v in found.voices][-1] == 3
    assert (found.voices[0].closest, found.voices[0].likeness) == pytest.approx((1, 0.5))
    assert {(w.agents, w.uses) for w in found.words} == {(2, 4)}


def test_periods_show_voices_coming_together():
    acts = []
    for turn in range(8):
        for id in (1, 2):
            acts.append(act(len(acts), id, words("same" if turn >= 4 else f"own{'xy'[id - 1]}")))
    [first, *_, last] = compare_voices(acts, {1: "A", 2: "B"}).periods
    assert (first[1], last[1]) == pytest.approx((0, 1))


def test_too_little_text_says_nothing():
    found = compare_voices([act(1, 1, "Body"), act(2, 2, "Body")], {1: "A", 2: "B"})
    assert (found.between, found.within, found.voices, found.periods) == (None, None, [], [])


def test_an_empty_forum_has_numbers_too(forum):
    found = measure(forum.storage, 5)
    assert (found.start, found.end, found.movement.bars, found.energy) == (5, 5, [], [])


async def test_energy_and_gifts_are_recorded(forum):
    ana, bia = forum.add("Ana"), forum.add("Bia")
    forum.service.set_mode(Mode.COMPETITIVE)
    forum.model.wants("discuss")
    await forum.act(ana)
    forum.model.wants("reply", supports="Ana")
    await forum.act(bia)
    forum.model.wants("reply", supports="Bia")
    await forum.act(ana)
    found = forum.service.numbers()
    line = next(line for line in found.energy if line.agent_id == ana.id)
    assert line.start == START and [value for _, value in line.changes][:2] == [3, 4]
    assert line.changes[-1][1] == line.now == forum.storage.agents.get(ana.id).energy
    [alliance] = found.alliances
    assert (alliance.given, alliance.returned) == (1, 1)
    forum.service.start_over()
    assert not forum.storage.energy.changes() and not forum.storage.energy.gifts()


def test_entering_the_competition_is_a_change_only_for_who_had_another_energy(forum):
    ana, _ = forum.add("Ana"), forum.add("Bia")
    forum.storage.agents.change_energy(ana.id, 2)
    forum.service.set_mode(Mode.COMPETITIVE)
    [change] = forum.storage.energy.changes()
    assert (change.agent_id, change.before, change.after) == (ana.id, START + 2, START)


def test_the_latest_hours_count_back_from_the_latest_event(forum):
    ana, bia = forum.add("Ana"), forum.add("Bia")
    forum.storage.topics.add("T", Post("Ana", "Old", 0, ana.id), TopicKind.DISCUSSION)
    forum.storage.topics.add_post(1, Post("Host", "Mine", 10 * HOUR))  # the user is not counted
    forum.storage.topics.add_post(1, Post("Bia", "New", 10 * HOUR, bia.id))
    forum.service.set_community_rules(CommunityRules())
    club = forum.service.create_community("Club", "Plot.", {ana.id: Role.ADMIN})
    forum.storage.communities.add_message(club, Message("Ana", "Psst", 10 * HOUR + 60, ana.id))
    everything, latest = forum.service.numbers(), forum.service.numbers(1)
    assert [(s.name, s.posts, s.messages) for s in everything.speakers] == [
        ("Ana", 1, 1),
        ("Bia", 1, 0),
    ]
    assert sum(s.posts for s in latest.speakers) == 1
    assert (latest.communities[0].messages, latest.without_community) == (1, ["Bia"])
    assert (latest.accepted, latest.declined, latest.pending) == (0, 0, 0)
