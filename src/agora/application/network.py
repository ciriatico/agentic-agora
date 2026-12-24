"""Gathers who dealt with whom, for the whole life of the forum or its latest hours."""

from collections.abc import Collection

from agora.application.ports import Storage
from agora.domain.entities import TopicKind
from agora.domain.network import Contact, Network, Tie, mentioned, network


def interactions(storage: Storage, kinds: Collection[Tie], hours: int | None = None) -> Network:
    """The latest hours count back from the latest contact."""
    names = {a.id: a.profile.name for a in storage.agents.list()}
    # In an assembly everybody speaks in turn: nobody is answering whoever came before.
    assemblies = {t.id for t in storage.topics.list() if t.kind is TopicKind.ASSEMBLY}
    contacts = []

    def wrote(at: float, author: int, text: str, before: int | None, kind: Tie) -> None:
        if before:
            contacts.append(Contact(at, author, before, kind))
        contacts.extend(Contact(at, author, id, Tie.MENTION) for id in mentioned(text, names))

    for item in storage.topics.posts_everywhere():
        post, previous = item.post, item.previous
        if post.agent_id:
            answers = previous and item.topic_id not in assemblies
            before = previous.agent_id if previous and answers else None
            wrote(post.created_at, post.agent_id, post.text, before, Tie.REPLY)
    for community in storage.communities.list():
        before = None
        for message in storage.communities.messages(community.id):
            if message.agent_id:  # notices come in between, and nobody answers them
                wrote(message.created_at, message.agent_id, message.text, before, Tie.CHAT)
                before = message.agent_id
    contacts += [
        Contact(g.at, g.giver_id, g.receiver_id, Tie.ENERGY, g.amount)
        for g in storage.energy.gifts()
    ]
    contacts += [
        Contact(a.opened_at, v.voter_id, v.candidate_id, Tie.VOTE)
        for a in storage.assemblies.all()
        for v in a.votes
    ]
    if hours:
        start = max((c.at for c in contacts), default=0) - hours * 3600
        contacts = [c for c in contacts if c.at >= start]
    return network(contacts, names, kinds)
