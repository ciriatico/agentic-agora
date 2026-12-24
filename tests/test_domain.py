import random

import pytest
from conftest import profile

from agora.domain.actions import Action
from agora.domain.communities import Community, Member, Role, power_moves, successor
from agora.domain.entities import Agent, Topic, ValidationError
from agora.domain.goals import Follower, Goal, draw_goal
from agora.domain.policies import (
    ForumRules,
    Situation,
    allowed_actions,
    boredom,
    draw_action,
    pick_speaker,
    replyable_topics,
)
from agora.domain.safety import BlockedContentError, ensure_adults_only

RULES = ForumRules()


def topic(id: int, posts: int = 1, last_agent: int | None = None, at: float = 0) -> Topic:
    return Topic(id, f"T{id}", posts, "somebody", last_agent, at)


def agent(id: int, **changes) -> Agent:
    return Agent(**{"id": id, "profile": profile(), "active": True, "post_count": 0, **changes})


@pytest.mark.parametrize(
    "changes", [{"age": 17}, {"age": 121}, {"name": "  "}, {"persona": ""}, {"temperature": 3}]
)
def test_rejects_invalid_profiles(changes):
    with pytest.raises(ValidationError):
        profile(**changes)


def allowed(who: Agent, topics=(), communities=(), agents=None, **changes) -> frozenset[Action]:
    agents = agents if agents is not None else [who, agent(99)]
    return allowed_actions(Situation(who, topics, communities, agents, **changes), RULES)


def community(*members: tuple[int, Role], **changes) -> Community:
    people = tuple(Member(id, f"A{id}", role, id) for id, role in members)
    return Community(1, "Club", "Laugh", people, **changes)


def test_newcomers_in_an_empty_forum_can_only_open_topics_and_work():
    assert allowed(agent(1)) == {Action.DISCUSS, Action.STORY, Action.WORK}


def test_agent_does_not_reply_to_itself_or_to_full_topics():
    topics = [topic(1, last_agent=1), topic(2, last_agent=2), topic(3, posts=40), topic(4)]
    assert [t.id for t in replyable_topics(agent(1), topics, RULES)] == [2, 4]


def test_new_topic_waits_for_the_newest_to_mature():
    assert Action.DISCUSS not in allowed(agent(1), [topic(1, 9), topic(2, 3)])
    assert Action.DISCUSS in allowed(agent(1), [topic(1), topic(2, 4)])


def test_boredom_grows_with_repetition_and_removes_the_topic():
    tired = agent(1, recent_topic_ids=(1, 1, 2, 1, 1, 1, 1))
    assert boredom(tired, 1, RULES) == 1
    assert boredom(tired, 2, RULES) == pytest.approx(1 / 6)
    assert [t.id for t in replyable_topics(tired, [topic(1), topic(2)], RULES)] == [2]


def test_creating_agents_costs_posts_and_respects_the_limit():
    def can_create(posts, children=0, population=5):
        parent = agent(1, post_count=posts, child_count=children)
        return Action.CREATE in allowed(parent, agents=[parent] * population)

    assert not can_create(7)
    assert can_create(8)
    assert not can_create(8, children=1)
    assert can_create(16, children=1)
    assert not can_create(50, population=12)


def test_speaker_comes_from_the_half_waiting_longest():
    agents = [
        agent(1, last_turn_at=50),
        agent(2, last_turn_at=10),
        agent(3),
        agent(4, last_turn_at=90),
        agent(5, active=False),
    ]
    picked = {pick_speaker(agents, random.Random(s)).id for s in range(30)}
    assert picked == {2, 3}


def test_nobody_speaks_when_everyone_is_off():
    assert pick_speaker([agent(1, active=False)], random.Random()) is None


def test_the_strongest_desire_usually_wins():
    options = frozenset({Action.REPLY, Action.DISCUSS})
    desires = {Action.DISCUSS: 0.9, Action.REPLY: 0.05, Action.CREATE: 1}
    rng = random.Random(1)
    drawn = [draw_action(desires, options, rng) for _ in range(200)]
    assert 170 < drawn.count(Action.DISCUSS) < 200
    assert set(drawn) == options
    assert draw_action({}, options, rng) is Action.REPLY


