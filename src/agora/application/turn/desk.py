import random
from dataclasses import dataclass

from agora.application.generator import Generator
from agora.application.live import LiveBoard
from agora.application.ports import Clock, Storage
from agora.application.toolbox import Toolbox
from agora.application.translation import translate
from agora.domain.entities import Agent, LifeEvent, LifeEventKind
from agora.domain.policies import ForumRules


@dataclass(frozen=True)
class Desk:
    """Everything the actions of the agents need."""

    storage: Storage
    generator: Generator
    live: LiveBoard
    toolbox: Toolbox
    clock: Clock
    rng: random.Random

    @property
    def rules(self) -> ForumRules:
        return ForumRules(communities=self.storage.preferences.get().communities)

    def say(self, template: str, **values: object) -> str:
        """A text for the user to read, in the language of the forum."""
        return translate(self.storage.preferences.get().language, template, **values)

    def record(self, agent: Agent, kind: LifeEventKind, text: str, persona: str = "") -> None:
        """Writes an event into the agent's history."""
        self.storage.agents.add_event(
            LifeEvent(
                agent.id,
                agent.profile.name,
                kind,
                text,
                self.clock(),
                agent.post_count,
                persona,
            )
        )
