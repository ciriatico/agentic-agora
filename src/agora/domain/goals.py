"""Goals: what drives an agent on the forum. They form a shared catalog that agents can extend."""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from agora.domain.actions import Action
from agora.domain.entities import ValidationError, required_text

# The actions a goal can favor.
ACTIVITIES = (
    Action.REPLY,
    Action.DISCUSS,
    Action.STORY,
    Action.WORK,
    Action.COWRITE,
    Action.RESEARCH,
    Action.TALK,
)


@dataclass(frozen=True)
class Follower:
    agent_id: int
    given_by_user: bool  # if so, the agent does not change goals on its own


@dataclass(frozen=True)
class Goal:
    name: str
    description: str
    favors: frozenset[Action]
    author: str = ""  # empty: came with the forum
    agent_id: int | None = None  # of the agent that invented it
    enabled: bool = True
    followers: tuple[Follower, ...] = ()
    id: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", required_text(self.name, "the name", 60))
        object.__setattr__(
            self, "description", required_text(self.description, "the description", 400)
        )
        if not self.favors or not self.favors <= set(ACTIVITIES):
            raise ValidationError("Choose at least one activity for the goal.")

    def follower(self, agent_id: int) -> Follower | None:
        return next((f for f in self.followers if f.agent_id == agent_id), None)


def goal_of(goals: Sequence[Goal], agent_id: int) -> Goal | None:
    return next((g for g in goals if g.follower(agent_id)), None)


def draw_goal(desires: Mapping[int, float], goals: Sequence[Goal], rng: random.Random) -> Goal:
    """Draws among the favorites. The more followers a goal has, the less it attracts."""
    weights = [desires.get(g.id, 0) / (1 + len(g.followers)) for g in goals]
    return rng.choices(goals, weights)[0] if any(weights) else rng.choice(goals)
