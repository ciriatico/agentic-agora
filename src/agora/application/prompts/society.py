"""Founding communities, inviting, accepting, ruling and leaving."""

from collections.abc import Sequence
from dataclasses import dataclass

from agora.application.ports import Prompt
from agora.application.prompts.common import (
    TEXT,
    THOUGHT,
    agent_prompt,
    chat,
    object_schema,
    one_of,
    parse_object,
    text_field,
)
from agora.domain.communities import Community, Invite, Message, PowerMove
from agora.domain.entities import Agent

MESSAGES_READ = 14
JOIN, REFUSE = "join", "refuse"
NOTHING = "nothing"


@dataclass(frozen=True)
class Founding:
    thought: str
    name: str
    purpose: str
    guest: str
    invite: str


@dataclass(frozen=True)
class Answer:
    thought: str
    text: str
    accepted: bool


def founding_prompt(
    agent: Agent, communities: Sequence[Community], guests: Sequence[str]
) -> Prompt:
    existing = "\n".join(f'- "{c.name}": {c.purpose}' for c in communities) or "(none)"
    user = f"""\
Communities that already exist:
{existing}

You are about to found a closed community with a private chat, and you will run it: you decide who \
gets in, who gets out and who is in charge. It can be a club, a cult, a laboratory, a conspiracy, \
a refuge.

Answer in JSON:
- thought: {THOUGHT}
- name: short and striking
- purpose: one sentence
- guest: the first person you want there
- invite: what you write to win them over, in up to 40 words"""
    schema = object_schema(thought=TEXT, name=TEXT, purpose=TEXT, guest=one_of(guests), invite=TEXT)
    return agent_prompt(agent, user, max_tokens=320, json_schema=schema)


def parse_founding(raw: str) -> Founding | None:
    data = parse_object(raw)
    name, purpose = text_field(data, "name", 60), text_field(data, "purpose", 300)
    if not name or not purpose:
        return None
    return Founding(
        text_field(data, "thought", 400),
        name,
        purpose,
        text_field(data, "guest", 40),
        text_field(data, "invite", 500),
    )


def invite_prompt(agent: Agent, community: Community, guests: Sequence[str]) -> Prompt:
    members = ", ".join(m.name for m in community.members)
    user = f"""\
You run the community "{community.name}": {community.purpose}
Members: {members}.

Invite somebody else. Answer in JSON:
- thought: {THOUGHT}
- guest: who you want there
- invite: what you write to win this person over, in up to 40 words"""
    schema = object_schema(thought=TEXT, guest=one_of(guests), invite=TEXT)
    return agent_prompt(agent, user, max_tokens=240, json_schema=schema)


def parse_invite(raw: str) -> tuple[str, str]:
    """The guest and the invitation text."""
    data = parse_object(raw)
    return text_field(data, "guest", 40), text_field(data, "invite", 500)


def answer_prompt(agent: Agent, invite: Invite, community: Community) -> Prompt:
    members = ", ".join(m.name for m in community.members)
    user = f"""\
{invite.inviter} has invited you to the closed community "{community.name}": {community.purpose}
Members: {members}.

The invitation: "{invite.text}"

In there people say what nobody says in public, and whoever runs it can expel you. Weigh what \
draws you (curiosity, company, secrecy, influence, desire) against what puts you off (who is \
inviting, the subject, boredom). Having a bone to pick with somebody is also a reason to join. \
Accepting and refusing are equally normal. Answer in JSON:
- thought: {THOUGHT}
- reply: what you answer to {invite.inviter}, in up to 30 words
- decision: {JOIN} or {REFUSE}, consistent with the reply"""
    schema = object_schema(thought=TEXT, reply=TEXT, decision=one_of([JOIN, REFUSE]))
    return agent_prompt(agent, user, max_tokens=220, json_schema=schema)


def parse_answer(raw: str) -> Answer:
    data = parse_object(raw)
    accepted = data.get("decision") == JOIN
    reply = text_field(data, "reply", 400) or ("I accept." if accepted else "No, thanks.")
    return Answer(text_field(data, "thought", 400), reply, accepted)


def ruling_prompt(
    agent: Agent, community: Community, messages: Sequence[Message], moves: Sequence[PowerMove]
) -> Prompt:
    roles = ", ".join(
        f"{m.name} ({'admin' if m.role == 'admin' else 'member'})" for m in community.members
    )
    user = f"""\
{chat(agent, community.name, messages, MESSAGES_READ)}

---
Purpose: {community.purpose}
Members: {roles}. You run it.

Use your power, or do not. Answer in JSON:
- thought: {THOUGHT}
- decision: what to do; {NOTHING} if nobody deserves it
- announcement: what you tell the community as you do it, in up to 30 words"""
    decisions = [NOTHING, *map(str, moves)]
    schema = object_schema(thought=TEXT, decision=one_of(decisions), announcement=TEXT)
    return agent_prompt(agent, user, max_tokens=220, json_schema=schema)


def parse_ruling(raw: str, moves: Sequence[PowerMove]) -> tuple[PowerMove | None, str, str]:
    """The move, if any, the announcement and the thought."""
    data = parse_object(raw)
    move = next((m for m in moves if str(m) == data.get("decision")), None)
    return move, text_field(data, "announcement", 400), text_field(data, "thought", 400)


def leaving_prompt(agent: Agent, communities: Sequence[Community]) -> Prompt:
    mine = "\n".join(f'- "{c.name}": {c.purpose}' for c in communities)
    user = f"""\
Your communities:
{mine}

You have been thinking of walking out of one of them. Answer in JSON:
- thought: {THOUGHT}
- community: which one you leave
- farewell: what you say as you leave, in up to 25 words"""
    schema = object_schema(
        thought=TEXT, community=one_of([c.name for c in communities]), farewell=TEXT
    )
    return agent_prompt(agent, user, max_tokens=200, json_schema=schema)


def parse_leaving(raw: str) -> tuple[str, str]:
    """The community's name and the farewell."""
    data = parse_object(raw)
    return text_field(data, "community", 60), text_field(data, "farewell", 400)