def test_the_goal_pushes_even_what_was_not_wanted():
    goal = Goal("Write", "Write a lot.", frozenset({Action.WORK}))
    options = frozenset({Action.REPLY, Action.WORK})

    def works(goal):
        rng = random.Random(1)
        drawn = [draw_action({Action.REPLY: 1}, options, rng, goal) for _ in range(300)]
        return drawn.count(Action.WORK)

    assert works(None) == 0
    assert 90 < works(goal) < 160


def test_crowded_goals_attract_less():
    crowd = tuple(Follower(id, False) for id in range(5))
    favors = frozenset({Action.WORK})
    goals = [Goal("A", "a", favors, followers=crowd, id=1), Goal("B", "b", favors, id=2)]
    rng = random.Random(1)
    drawn = [draw_goal({1: 1.0, 2: 0.6}, goals, rng).name for _ in range(200)]
    assert drawn.count("B") > drawn.count("A") > 0
    assert draw_goal({}, goals, rng) in goals


def test_goals_need_a_valid_activity():
    for favors in (frozenset(), frozenset({Action.RULE})):
        with pytest.raises(ValidationError):
            Goal("X", "Y", favors)


def test_research_waits_until_the_last_one_was_used():
    veteran = agent(1, post_count=3, message_count=1)
    assert Action.RESEARCH in allowed(veteran, has_tools=True, acts_at_last_research=3)
    assert Action.RESEARCH not in allowed(veteran, has_tools=True, acts_at_last_research=4)
    assert Action.RESEARCH not in allowed(veteran)


def test_only_admins_invite_and_rule():
    club = community((1, Role.ADMIN), (2, Role.MEMBER))
    people = [agent(1), agent(2), agent(3)]
    powers = {Action.INVITE, Action.RULE}
    assert powers <= allowed(people[0], communities=[club], agents=people)
    assert not powers & allowed(people[1], communities=[club], agents=people)
    everyone_invited = frozenset({(1, 3)})
    assert Action.INVITE not in allowed(
        people[0], communities=[club], agents=people, invited=everyone_invited
    )


def test_founding_needs_experience_and_no_other_command():
    veteran = agent(1, message_count=4)
    assert Action.FOUND not in allowed(agent(1))
    assert Action.FOUND in allowed(veteran)
    assert Action.FOUND not in allowed(veteran, communities=[community((1, Role.ADMIN))])


def test_talking_needs_company_and_a_turn():
    pair = [(1, Role.ADMIN), (2, Role.MEMBER)]
    assert Action.TALK in allowed(agent(1), communities=[community(*pair)])
    assert Action.TALK not in allowed(agent(1), communities=[community(*pair, last_agent_id=1)])
    assert Action.TALK not in allowed(agent(1), communities=[community(pair[0])])


def test_power_moves_and_succession():
    club = community((1, Role.ADMIN), (2, Role.MEMBER), (3, Role.ADMIN))
    assert [str(m) for m in power_moves(club, 1)] == [
        "expel A2",
        "promote A2",
        "hand command to A2",
        "expel A3",
        "demote A3",
    ]
    assert not power_moves(club, 2)
    assert successor(club, 1) is None
    assert successor(community((1, Role.ADMIN), (2, Role.MEMBER)), 1).agent_id == 2


@pytest.mark.parametrize(
    "text",
    [
        "uma criança",
        "ela é adolescente",
        "menor de idade",
        "ela tem 15 anos",
        "Novinhas",
        "um guri",
        "a child",
        "Teenagers",
        "she is 15 years old",
        "a sixteen-year-old",
        "when I was 17.",
        "in high school",
    ],
)
def test_guard_blocks_minors(text):
    with pytest.raises(BlockedContentError):
        ensure_adults_only("texto normal", text)


@pytest.mark.parametrize(
    "text",
    [
        "com 10 anos de prática",
        "ela tem 35 anos",
        "há dez anos",
        "há 4 anos",
        "Um menor mal",
        "ten years of practice",
        "she is 35 years old",
        "a minor detail",
        "no kidding, at 10 I went to bed",
        "we were 12 people in the room",
    ],
)
def test_guard_lets_adult_text_through(text):
    ensure_adults_only(text)
