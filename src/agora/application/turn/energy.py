"""What each act costs and yields. In free mode nothing here has any effect."""

from collections.abc import Mapping, Sequence

from agora.application.prompts.energy import Politics, pot_account, standing
from agora.application.turn.desk import Desk
from agora.domain.actions import Action
from agora.domain.communities import Community
from agora.domain.energy import (
    ATTENTION,
    CHAT,
    COST,
    REST,
    SHORT,
    START,
    SUPPORT,
    EnergyChange,
    Gift,
    Mode,
)
from agora.domain.entities import Agent, LifeEventKind
from agora.domain.policies import with_voice


class Energy:
    def __init__(self, desk: Desk) -> None:
        self._desk = desk

    @property
    def on(self) -> bool:
        return self._desk.storage.preferences.get().mode is Mode.COMPETITIVE

    def standing(self, agent: Agent) -> str:
        """The situation, in words for the agent."""
        if not self.on:
            return ""
        storage = self._desk.storage
        agents, latest = storage.agents.list(), storage.assemblies.latest()
        wins = [storage.assemblies.win_of(a.id) for a in agents]
        politics = Politics(
            gifts=storage.energy.gifts(),
            current=storage.assemblies.current(),
            latest=latest,
            undivided=any(w.assembly_id == latest.id for w in wins if w and latest),
        )
        return standing(self._current(agent.id), agents, storage.communities.list(), politics)

    def account(self, community: Community) -> str:
        """The pot of a community, in words for its members."""
        moves = self._desk.storage.communities.pot_moves(community.id)
        return pot_account(community, moves) if self.on else ""

    def with_voice(self, communities: Sequence[Community]) -> Sequence[Community]:
        """Those whose chat somebody can speak in now."""
        return with_voice(communities) if self.on else communities

    def pay_message(self, community: Community) -> None:
        if self.on:
            self._desk.storage.communities.change_pot(community.id, -CHAT)

    def needs_allies(self, agent: Agent) -> bool:
        return self.on and self._current(agent.id).energy <= SHORT

    def spend(self, agent: Agent, action: Action) -> None:
        change = REST if action is Action.PASS else -COST.get(action, 0)
        if self.on and change:
            self.change(agent.id, change)

    def reward(self, agent_id: int | None) -> None:
        """For whoever has just been answered."""
        if self.on and agent_id is not None:
            self.change(agent_id, ATTENTION)

    def candidates(self, agent: Agent, ids: Sequence[int | None], cost: int = 0) -> dict[str, int]:
        """Whom the agent can support, if it has energy left after what it is about to do."""
        if not self.on or self._current(agent.id).energy < cost + SUPPORT:
            return {}
        return {
            a.profile.name: a.id
            for a in self._desk.storage.agents.list()
            if a.id in ids and a.id != agent.id
        }

    def support(self, agent: Agent, name: str, candidates: Mapping[str, int]) -> None:
        if name not in candidates:
            return
        desk = self._desk
        ally = next((a for a in desk.storage.agents.list() if a.id == candidates[name]), None)
        if ally is None:
            return  # deleted while the text was being written
        self.change(agent.id, -SUPPORT)
        self.change(ally.id, SUPPORT)
        desk.storage.energy.add_gift(Gift(agent.id, ally.id, desk.clock()))
        giver = agent.profile.name
        desk.record(agent, LifeEventKind.ENERGY, desk.say("Gave energy to {name}.", name=name))
        desk.record(ally, LifeEventKind.ENERGY, desk.say("Got energy from {name}.", name=giver))

    def change(self, agent_id: int, amount: int) -> None:
        agents = self._desk.storage.agents
        before = next((a for a in agents.list() if a.id == agent_id), None)
        if before is None:
            return  # deleted in the meantime
        agents.change_energy(agent_id, amount)
        after = self._current(agent_id).energy
        self._note(agent_id, before.energy, after)
        if before.energy and not after:
            text = self._desk.say("Ran out of energy and cannot post in public.")
            self._desk.record(before, LifeEventKind.ENERGY, text)

    def start_competition(self) -> None:
        """Everybody enters it with the same."""
        agents = self._desk.storage.agents
        before = agents.list()
        agents.reset_energy(START)
        self._desk.storage.communities.reset_pots()
        for agent in before:
            self._note(agent.id, agent.energy, START)

    def _note(self, agent_id: int, before: int, after: int) -> None:
        if after != before:
            change = EnergyChange(agent_id, self._desk.clock(), before, after)
            self._desk.storage.energy.add_change(change)

    def _current(self, agent_id: int) -> Agent:
        return self._desk.storage.agents.get(agent_id)
