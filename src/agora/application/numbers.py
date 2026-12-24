"""Gathers what the Numbers screen shows, for the whole life of the forum or its latest hours."""

from collections.abc import Sequence
from dataclasses import dataclass

from agora.application.ports import Storage
from agora.domain.numbers import (
    Act,
    Movement,
    Voices,
    answers_to_invitations,
    compare_voices,
    movement,
)


@dataclass(frozen=True)
class Speaker:
    agent_id: int
    name: str
    posts: int
    messages: int


@dataclass(frozen=True)
class EnergyLine:
    agent_id: int
    name: str
    start: int
    changes: Sequence[tuple[float, int]]  # when, and how much it had from then on
    now: int


@dataclass(frozen=True)
class Alliance:
    """Energy given between two agents. The first is whoever gave the most."""

    one: str
    other: str
    given: int
    returned: int


@dataclass(frozen=True)
class CommunityActivity:
    id: int
    name: str
    members: int
    messages: int
    last_message_at: float | None
    pot: int


@dataclass(frozen=True)
class Numbers:
    start: float
    end: float
    movement: Movement
    speakers: Sequence[Speaker]
    energy_since: float | None  # the first change on record
    energy: Sequence[EnergyLine]
    alliances: Sequence[Alliance]
    communities: Sequence[CommunityActivity]
    without_community: Sequence[str]
    accepted: int
    declined: int
    pending: int
    voices: Voices


def measure(storage: Storage, now: float, hours: int | None = None, offset: int = 0) -> Numbers:
    """The latest hours count back from the latest event, so that a paused forum still has them."""
    agents = {a.id: a for a in storage.agents.list()}
    communities = storage.communities.list()
    chats = {
        c.id: [m for m in storage.communities.messages(c.id) if m.agent_id] for c in communities
    }
    acts = [
        Act(p.created_at, p.agent_id, p.author, p.text, private=False)
        for p in (item.post for item in storage.topics.posts_everywhere())
        if p.agent_id
    ] + [
        Act(m.created_at, m.agent_id, m.author, m.text, private=True)
        for chat in chats.values()
        for m in chat
        if m.agent_id
    ]
    acts.sort(key=lambda a: a.at)
    changes, gifts = storage.energy.changes(), storage.energy.gifts()

    times = [a.at for a in acts] + [c.at for c in changes]
    end = max(times, default=now)
    start = end - hours * 3600 if hours else min(times, default=now)
    acts = [a for a in acts if a.at >= start]
    answers = [accepted for at, accepted in _answers(storage) if at >= start]

    lines = []
    for agent in agents.values():
        own = [c for c in changes if c.agent_id == agent.id]
        seen = [c for c in own if c.at >= start]
        earlier = own[len(own) - len(seen) - 1].after if len(own) > len(seen) else agent.energy
        first = seen[0].before if seen else earlier
        lines.append(
            EnergyLine(
                agent.id, agent.profile.name, first, [(c.at, c.after) for c in seen], agent.energy
            )
        )

    spoke = {a.agent_id: a.author for a in acts}
    speakers = [
        Speaker(
            id,
            name,
            sum(a.agent_id == id and not a.private for a in acts),
            sum(a.agent_id == id and a.private for a in acts),
        )
        for id, name in ({id: a.profile.name for id, a in agents.items()} | spoke).items()
    ]
    given: dict[tuple[int, int], int] = {}
    for gift in gifts:
        if gift.at >= start and gift.giver_id in agents and gift.receiver_id in agents:
            pair = (gift.giver_id, gift.receiver_id)
            given[pair] = given.get(pair, 0) + gift.amount
    alliances = [
        Alliance(agents[a].profile.name, agents[b].profile.name, n, given.get((b, a), 0))
        for (a, b), n in given.items()
        # Each pair once, from the side that gave more.
        if (n, -a) > (given.get((b, a), 0), -b)
    ]
    activity = []
    for community in communities:
        chat = chats[community.id]
        activity.append(
            CommunityActivity(
                community.id,
                community.name,
                len(community.members),
                sum(m.created_at >= start for m in chat),
                chat[-1].created_at if chat else None,
                community.pot,
            )
        )
    return Numbers(
        start=start,
        end=end,
        movement=movement(acts, start, end, offset),
        speakers=sorted(speakers, key=lambda s: s.posts + s.messages, reverse=True),
        energy_since=changes[0].at if changes else None,
        energy=lines,
        alliances=sorted(
            alliances, key=lambda a: (min(a.given, a.returned), a.given), reverse=True
        ),
        communities=activity,
        without_community=[
            a.profile.name for a in agents.values() if not any(c.member(a.id) for c in communities)
        ],
        accepted=sum(answers),
        declined=len(answers) - sum(answers),
        pending=len(storage.communities.invites()),
        voices=compare_voices(acts, {id: a.profile.name for id, a in agents.items()}),
    )


def _answers(storage: Storage) -> list[tuple[float, bool]]:
    return answers_to_invitations(storage.agents.events())
