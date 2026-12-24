"""Rules about who speaks and what each one can do."""

import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from agora.domain.actions import Action
from agora.domain.communities import Community, CommunityRules, Frequency, power_moves
from agora.domain.energy import CHAT, MOST_POT, NEED, SEEKS_ALLIES, affordable
from agora.domain.entities import Agent, Topic
from agora.domain.goals import Goal

POSTING = frozenset({Action.REPLY, Action.DISCUSS, Action.STORY})

# Multiplies the declared wish, so that bureaucracy and silence do not smother conversation.
ACTION_WEIGHT: Mapping[Action, float] = {
    Action.REPLY: 1.2,
    Action.WORK: 0.6,
    Action.COWRITE: 0.8,
    Action.RESEARCH: 0.6,
    Action.PASS: 0.5,
    Action.INVITE: 0.8,
    Action.FOUND: 0.6,
    Action.RULE: 0.25,
    Action.FUND: 0.8,
    Action.ALLOCATE: 0.4,
    Action.CREATE: 0.3,
    Action.LEAVE: 0.1,
    Action.RETHINK: 0.2,
}

# Applied to founding and inviting: more communities without guests would only be empty rooms.
FOUNDING_WEIGHT: Mapping[Frequency, float] = {
    Frequency.RARELY: 0.5,
    Frequency.OFTEN: 2,
}

# What the goal favors gets a minimum wish and weighs more in the draw.
GOAL_DESIRE = 0.35
GOAL_WEIGHT = 2.5


@dataclass(frozen=True)
class ForumRules:
    posts_before_new_topic: int = 4  # the newest topic needs this many before another
    max_posts_per_topic: int = 40  # from then on agents no longer reply to it
    topics_offered: int = 8
    bored_after: int = 6  # recent posts in a topic until the agent tires of it
    max_agents: int = 12  # with one GPU, more would keep each one quiet for too long
    acts_per_child: int = 8  # posts and messages each created agent costs its creator
    notes_before_artifact: int = 2  # steps taken before writing the work
    invention_chance: float = 0.3  # of inventing a goal rather than picking one
    max_goals: int = 20  # from then on agents only pick existing ones
    communities: CommunityRules = field(default_factory=CommunityRules)


@dataclass(frozen=True)
class Situation:
    """What is within reach of an agent at the moment it has the floor."""

    agent: Agent
    topics: Sequence[Topic]
    communities: Sequence[Community]
    agents: Sequence[Agent]
    invited: frozenset[tuple[int, int]] = frozenset()  # (community, agent) still unanswered
    has_tools: bool = False
    acts_at_last_research: int | None = None
    may_rethink: bool = False  # follows a goal it chose itself
    competitive: bool = False  # acts cost energy


def boredom(agent: Agent, topic_id: int, rules: ForumRules) -> float:
    """From 0 to 1: how tired the agent is of a topic. Posting elsewhere lets it rest."""
    return min(1.0, agent.recent_topic_ids.count(topic_id) / rules.bored_after)


def highest_boredom(agent: Agent, rules: ForumRules) -> float:
    return max((boredom(agent, id, rules) for id in set(agent.recent_topic_ids)), default=0.0)


def replyable_topics(agent: Agent, topics: Sequence[Topic], rules: ForumRules) -> list[Topic]:
    """Nobody replies to themselves, to closed topics or to those they are tired of."""
    recent = sorted(topics, key=lambda t: t.last_post_at, reverse=True)
    return [
        t
        for t in recent
        if t.last_agent_id != agent.id
        and t.post_count < rules.max_posts_per_topic
        and boredom(agent, t.id, rules) < 1
    ][: rules.topics_offered]


def talkable(agent: Agent, communities: Sequence[Community]) -> list[Community]:
    """Communities with somebody to talk to and where the last word was not the agent's."""
    return [
        c
        for c in communities
        if c.member(agent.id) and len(c.members) > 1 and c.last_agent_id != agent.id
    ]


def with_voice(communities: Sequence[Community]) -> list[Community]:
    """In a competition, whose pot can still pay for a message."""
    return [c for c in communities if c.pot >= CHAT]


def fundable(agent: Agent, communities: Sequence[Community]) -> list[Community]:
    return [
        c
        for c in communities
        if c.member(agent.id) and len(c.members) > 1 and c.pot < MOST_POT and agent.energy
    ]


def with_pot_in_hand(agent: Agent, communities: Sequence[Community]) -> list[Community]:
    """Whose energy the agent can hand out."""
    return [c for c in communities if c.is_admin(agent.id) and len(c.members) > 1 and c.pot]


