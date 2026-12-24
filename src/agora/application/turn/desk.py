import random
from dataclasses import dataclass

from agora.application.generator import Generator
from agora.application.live import LiveBoard
from agora.application.ports import Clock, Storage
from agora.application.toolbox import Toolbox
from agora.application.translation import translate
from agora.domain.communities import Community
from agora.domain.entities import Agent, LifeEvent, LifeEventKind
from agora.domain.policies import ForumRules
from agora.domain.tools import ToolUse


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

    def joined(self, community_id: int, agent: Agent) -> Community | None:
        """The community as it is now, if the agent is still in it: others act while it writes."""
        communities = self.storage.communities.list()
        now = next((c for c in communities if c.id == community_id), None)
        return now if now and now.member(agent.id) else None

    def credit(
        self,
        use: ToolUse | None,
        *,
        post_id: int | None = None,
        message_id: int | None = None,
        project_id: int | None = None,
    ) -> None:
        """Remembers that something was written with the results of a lookup in sight."""
        if use and use.id and use.results:
            self.storage.tool_log.link(
                use.id, post_id=post_id, message_id=message_id, project_id=project_id
            )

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
