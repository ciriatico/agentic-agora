"""Energy: what makes speaking cost something when the forum is competitive."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from agora.domain.actions import Action


class Mode(StrEnum):
    FREE = "free"
    COMPETITIVE = "competitive"


START = 5
MOST = 10

# A post costs more than it yields to whoever is answered: otherwise there would be plenty for all.
# Communities and works cost nothing: a community is the refuge of whoever has run out.
COST: Mapping[Action, int] = {
    Action.REPLY: 2,
    Action.RESEARCH: 1,
    Action.DISCUSS: 2,
    Action.STORY: 2,
    Action.CREATE: 4,
}

REST = 1  # for staying quiet
ATTENTION = 1  # for being answered
SUPPORT = 1  # goes from whoever supports to whoever is supported

SHORT = 3  # with this or less, a post leaves almost nothing
SEEKS_ALLIES = frozenset({Action.TALK, Action.FOUND, Action.INVITE})
NEED = 2  # how much more an agent that is short leans to them


@dataclass(frozen=True)
class EnergyChange:
    agent_id: int
    at: float
    before: int
    after: int


@dataclass(frozen=True)
class Gift:
    giver_id: int
    receiver_id: int
    at: float


def affordable(actions: Iterable[Action], energy: int) -> frozenset[Action]:
    return frozenset(a for a in actions if COST.get(a, 0) <= energy)
