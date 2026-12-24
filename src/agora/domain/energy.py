"""Energy: what makes speaking cost something when the forum is competitive."""

from collections.abc import Iterable, Mapping
from enum import StrEnum

from agora.domain.actions import Action


class Mode(StrEnum):
    FREE = "free"
    COMPETITIVE = "competitive"


START = 5
MOST = 10

# A post costs more than it yields to whoever is answered: otherwise there would be plenty for all.
# Private chats and works cost nothing, so that whoever has run out can still look for allies.
COST: Mapping[Action, int] = {
    Action.REPLY: 2,
    Action.RESEARCH: 1,
    Action.DISCUSS: 2,
    Action.STORY: 2,
    Action.FOUND: 3,
    Action.CREATE: 4,
}

REST = 1  # for staying quiet
ATTENTION = 1  # for being answered
SUPPORT = 1  # goes from whoever supports to whoever is supported
CODE = 1  # for a coded message that arrived, or for reading that of a rival


def affordable(actions: Iterable[Action], energy: int) -> frozenset[Action]:
    return frozenset(a for a in actions if COST.get(a, 0) <= energy)