def writable_together(agent: Agent, communities: Sequence[Community]) -> list[Community]:
    """Where it can start a joint work or add to one. Nobody writes two parts in a row."""
    return [
        c
        for c in communities
        if c.member(agent.id)
        and len(c.members) > 1
        and (c.work is None or c.work.last_agent_id != agent.id)
    ]


def invitable(
    community: Community,
    agents: Sequence[Agent],
    invited: frozenset[tuple[int, int]],
    rules: ForumRules,
) -> list[Agent]:
    pending = sum(1 for community_id, _ in invited if community_id == community.id)
    if len(community.members) + pending >= rules.communities.max_members:
        return []
    return [
        a
        for a in agents
        if a.active and not community.member(a.id) and (community.id, a.id) not in invited
    ]


def allowed_actions(s: Situation, rules: ForumRules) -> frozenset[Action]:
    agent, limits = s.agent, rules.communities
    newest = max(s.topics, key=lambda t: t.id, default=None)
    can_open = newest is None or newest.post_count >= rules.posts_before_new_topic
    mine = [c for c in s.communities if c.member(agent.id)]
    ruled = [c for c in mine if c.is_admin(agent.id)]
    speaking = with_voice(mine) if s.competitive else mine
    conditions = {
        Action.REPLY: bool(replyable_topics(agent, s.topics, rules)),
        Action.DISCUSS: can_open,
        Action.STORY: can_open,
        Action.TALK: bool(talkable(agent, speaking)),
        Action.WORK: True,
        Action.COWRITE: bool(writable_together(agent, speaking)),
        # An agent only researches again after using what it found.
        Action.RESEARCH: s.has_tools and agent.act_count != s.acts_at_last_research,
        Action.PASS: bool(s.topics) or s.competitive,
        Action.RETHINK: s.may_rethink,
        Action.FOUND: limits.founding is not Frequency.NEVER
        and len(s.communities) < limits.max_communities
        and len(mine) < limits.communities_per_agent
        and not ruled
        and agent.act_count >= limits.acts_before_founding
        and len(s.agents) > 1,
        Action.INVITE: any(invitable(c, s.agents, s.invited, rules) for c in ruled),
        Action.RULE: any(power_moves(c, agent.id) for c in ruled),
        Action.FUND: s.competitive and bool(fundable(agent, mine)),
        Action.ALLOCATE: s.competitive and bool(with_pot_in_hand(agent, mine)),
        Action.LEAVE: bool(mine),
        Action.CREATE: len(s.agents) < rules.max_agents
        and agent.act_count >= rules.acts_per_child * (agent.child_count + 1),
    }
    possible = frozenset(action for action, allowed in conditions.items() if allowed)
    return affordable(possible, agent.energy) if s.competitive else possible


def draw_action(
    desires: Mapping[Action, float],
    allowed: frozenset[Action],
    rng: random.Random,
    goal: Goal | None = None,
    founding: Frequency = Frequency.SOMETIMES,
    *,
    needs_allies: bool = False,
) -> Action:
    """Draws among the wishes, in proportion to their strength, with a push from goal and need."""
    favored = goal.favors if goal else frozenset()

    def weight(action: Action) -> float:
        desire = desires.get(action, 0) * ACTION_WEIGHT.get(action, 1.0)
        if action in {Action.FOUND, Action.INVITE}:
            desire *= FOUNDING_WEIGHT.get(founding, 1.0)
        if needs_allies and action in SEEKS_ALLIES:
            desire *= NEED
        return max(desire, GOAL_DESIRE) * GOAL_WEIGHT if action in favored else desire

    actions = sorted(allowed)
    weights = [weight(a) for a in actions]
    if any(weights):
        return rng.choices(actions, weights)[0]
    return next(a for a in (Action.REPLY, Action.DISCUSS, *actions) if a in allowed)


def pick_speaker(
    agents: Sequence[Agent],
    rng: random.Random,
    busy: frozenset[int] = frozenset(),
    fits: Callable[[Agent], bool] = lambda _: True,
) -> Agent | None:
    """Draws from the half of the agents that has been waiting the longest.

    So no more than half act at the same time, and there is always somebody to hear them. If the one
    who has been waiting the longest does not fit beside the busy ones, everybody waits for it.
    """
    ready = sorted((a for a in agents if a.active), key=lambda a: a.last_turn_at or 0)
    free = [a for a in ready[: (len(ready) + 1) // 2] if a.id not in busy]
    return rng.choice([a for a in free if fits(a)]) if free and fits(free[0]) else None
