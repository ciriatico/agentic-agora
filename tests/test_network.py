import pytest

from agora.domain.assembly import Vote
from agora.domain.communities import Message, Role
from agora.domain.energy import Gift
from agora.domain.entities import Post, TopicKind
from agora.domain.network import Contact, Tie, groups, layout, mentioned, network

HOUR = 3600
# Two trios that deal a lot inside and once between them.
TRIOS = {(1, 2): 9, (2, 3): 9, (1, 3): 9, (4, 5): 9, (5, 6): 9, (4, 6): 9, (3, 4): 1}


def test_groups_are_who_deals_more_with_each_other_than_by_chance():
    assert groups([1, 2, 3, 4, 5, 6, 7], TRIOS) == [[1, 2, 3], [4, 5, 6]]


def test_when_everybody_deals_with_everybody_there_are_no_groups():
    everybody = {(a, b): 5 for b in range(6) for a in range(b)}
    assert groups(range(6), everybody) == [] == groups([1, 2], {})


def test_the_drawing_brings_together_who_is_tied_and_is_always_the_same():
    places = layout([1, 2, 3, 4, 5, 6, 7], TRIOS)
    assert places == layout([1, 2, 3, 4, 5, 6, 7], TRIOS)
    assert all(0 <= v <= 1 for place in places.values() for v in place)

    def distance(a, b):
        return ((places[a][0] - places[b][0]) ** 2 + (places[a][1] - places[b][1]) ** 2) ** 0.5

    within = [distance(a, b) for (a, b), weight in TRIOS.items() if weight > 1]
    between = [distance(a, b) for a in (1, 2, 3) for b in (4, 5, 6)]
    assert max(within) < sum(between) / len(between)
    assert min(distance(a, b) for a in places for b in places if a != b) > 0.05


@pytest.mark.parametrize("count", [0, 1, 2])
def test_few_agents_fit_too(count):
    assert len(layout(range(count), {})) == count


def test_names_are_found_whole_or_by_their_last_word():
    names = {1: "Sister Agnes", 2: "Rosa", 3: "Ana"}
    assert mentioned("Agnes, a pink rosa is not Rosa.", names) == {1, 2}
    assert mentioned("Rosana, sister!", names) == set()


def test_only_the_chosen_kinds_between_agents_that_exist():
    contacts = [
        Contact(1, 1, 2, Tie.REPLY),
        Contact(1, 1, 2, Tie.REPLY),
        Contact(1, 2, 1, Tie.ENERGY, 3),
        Contact(1, 1, 1, Tie.REPLY),
        Contact(1, 9, 1, Tie.REPLY),
    ]
    found = network(contacts, {1: "Ana", 2: "Bia"}, [Tie.REPLY])
    [link] = found.links
    assert (link.source, link.target, link.weight) == (1, 2, 2)
    assert [(n.sent, n.received) for n in found.nodes] == [(2, 0), (0, 2)]
    assert (found.totals[Tie.REPLY], found.totals[Tie.ENERGY], found.totals[Tie.VOTE]) == (2, 3, 0)


def links(forum, kind, hours=None):
    return {(k.source, k.target): k.weight for k in forum.service.network([kind], hours).links}


def test_every_kind_is_read_from_the_forum(forum):
    ana, bia = forum.add("Ana").id, forum.add("Bia").id
    storage = forum.storage
    topic = storage.topics.add("T", Post("Ana", "Hi", 0, ana), TopicKind.DISCUSSION)
    storage.topics.add_post(topic, Post("Bia", "Hi, Ana", 1, bia))
    storage.topics.add_post(topic, Post("Host", "Hi", 2))
    storage.topics.add_post(topic, Post("Ana", "To the host", 3, ana))
    assembly = storage.topics.add("A", Post("Ana", "Me", 10 * HOUR, ana), TopicKind.ASSEMBLY)
    storage.topics.add_post(assembly, Post("Bia", "No, me", 10 * HOUR, bia))
    storage.assemblies.open(assembly, 3, 10 * HOUR)
    storage.assemblies.add_vote(1, Vote(ana, "Ana", bia, "Bia"))
    storage.energy.add_gift(Gift(ana, bia, 5, 2))
    club = forum.service.create_community("C", "P", {ana: Role.ADMIN, bia: Role.MEMBER})
    for author, id in (("Ana", ana), ("Notice", None), ("Bia", bia)):
        storage.communities.add_message(club, Message(author, "Psst", 6, id))
    assert links(forum, Tie.REPLY) == {(bia, ana): 1}
    assert links(forum, Tie.MENTION) == {(bia, ana): 1}
    assert links(forum, Tie.CHAT) == {(bia, ana): 1}
    assert links(forum, Tie.ENERGY) == {(ana, bia): 2}
    assert links(forum, Tie.VOTE) == {(ana, bia): 1}
    assert links(forum, Tie.REPLY, 1) == {} and links(forum, Tie.VOTE, 1) == {(ana, bia): 1}
