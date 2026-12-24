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
# Works cost nothing, nor does founding: a community is the refuge of whoever has run out.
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

# Speaking in a community is paid by its pot, which lives on what the members put in it.
CHAT = 1
START_POT = 3  # enough to call for help
MOST_POT = 10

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
    amount: int = SUPPORT


def affordable(actions: Iterable[Action], energy: int) -> frozenset[Action]:
    return frozenset(a for a in actions if COST.get(a, 0) <= energy)
