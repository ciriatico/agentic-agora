"""Languages: what the communities invent so that a rival does not understand them.

It is a signaling game. A member must tell another which of several scenes is the right one, in a
very short message that a rival also reads. Scenes combine three parts, so that it pays off to
invent words that can be combined. What nobody uses is forgotten, so only the useful is passed on.
"""

import random
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations, product

MESSAGE_LENGTH = 24  # characters
OPTIONS = 8  # scenes to choose from: guessing blindly gets one in eight right
GENERATION = 10  # rounds; whatever goes unused for a whole one is forgotten
MAX_WORDS = 40  # in the dictionary of a community

WHO = ("the poet", "the judge", "the widow", "the stranger")
DOES = ("waits", "hides", "sings", "steals")
WHERE = ("at the bridge", "in the cellar", "in the garden", "at the market")


class Pace(StrEnum):
    OFF = "off"
    ALONGSIDE = "alongside"  # one round every few turns of the forum
    ONLY = "only"


@dataclass(frozen=True)
class Scene:
    """What a message has to say: who does what where, each one by its position in the lists."""

    who: int
    does: int
    where: int

    @property
    def parts(self) -> tuple[int, int, int]:
        return self.who, self.does, self.where

    def __str__(self) -> str:
        return ",".join(map(str, self.parts))

    @classmethod
    def parse(cls, text: str) -> "Scene | None":
        return cls(*map(int, text.split(","))) if text else None


SCENES = tuple(
    Scene(*parts) for parts in product(range(len(WHO)), range(len(DOES)), range(len(WHERE)))
)


@dataclass(frozen=True)
class Round:
    community_id: int
    sender_id: int
    sender: str
    receiver: str
    rival: str  # who intercepted it
    message: str
    scene: Scene
    guess: Scene | None  # of the receiver; None: did not answer
    stolen_guess: Scene | None  # of the rival
    thought: str
    created_at: float
    id: int | None = None

    @property
    def understood(self) -> bool:
        return self.guess == self.scene

    @property
    def cracked(self) -> bool:
        return self.stolen_guess == self.scene


@dataclass(frozen=True)
class Word:
    word: str
    meaning: str
    author: str
    created_at: float
    forgotten_at: float | None = None


@dataclass(frozen=True)
class WordLife:
    word: Word
    uses: int  # in messages of the game
    users: int  # how many members have sent it
    outside: int  # posts and private messages of the forum that use it
    invented: bool  # nobody on the forum had written it before


@dataclass(frozen=True)
class Generation:
    number: int
    rounds: int
    understood: float  # from 0 to 1
    cracked: float
    born: int  # words
    regularity: float | None


def options_for(scene: Scene, rng: random.Random) -> list[Scene]:
    """Every combination of the scene with one alternative for each of its parts.

    No option stands out, as one would if the others were variations of it, and a message only
    settles the matter if it conveys the three parts.
    """
    pairs = [
        (part, rng.choice([other for other in range(len(names)) if other != part]))
        for part, names in zip(scene.parts, (WHO, DOES, WHERE), strict=True)
    ]
    options = [Scene(*parts) for parts in product(*pairs)]
    rng.shuffle(options)
    return options


def tokens(text: str) -> list[str]:
    return re.findall(r"\w[\w'’-]*", text.casefold())


def clean_message(text: str) -> str:
    """One line within the limit, cut between words if possible."""
    text = " ".join(text.split()).strip("\"'“”* ")
    if len(text) <= MESSAGE_LENGTH:
        return text
    cut = text[: MESSAGE_LENGTH + 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut[:MESSAGE_LENGTH]).strip()


def exposed_words(rounds: Sequence[Round]) -> frozenset[str]:
    """Words of the messages that a rival understood."""
    return frozenset(word for r in rounds if r.cracked for word in tokens(r.message))


def unused_words(words: Sequence[Word], rounds: Sequence[Round]) -> list[str]:
    """What the generation that has just ended did not use. Empty while one is under way."""
    if not rounds or len(rounds) % GENERATION:
        return []
    used = {word for r in rounds[-GENERATION:] for word in tokens(r.message)}
    return [w.word for w in words if w.word not in used]


def generations(rounds: Sequence[Round], words: Sequence[Word]) -> list[Generation]:
    result = []
    for start in range(0, len(rounds), GENERATION):
        part = rounds[start : start + GENERATION]
        since = part[0].created_at if start else float("-inf")
        following = rounds[start + GENERATION :]
        until = following[0].created_at if following else float("inf")
        result.append(
            Generation(
                number=start // GENERATION + 1,
                rounds=len(part),
                understood=sum(r.understood for r in part) / len(part),
                cracked=sum(r.cracked for r in part) / len(part),
                born=sum(since <= w.created_at < until for w in words),
                regularity=regularity(part),
            )
        )
    return result


def regularity(rounds: Sequence[Round]) -> float | None:
    """From -1 to 1: whether similar scenes get similar messages, as in a language with a grammar.

    Known as topographic similarity. Around 0, each message is a code of its own. It needs scenes
    and messages that vary; without them there is nothing to compare.
    """
    latest = {r.scene: r.message.casefold() for r in rounds}
    pairs = list(combinations(latest.items(), 2))
    if len(latest) < 4:
        return None
    scenes = [float(_differences(a, b)) for (a, _), (b, _) in pairs]
    messages = [_edits(a, b) / max(len(a), len(b), 1) for (_, a), (_, b) in pairs]
    return _correlation(scenes, messages)


def _differences(a: Scene, b: Scene) -> int:
    return sum(x != y for x, y in zip(a.parts, b.parts, strict=True))


def _edits(a: str, b: str) -> int:
    """Levenshtein distance."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        diagonal, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            diagonal, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, diagonal + (x != y))
    return row[-1]


def _correlation(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    spread_x = sum((x - mean_x) ** 2 for x in xs)
    spread_y = sum((y - mean_y) ** 2 for y in ys)
    if not spread_x or not spread_y:
        return None
    shared = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    return float(shared / (spread_x * spread_y) ** 0.5)
