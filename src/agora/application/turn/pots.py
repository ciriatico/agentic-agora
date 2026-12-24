"""The pot of each community: whoever puts energy in it, and whoever hands it out."""

from agora.application.live import Phase
from agora.application.prompts import pots as prompts
from agora.application.prompts.common import NOBODY
from agora.application.turn.desk import Desk
from agora.application.turn.energy import Energy
from agora.domain.communities import Message, PotMove
from agora.domain.energy import MOST, MOST_POT
from agora.domain.entities import Agent, LifeEventKind
from agora.domain.policies import fundable, with_pot_in_hand


class Pots:
    def __init__(self, desk: Desk, energy: Energy) -> None:
        self._desk = desk
        self._energy = energy

    async def fund(self, agent: Agent) -> None:
        desk, storage = self._desk, self._desk.storage
        agent = storage.agents.get(agent.id)
        options = {c.name: c for c in fundable(agent, storage.communities.list())}
        desk.live.enter(Phase.ORGANIZING, desk.say("putting energy in a pot"))
        standing = self._energy.standing(agent)
        prompt = prompts.funding_prompt(agent, list(options.values()), standing)
        name, wanted, words = prompts.parse_funding(await desk.generator.generate(prompt))
        if name not in options:
            return
        community = desk.joined(options[name].id, agent)
        if community is None:
            return
        has = storage.agents.get(agent.id).energy
        amount = min(wanted, has, MOST_POT - community.pot)
        if amount <= 0:
            return
        self._energy.change(agent.id, -amount)
        storage.communities.change_pot(community.id, amount)
        author = agent.profile.name
        storage.communities.add_pot_move(community.id, PotMove(author, amount, desk.clock()))
        desk.record(
            agent,
            LifeEventKind.ENERGY,
            desk.say("Put {amount} in the pot of “{community}”.", amount=amount, community=name),
        )
        self._announce(
            community.id,
            desk.say(
                "{name} put {amount} of energy in the pot.{said}",
                name=author,
                amount=amount,
                said=self._quote(words),
            ),
        )

    async def hand_out(self, agent: Agent) -> None:
        desk, storage = self._desk, self._desk.storage
        community = desk.rng.choice(with_pot_in_hand(agent, storage.communities.list()))
        ids = {m.name: m.agent_id for m in community.members}
        energy = {name: storage.agents.get(id).energy for name, id in ids.items()}
        desk.live.enter(
            Phase.ORGANIZING,
            desk.say("handing out the pot of “{community}”", community=community.name),
        )
        prompt = prompts.handing_prompt(
            agent,
            community,
            storage.communities.messages(community.id),
            energy,
            self._energy.account(community),
            self._energy.standing(agent),
        )
        name, wanted, words = prompts.parse_handing(await desk.generator.generate(prompt))
        now = desk.joined(community.id, agent)
        if name == NOBODY or name not in ids or not now or not now.member(ids[name]):
            return
        if not with_pot_in_hand(agent, [now]):
            return
        receiver = storage.agents.get(ids[name])
        amount = min(wanted, now.pot, MOST - receiver.energy)
        if amount <= 0:
            return
        author = agent.profile.name
        storage.communities.change_pot(community.id, -amount)
        storage.communities.add_pot_move(
            community.id, PotMove(author, amount, desk.clock(), receiver=name)
        )
        self._energy.change(receiver.id, amount)
        values = {"name": name, "amount": amount, "community": community.name, "boss": author}
        if receiver.id == agent.id:
            story = "Took {amount} from the pot of “{community}”."
            notice = desk.say(
                "{boss} took {amount} of energy from the pot.{said}",
                boss=author,
                amount=amount,
                said=self._quote(words),
            )
            desk.record(agent, LifeEventKind.ENERGY, desk.say(story, **values))
        else:
            story = "{boss} gave them {amount} from the pot of “{community}”."
            notice = desk.say(
                "{boss} gave {name} {amount} of energy from the pot.{said}",
                boss=author,
                name=name,
                amount=amount,
                said=self._quote(words),
            )
            desk.record(receiver, LifeEventKind.ENERGY, desk.say(story, **values))
        self._announce(community.id, notice)

    def _quote(self, words: str) -> str:
        return self._desk.say(" Said: “{speech}”", speech=words) if words else ""

    def _announce(self, community_id: int, text: str) -> None:
        desk = self._desk
        desk.storage.communities.add_message(
            community_id, Message(desk.say("Notice"), text, desk.clock())
        )
        desk.live.saved()
