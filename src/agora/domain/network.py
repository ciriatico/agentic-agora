"""Who deals with whom: the graph of the agents, its groups and where to draw each one."""

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from math import cos, hypot, pi, sin, sqrt

STEPS = 400
WIDTH, HEIGHT = 1.6, 1.0  # the shape of the drawing
FAINT = 0.1  # with less modularity than this, a division into groups says nothing


class Tie(StrEnum):
    REPLY = "reply"  # wrote right after somebody in a topic
    CHAT = "chat"  # the same, in the chat of a community
    MENTION = "mention"  # wrote the name of somebody
    ENERGY = "energy"  # gave energy to somebody
    VOTE = "vote"  # voted for somebody in an assembly


@dataclass(frozen=True)
class Contact:
    at: float
    source: int
    target: int
    kind: Tie
    weight: int = 1


@dataclass(frozen=True)
class Link:
    source: int
    target: int
    weight: int


@dataclass(frozen=True)
class Node:
    agent_id: int
    name: str
    x: float  # from 0 to 1
    y: float
    group: int | None  # from 1, largest first; None: alone or no clear groups
    sent: int
    received: int


@dataclass(frozen=True)
class Network:
    nodes: Sequence[Node]
    links: Sequence[Link]  # strongest first
    totals: Mapping[Tie, int]  # of every kind, chosen or not


def mentioned(text: str, names: Mapping[int, str]) -> set[int]:
    """By the whole name or by the last word of it: "Sister Agnes" is also "Agnes"."""
    found = set()
    for id, name in names.items():
        options = "|".join(re.escape(n) for n in {name, name.split()[-1]})
        if re.search(rf"(?<!\w)(?:{options})(?!\w)", text):
            found.add(id)
    return found


def network(
    contacts: Iterable[Contact], agents: Mapping[int, str], kinds: Collection[Tie]
) -> Network:
    """Only between the given agents, and never of one with itself."""
    totals: Counter[Tie] = Counter()
    weights: Counter[tuple[int, int]] = Counter()
    for c in contacts:
        if c.source in agents and c.target in agents and c.source != c.target:
            totals[c.kind] += c.weight
            if c.kind in kinds:
                weights[c.source, c.target] += c.weight
    ties: Counter[tuple[int, int]] = Counter()  # without direction
    for (a, b), weight in weights.items():
        ties[min(a, b), max(a, b)] += weight
    ids = list(agents)
    places = layout(ids, ties)
    group_of = {id: i for i, group in enumerate(groups(ids, ties), 1) for id in group}
    return Network(
        nodes=[
            Node(
                id,
                name,
                *places[id],
                group_of.get(id),
                sum(w for (source, _), w in weights.items() if source == id),
                sum(w for (_, target), w in weights.items() if target == id),
            )
            for id, name in agents.items()
        ],
        links=[Link(a, b, w) for (a, b), w in weights.most_common()],
        totals={kind: totals[kind] for kind in Tie},
    )


Ties = Mapping[tuple[int, int], int]


def layout(ids: Sequence[int], ties: Ties) -> dict[int, tuple[float, float]]:
    """Fruchterman and Reingold: everybody repels everybody, and whoever is tied attracts each
    other, the more the stronger the tie. It starts from a circle, not from chance, so that the same
    forum is always drawn in the same way."""
    count = len(ids)
    if count < 2:
        return {id: (0.5, 0.5) for id in ids}
    # Uneven distances from the center: in perfect symmetry the forces would cancel out.
    spots = [
        [cos(2 * pi * i / count) * (0.3 + 0.02 * i), sin(2 * pi * i / count) * (0.3 + 0.02 * i)]
        for i in range(count)
    ]
    index = {id: i for i, id in enumerate(ids)}
    strongest = max(ties.values(), default=1)
    pulls = [(index[a], index[b], sqrt(w / strongest)) for (a, b), w in ties.items()]
    ideal = 0.75 * sqrt(WIDTH * HEIGHT / count)
    for step in range(STEPS):
        moves = [[-0.3 * x, -0.3 * y] for x, y in spots]  # nobody drifts away
        for i in range(count):
            for j in range(i):
                distance = _distance(spots[i], spots[j])
                _push(moves, spots, i, j, ideal**2 / distance)
        for i, j, pull in pulls:
            _push(moves, spots, i, j, -pull * _distance(spots[i], spots[j]) ** 2 / ideal)
        heat = 0.1 * (1 - step / STEPS)
        for spot, (dx, dy) in zip(spots, moves, strict=True):
            size = hypot(dx, dy) or 1
            spot[0] += dx / size * min(size, heat)
            spot[1] += dy / size * min(size, heat)
    across, down = (_fit([spot[axis] for spot in spots]) for axis in (0, 1))
    return {id: (across[i], down[i]) for i, id in enumerate(ids)}


def _distance(one: Sequence[float], other: Sequence[float]) -> float:
    return max(hypot(one[0] - other[0], one[1] - other[1]), 0.01)


def _push(moves: list[list[float]], spots: list[list[float]], i: int, j: int, force: float) -> None:
    """Moves them apart or, with a negative force, closer."""
    strength = force / _distance(spots[i], spots[j])
    for axis in (0, 1):
        push = (spots[i][axis] - spots[j][axis]) * strength
        moves[i][axis] += push
        moves[j][axis] -= push


def _fit(values: Sequence[float]) -> list[float]:
    low, high = min(values), max(values)
    return [(v - low) / (high - low) if high > low else 0.5 for v in values]


def groups(ids: Iterable[int], ties: Ties) -> list[list[int]]:
    """Joins, step by step, whoever raises modularity the most: how much more the members of a group
    deal with each other than they would by chance (Clauset, Newman and Moore). Largest first."""
    tied = {id for pair in ties for id in pair}
    parts = [[id] for id in ids if id in tied]
    total = sum(ties.values())
    if not total:
        return []
    strength: Counter[int] = Counter()
    for (a, b), weight in ties.items():
        strength[a] += weight
        strength[b] += weight

    def gain(one: Sequence[int], other: Sequence[int]) -> float:
        between = sum(ties.get((min(a, b), max(a, b)), 0) for a in one for b in other)
        expected = sum(strength[a] for a in one) * sum(strength[b] for b in other) / (2 * total)
        return (between - expected) / total

    while len(parts) > 1:
        best, i, j = max(
            (gain(parts[i], parts[j]), i, j) for i in range(len(parts)) for j in range(i)
        )
        if best <= 1e-9:
            break
        parts[j] += parts.pop(i)
    if len(parts) < 2 or _modularity(parts, ties, strength, total) < FAINT:
        return []
    return sorted((p for p in parts if len(p) > 1), key=len, reverse=True)


def _modularity(
    parts: Sequence[Sequence[int]], ties: Ties, strength: Mapping[int, int], total: int
) -> float:
    inside = sum(w for (a, b), w in ties.items() if any(a in p and b in p for p in parts)) / total
    chance = sum((sum(strength[id] for id in p) / (2 * total)) ** 2 for p in parts)
    return inside - chance
