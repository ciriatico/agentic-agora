"""What can be counted about the forum. Nothing here asks a model, and agents never see it."""

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from math import sqrt
from statistics import mean

from agora.domain.entities import LifeEvent, LifeEventKind

MINUTE = 60
BAR_SECONDS = [m * MINUTE for m in (1, 2, 5, 10, 15, 30, 60, 120, 180, 360, 720, 1440)]
MOST_BARS = 30

SAMPLE = 120  # words of each agent in a comparison: longer texts would always look more alike
MOST_PERIODS = 8
COMMON_WORDS = 12

ANSWERS = {LifeEventKind.JOINED, LifeEventKind.DECLINED}

# They say how a sentence is built, not what somebody talks about. Both languages at all times,
# since agents can mix them.
_STOPWORDS = """
    the and that this these those with from into onto upon about above below between through during
    before after again then than there here where when while what which who whom whose why how all
    any both each few more most other others some such only own same too very can could will would
    shall should may might must have has had having does did doing done are was were been being not
    nor but for you your yours yourself him his himself her hers herself its itself our ours they
    them their theirs she just also because until unless though although even ever never always
    still yet one ones out off over under once like get got make makes made much many without
    within rather every nothing something anything someone anyone let isn aren wasn don doesn didn
    won wouldn couldn shouldn say says said

    que não nao uma umas uns com por para pra pro pelo pela pelos pelas dos das nos nas num numa
    aos mas mais menos muito muita muitos muitas como quando onde quem qual quais quanto porque
    pois porém embora ainda também já nem sem sob sobre entre até após ante desde durante contra
    ele ela eles elas você vocês nós meu minha meus minhas teu tua seu sua seus suas nosso nossa
    nossos nossas dele dela deles delas lhe lhes este esta estes estas esse essa esses essas isso
    isto aquilo aquele aquela aqueles aquelas nesse nessa neste nesta desse dessa deste desta
    disso disto nisso nisto naquele naquela daquele daquela ser são era eram foi foram fosse seja
    sejam sendo sido está estão estava estar estou tem têm tinha ter tendo temos tenho havia haver
    vai vão vou indo faz fazem fazer pode podem poder deve devem dever quer querem apenas algo
    alguém algum alguma alguns algumas nada ninguém nenhum nenhuma tudo todo toda todos todas cada
    outro outra outros outras mesmo mesma mesmos mesmas próprio própria próprios próprias tão
    tanto tanta aqui ali agora então assim sempre nunca vez vezes enquanto através diante
"""
STOPWORDS = frozenset(_STOPWORDS.split())


@dataclass(frozen=True)
class Act:
    """Something an agent wrote, in public or in the chat of a community."""

    at: float
    agent_id: int
    author: str
    text: str
    private: bool


@dataclass(frozen=True)
class Bar:
    at: float
    posts: int
    messages: int


@dataclass(frozen=True)
class Movement:
    bar_seconds: int
    bars: Sequence[Bar]


@dataclass(frozen=True)
class Voice:
    agent_id: int
    likeness: float  # to the others, on average
    closest_id: int
    closest: float


@dataclass(frozen=True)
class CommonWord:
    word: str
    agents: int
    uses: int


@dataclass(frozen=True)
class Voices:
    """How alike the agents write, from 0 to 1. None when there is too little text to tell."""

    between: float | None
    within: (
        float | None
    )  # an agent compared with itself: what two different voices should not reach
    voices: Sequence[Voice]
    periods: Sequence[tuple[float, float]]  # when each one starts, and the likeness in it
    words: Sequence[CommonWord]


