"""One round of the game: a coded message is sent, read by a member and intercepted by a rival."""

from collections.abc import Sequence
from dataclasses import dataclass

from agora.application.live import Phase
from agora.application.ports import ModelError
from agora.application.prompts import languages as prompts
from agora.application.turn.desk import Desk
from agora.application.turn.energy import Energy
from agora.domain.communities import Community
from agora.domain.energy import CODE
from agora.domain.entities import Agent, LifeEventKind
from agora.domain.languages import (
    DOES,
    MAX_WORDS,
    SCENES,
    WHERE,
    WHO,
    Round,
    Scene,
    exposed_words,
    options_for,
    unused_words,
)
from agora.domain.safety import BlockedContentError

INTERCEPTED = 8  # earlier messages a rival remembers


@dataclass(frozen=True)
class Side:
    community: Community
    players: Sequence[Agent]


def teams(communities: Sequence[Community], agents: Sequence[Agent]) -> list[Side]:
    """Whoever belongs to both does not play: it would know both languages."""
    sides = []
    for community in communities:
        others = [c for c in communities if c != community]
        players = [
            a
            for a in agents
            if a.active and community.member(a.id) and not any(c.member(a.id) for c in others)
        ]
        sides.append(Side(community, players))
    return sides


def can_play(sides: Sequence[Side]) -> bool:
    return len(sides) == 2 and all(len(side.players) >= 2 for side in sides)


class CodeGame:
    def __init__(self, desk: Desk, energy: Energy) -> None:
        self._desk = desk
        self._energy = energy

    def sides(self) -> list[Side]:
        storage = self._desk.storage
        chosen = storage.languages.rivals()
        communities = [c for c in storage.communities.list() if c.id in chosen]
        return teams(communities, storage.agents.list())

    async def play(self) -> None:
        """The community that has sent fewer messages goes first."""
        desk = self._desk
        counts = desk.storage.languages.counts()
        own, other = sorted(self.sides(), key=lambda side: counts.get(side.community.id, 0))
        sender, receiver = desk.rng.sample(own.players, 2)
        rival = desk.rng.choice(other.players)
        try:
            await self._round(own.community, other.community, sender, receiver, rival)
        except BlockedContentError:
            text = desk.say("Generated a text that mentioned minors.")
            desk.record(sender, LifeEventKind.BLOCKED, text)

    async def _round(
        self, own: Community, other: Community, sender: Agent, receiver: Agent, rival: Agent
    ) -> None:
        desk, languages = self._desk, self._desk.storage.languages
        scene = desk.rng.choice(SCENES)
        options = options_for(scene, desk.rng)
        texts = [self.describe(option) for option in options]
        rounds = languages.rounds(own.id)
        words = [w for w in languages.words(own.id) if w.forgotten_at is None]

        self._show(sender, desk.say("sending a coded message in “{community}”", community=own.name))
        prompt = prompts.sending_prompt(
            sender,
            own.name,
            other.name,
            receiver.profile.name,
            self.describe(scene),
            texts,
            words,
            exposed_words(rounds),
        )
        coded = prompts.parse_sending(await desk.generator.generate(prompt))
        if not coded.message:
            raise ModelError("The model did not write a coded message.")

        self._show(receiver, desk.say("reading “{message}”", message=coded.message))
        prompt = prompts.reading_prompt(
            receiver, own.name, sender.profile.name, coded.message, texts, words
        )
        guess = self._pick(options, await desk.generator.generate(prompt))

        self._show(rival, desk.say("trying to decipher “{message}”", message=coded.message))
        past = [
            (r.message, self.describe(r.stolen_guess), r.cracked)
            for r in rounds[-INTERCEPTED:]
            if r.stolen_guess
        ]
        prompt = prompts.intercepting_prompt(
            rival, other.name, own.name, coded.message, texts, past
        )
        stolen = self._pick(options, await desk.generator.generate(prompt))

        if own.id not in languages.rivals():
            return  # the game was called off, or the community is gone
        now = desk.clock()
        played = Round(
            own.id,
            sender.id,
            sender.profile.name,
            receiver.profile.name,
            rival.profile.name,
            coded.message,
            scene,
            guess,
            stolen,
            coded.thought,
            now,
        )
        languages.add_round(played)
        self._teach(own.id, coded.words, sender, now)
        if self._energy.on:
            if played.cracked:
                self._energy.change(rival.id, CODE)
            elif played.understood:
                self._energy.change(sender.id, CODE)
                self._energy.change(receiver.id, CODE)
        desk.live.saved()

    def describe(self, scene: Scene) -> str:
        say = self._desk.say
        return f"{say(WHO[scene.who])} {say(DOES[scene.does])} {say(WHERE[scene.where])}"

    def _show(self, agent: Agent, doing: str) -> None:
        self._desk.live.start_turn(agent.id)
        self._desk.live.enter(Phase.ORGANIZING, doing)

    def _pick(self, options: Sequence[Scene], raw: str) -> Scene | None:
        position = prompts.parse_guess(raw)
        return options[position] if position is not None and position < len(options) else None

    def _teach(
        self, community_id: int, words: Sequence[tuple[str, str]], sender: Agent, now: float
    ) -> None:
        """New words enter the dictionary and, at the end of a generation, unused ones leave it."""
        languages = self._desk.storage.languages
        for word, meaning in words:
            languages.learn(community_id, word, meaning, sender.profile.name, now)
        rounds = languages.rounds(community_id)
        known = [w for w in languages.words(community_id) if w.forgotten_at is None]
        unused = unused_words(known, rounds)
        languages.forget(community_id, unused, now)
        excess = len(known) - len(unused) - MAX_WORDS
        if excess > 0:
            kept = [w.word for w in known if w.word not in unused]
            languages.forget(community_id, kept[:excess], now)
