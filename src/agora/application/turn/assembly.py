"""The assembly, step by step: speeches, votes and, by whoever wins, the division.

It lives in a public topic and moves on with the turns of the agents, between their other acts.
Speaking and voting are free and yield nothing: only the prize does."""

from agora.application.live import Place
from agora.application.prompts import assembly as prompts
from agora.application.prompts.common import Writing
from agora.application.turn.desk import Desk
from agora.application.turn.energy import Energy
from agora.domain.assembly import (
    FEWEST,
    ROUNDS_BETWEEN,
    Assembly,
    Vote,
    Win,
    tally,
    waited_for,
    winners,
)
from agora.domain.communities import PotMove
from agora.domain.energy import MOST, MOST_POT, Gift
from agora.domain.entities import Agent, LifeEventKind, Post, TopicKind


class Assemblies:
    def __init__(self, desk: Desk, energy: Energy) -> None:
        self._desk = desk
        self._energy = energy

    def calls(self, agent: Agent) -> bool:
        """Whether the assembly takes this turn of the agent."""
        if not self._energy.on:
            return False
        self._advance()
        storage = self._desk.storage
        current = storage.assemblies.current()
        return storage.assemblies.win_of(agent.id) is not None or (
            current is not None
            and agent.id in {a.id for a in waited_for(current, storage.agents.list())}
        )

    async def attend(self, agent: Agent) -> None:
        assemblies = self._desk.storage.assemblies
        win, current = assemblies.win_of(agent.id), assemblies.current()
        if win:
            await self._divide(agent, win)
        elif current and current.voting_since is None:
            await self._speak(agent, current)
        elif current:
            await self._vote(agent, current)
        self._desk.live.saved()

    def after_turn(self) -> None:
        if not self._energy.on:
            return
        storage = self._desk.storage
        self._advance()
        active = sum(a.active for a in storage.agents.list())
        waiting = storage.assemblies.current() is None and active >= FEWEST
        if waiting and storage.assemblies.count_turn() >= ROUNDS_BETWEEN * active:
            self._open(prize=active)

    def dissolve(self) -> None:
        """The mode changed: nothing under way survives it."""
        topic_id = self._desk.storage.assemblies.dissolve()
        if topic_id is not None:
            self._announce(topic_id, self._desk.say("The assembly ended without a decision."))

    def _open(self, prize: int) -> None:
        """One of energy for each agent, all for the most voted."""
        desk, storage = self._desk, self._desk.storage
        title = desk.say(
            "Assembly {number}: who gets {prize} of energy?",
            number=storage.assemblies.count() + 1,
            prize=prize,
        )
        text = desk.say(
            "There are {prize} of energy for whoever gets the most votes. First everybody speaks, "
            "then everybody votes, in the open and never for themselves. The winner divides the "
            "energy at will.",
            prize=prize,
        )
        topic_id = storage.topics.add(title, self._notice(text), TopicKind.ASSEMBLY)
        storage.assemblies.open(topic_id, prize, desk.clock())
        desk.live.saved()

    def _advance(self) -> None:
        """Goes on to the voting, or to the result, once nobody else is waited for."""
        storage, now = self._desk.storage, self._desk.clock()
        current = storage.assemblies.current()
        if current is None or waited_for(current, storage.agents.list()):
            return
        if current.voting_since is None:
            storage.assemblies.start_voting(current.id, now)
            self._announce(
                current.topic_id, self._desk.say("Everybody has spoken. The voting starts now.")
            )
        else:
            self._close(current)

    def _close(self, assembly: Assembly) -> None:
        desk, storage = self._desk, self._desk.storage
        here = {a.id: a for a in storage.agents.list()}
        counted = tally([v for v in assembly.votes if v.candidate_id in here])
        won = winners(counted) if counted else []
        # Whoever ties gets an equal part, and what does not divide is lost.
        each = assembly.prize // len(won) if won else 0
        storage.assemblies.close(
            assembly.id, desk.clock(), {t.candidate_id: each for t in won} if each else {}
        )
        if not each:
            self._announce(
                assembly.topic_id, desk.say("Nobody won, and the energy of the assembly is lost.")
            )
            return
        lines = [f"{t.candidate}: {len(t.voters)} ({', '.join(t.voters)})" for t in counted]
        for winner in won:
            values = {"name": winner.candidate, "amount": each, "voters": ", ".join(winner.voters)}
            lines.append(
                desk.say("{name} gets {amount} of energy and decides how to divide it.", **values)
            )
            story = "Won {amount} of energy in the assembly, with the votes of {voters}."
            desk.record(here[winner.candidate_id], LifeEventKind.ENERGY, desk.say(story, **values))
        self._announce(assembly.topic_id, "\n".join(lines))

    async def _speak(self, agent: Agent, assembly: Assembly) -> None:
        title, posts = self._open_topic(assembly.topic_id)
        standing = self._energy.standing(agent)
        prompt = prompts.speech_prompt(agent, assembly, title, posts, standing)
        writing = await self._desk.generator.write(prompt, agent.profile.name)
        self._post(agent, assembly.topic_id, writing, writing.text)

    async def _vote(self, agent: Agent, assembly: Assembly) -> None:
        desk, storage = self._desk, self._desk.storage
        title, posts = self._open_topic(assembly.topic_id)
        candidates = {
            a.profile.name: a.id for a in storage.agents.list() if a.active and a.id != agent.id
        }
        prompt = prompts.vote_prompt(
            agent, assembly, title, posts, self._energy.standing(agent), list(candidates)
        )
        raw = await desk.generator.generate(prompt, show_field="text")
        name, writing = prompts.parse_vote(raw, agent.profile.name)
        if name not in candidates:
            return
        vote = Vote(agent.id, agent.profile.name, candidates[name], name)
        storage.assemblies.add_vote(assembly.id, vote)
        said = desk.say("Votes for {name}.", name=name)
        self._post(agent, assembly.topic_id, writing, f"{said}\n\n{writing.text}")

    async def _divide(self, agent: Agent, win: Win) -> None:
        desk, storage = self._desk, self._desk.storage
        title, posts = self._open_topic(win.topic_id)
        latest = storage.assemblies.latest()
        counted = tally(latest.votes) if latest and latest.id == win.assembly_id else []
        receivers = [a.profile.name for a in storage.agents.list() if a.active and a.id != agent.id]
        receivers += [self._pot_name(c.name) for c in storage.communities.list()]
        prompt = prompts.division_prompt(
            agent,
            win,
            title,
            posts,
            self._energy.standing(agent),
            next((t for t in counted if t.candidate_id == agent.id), None),
            receivers,
        )
        raw = await desk.generator.generate(prompt, show_field="text")
        shares, writing = prompts.parse_division(raw, agent.profile.name, win, receivers)
        storage.assemblies.settle(win)
        given = {name: self._give(agent, name, amount) for name, amount in shares.items()}
        kept = win.amount - sum(shares.values())
        self._energy.change(agent.id, kept)
        said = desk.say("Keeps {amount}.", amount=kept)
        if given:
            listed = ", ".join(f"{name} {amount}" for name, amount in given.items())
            said += " " + desk.say("Gives: {list}.", list=listed)
        self._post(agent, win.topic_id, writing, f"{said}\n\n{writing.text}")

    def _give(self, agent: Agent, name: str, amount: int) -> int:
        """To an agent or to a pot. What does not fit is lost, and so not counted."""
        desk, storage = self._desk, self._desk.storage
        giver = agent.profile.name
        ally = next((a for a in storage.agents.list() if a.profile.name == name), None)
        community = next(
            (c for c in storage.communities.list() if self._pot_name(c.name) == name), None
        )
        if ally:
            amount = min(amount, MOST - ally.energy)
            self._energy.change(ally.id, amount)
            if amount:
                storage.energy.add_gift(Gift(agent.id, ally.id, desk.clock(), amount))
                story = desk.say(
                    "Got {amount} of energy from {name}, who won the assembly.",
                    amount=amount,
                    name=giver,
                )
                desk.record(ally, LifeEventKind.ENERGY, story)
            return amount
        if community:
            amount = min(amount, MOST_POT - community.pot)
            if amount:
                storage.communities.change_pot(community.id, amount)
                move = PotMove(giver, amount, desk.clock())
                storage.communities.add_pot_move(community.id, move)
            return amount
        return 0  # gone while the text was being written

    def _open_topic(self, topic_id: int) -> tuple[str, list[Post]]:
        topics = self._desk.storage.topics
        title = topics.get(topic_id).title
        self._desk.live.start_writing(Place.TOPIC, title, topic_id)
        return title, list(topics.posts(topic_id))

    def _post(self, agent: Agent, topic_id: int, writing: Writing, text: str) -> None:
        desk = self._desk
        post = Post(agent.profile.name, text, desk.clock(), agent.id, writing.thought)
        desk.storage.topics.add_post(topic_id, post)

    def _notice(self, text: str) -> Post:
        return Post(self._desk.say("Assembly"), text, self._desk.clock())

    def _announce(self, topic_id: int, text: str) -> None:
        self._desk.storage.topics.add_post(topic_id, self._notice(text))
        self._desk.live.saved()

    def _pot_name(self, community: str) -> str:
        return self._desk.say("the pot of “{community}”", community=community)
