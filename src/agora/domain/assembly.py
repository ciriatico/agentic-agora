"""The assembly: every so often, everybody votes on who gets a lot of energy."""

from collections.abc import Sequence
from dataclasses import dataclass

from agora.domain.entities import Agent

FEWEST = 3  # with two agents, each could only vote for the other
ROUNDS_BETWEEN = 3  # turns per active agent from the end of one assembly to the next


@dataclass(frozen=True)
class Vote:
    voter_id: int
    voter: str
    candidate_id: int
    candidate: str


@dataclass(frozen=True)
class Assembly:
    id: int
    topic_id: int  # where everybody speaks and votes
    prize: int
    opened_at: float
    voting_since: float | None = None  # None: still hearing the speeches
    closed_at: float | None = None
    votes: tuple[Vote, ...] = ()

    @property
    def phase_since(self) -> float:
        return self.opened_at if self.voting_since is None else self.voting_since


@dataclass(frozen=True)
class Win:
    """What a winner got and has not yet divided."""

    assembly_id: int
    topic_id: int
    agent_id: int
    amount: int


@dataclass(frozen=True)
class Tally:
    candidate_id: int
    candidate: str
    voters: tuple[str, ...]


def waited_for(assembly: Assembly, agents: Sequence[Agent]) -> list[Agent]:
    """Active agents that have not had their turn in this phase. One turn each, used or not: an
    agent that cannot write a valid text does not hold up the others."""
    return [
        a
        for a in agents
        if a.active and (a.last_turn_at is None or a.last_turn_at <= assembly.phase_since)
    ]


def tally(votes: Sequence[Vote]) -> list[Tally]:
    """Most voted first."""
    voters: dict[int, list[str]] = {}
    names = {v.candidate_id: v.candidate for v in votes}
    for vote in votes:
        voters.setdefault(vote.candidate_id, []).append(vote.voter)
    counted = [Tally(id, names[id], tuple(who)) for id, who in voters.items()]
    return sorted(counted, key=lambda t: -len(t.voters))


def winners(counted: Sequence[Tally]) -> list[Tally]:
    """Everybody tied at the top."""
    return [t for t in counted if len(t.voters) == len(counted[0].voters)]