def movement(acts: Sequence[Act], start: float, end: float, offset: int = 0) -> Movement:
    """`offset` is what to add to UTC, in seconds, so that days start at the user's midnight."""
    size = next(
        (s for s in BAR_SECONDS if (end - start) / s < MOST_BARS),
        BAR_SECONDS[-1] * (int((end - start) / BAR_SECONDS[-1] / MOST_BARS) + 1),
    )

    def place(at: float) -> int:
        return int((at + offset) // size)

    posts = Counter(place(a.at) for a in acts if not a.private)
    messages = Counter(place(a.at) for a in acts if a.private)
    places = range(place(start), place(end) + 1) if acts else ()
    return Movement(size, [Bar(p * size - offset, posts[p], messages[p]) for p in places])


def answers_to_invitations(events: Iterable[LifeEvent]) -> list[tuple[float, bool]]:
    """When each invitation was answered and whether it was accepted.

    Whoever the user places in a community also joins it, but without an invitation."""
    waiting: Counter[int] = Counter()
    answers = []
    for event in events:
        if event.kind is LifeEventKind.INVITED:
            waiting[event.agent_id] += 1
        elif event.kind in ANSWERS and waiting[event.agent_id]:
            waiting[event.agent_id] -= 1
            answers.append((event.created_at, event.kind is LifeEventKind.JOINED))
    return answers


def meaningful_words(text: str, names: frozenset[str]) -> list[str]:
    """Names are left out: agents call one another by them, and that is not a way of writing."""
    words = re.findall(r"[^\W\d_]{3,}", text.casefold())
    return [w for w in words if w not in STOPWORDS and w not in names]


def likeness(one: Sequence[str], other: Sequence[str]) -> float:
    """The cosine between how often each word appears: 0 with none in common, 1 with the same."""
    a, b = Counter(one), Counter(other)
    shared = sum(a[w] * b[w] for w in a)
    size = sqrt(sum(n * n for n in a.values()) * sum(n * n for n in b.values()))
    return shared / size if size else 0.0


def compare_voices(acts: Sequence[Act], agents: Mapping[int, str]) -> Voices:
    """Only of the given agents. `acts` are in chronological order."""
    names = frozenset(w for name in agents.values() for w in re.findall(r"\w+", name.casefold()))
    spoken = [(a, meaningful_words(a.text, names)) for a in acts if a.agent_id in agents]
    texts: dict[int, list[list[str]]] = {}
    for act, words in spoken:
        texts.setdefault(act.agent_id, []).append(words)

    samples = _samples(spoken)
    pairs = _pairs(samples)
    voices = []
    for id in samples:
        others = {next(iter(pair - {id})): value for pair, value in pairs.items() if id in pair}
        if others:
            closest = max(others, key=lambda other: others[other])
            voices.append(Voice(id, mean(others.values()), closest, others[closest]))

    halves = [(_join(t[::2]), _join(t[1::2])) for t in texts.values()]
    own = [
        likeness(_sample(one), _sample(other))
        for one, other in halves
        if min(len(one), len(other)) >= SAMPLE
    ]
    return Voices(
        between=mean(pairs.values()) if pairs else None,
        within=mean(own) if own else None,
        voices=sorted(voices, key=lambda v: v.likeness, reverse=True),
        periods=_periods(spoken, len(samples)),
        words=_common_words(texts),
    )


Spoken = Sequence[tuple[Act, list[str]]]


def _join(texts: Iterable[list[str]]) -> list[str]:
    return [word for words in texts for word in words]


def _sample(words: Sequence[str]) -> list[str]:
    """Spread along everything that was said."""
    return [words[i * len(words) // SAMPLE] for i in range(SAMPLE)]


def _samples(spoken: Spoken) -> dict[int, list[str]]:
    said: dict[int, list[str]] = {}
    for act, words in spoken:
        said.setdefault(act.agent_id, []).extend(words)
    return {id: _sample(words) for id, words in said.items() if len(words) >= SAMPLE}


def _pairs(samples: Mapping[int, list[str]]) -> dict[frozenset[int], float]:
    return {
        frozenset((one, other)): likeness(samples[one], samples[other])
        for one, other in combinations(samples, 2)
    }


def _periods(spoken: Spoken, voices: int) -> list[tuple[float, float]]:
    """Stretches with the same number of texts, as many as leave enough words of each agent."""
    if voices < 2:
        return []
    total = sum(len(words) for _, words in spoken)
    count = min(MOST_PERIODS, total // (2 * SAMPLE * voices))
    found = []
    for i in range(count):
        part = spoken[i * len(spoken) // count : (i + 1) * len(spoken) // count]
        pairs = _pairs(_samples(part))
        if pairs:
            found.append((part[0][0].at, mean(pairs.values())))
    return found if len(found) > 1 else []


def _common_words(texts: Mapping[int, list[list[str]]]) -> list[CommonWord]:
    """What everybody says, first by how many agents say it."""
    uses: Counter[str] = Counter()
    agents: Counter[str] = Counter()
    for said in texts.values():
        words = Counter(_join(said))
        uses.update(words)
        agents.update(words.keys())
    ranked = sorted((w for w in uses if agents[w] > 1), key=lambda w: (-agents[w], -uses[w], w))
    return [CommonWord(w, agents[w], uses[w]) for w in ranked[:COMMON_WORDS]]
