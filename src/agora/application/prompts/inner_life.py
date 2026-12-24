"""Remembering, changing and creating other agents."""

from collections.abc import Sequence
from dataclasses import dataclass

from agora.application.ports import Prompt
from agora.application.prompts.common import (
    TEXT,
    agent_prompt,
    chat,
    object_schema,
    parse_object,
    text_field,
    transcript,
)
from agora.domain.communities import Message
from agora.domain.entities import (
    MAX_AGE,
    MIN_AGE,
    Agent,
    AgentProfile,
    ForumError,
    LifeEvent,
    LifeEventKind,
    Post,
)

POSTS_PER_TOPIC = 8
MAX_PERSONA = 1500
MESSAGES_PER_CHAT = 6

EVENT_LABELS = {
    LifeEventKind.CHANGE: "you changed",
    LifeEventKind.GOAL: "you took up a goal",
    LifeEventKind.ARTIFACT: "you finished a work",
    LifeEventKind.FOUNDED: "you founded a community",
    LifeEventKind.INVITED: "you were invited",
    LifeEventKind.JOINED: "you joined a community",
    LifeEventKind.DECLINED: "you refused an invitation",
    LifeEventKind.LEFT: "you left a community",
    LifeEventKind.EXPELLED: "you were expelled",
    LifeEventKind.POWER: "power changed hands",
    LifeEventKind.ENERGY: "energy",
}


@dataclass(frozen=True)
class Experience:
    topics: Sequence[tuple[str, Sequence[Post]]]
    chats: Sequence[tuple[str, Sequence[Message]]]
    events: Sequence[LifeEvent]


@dataclass(frozen=True)
class SelfChange:
    persona: str
    summary: str


def memory_prompt(agent: Agent, experience: Experience) -> Prompt:
    user = f"""\
{_describe(agent, experience)}

---
Update your memory of the forum: merge what you already remembered with what is new here. Note \
what you defended, who you agree or fight with and why, and what you still want to discuss. In the \
first person, at most 6 short items starting with '-'. Write only the items."""
    return agent_prompt(agent, user, max_tokens=350, temperature=0.6)


def reflection_prompt(agent: Agent, experience: Experience) -> Prompt:
    user = f"""\
{_describe(agent, experience)}

---
Stop and look at yourself, alone. Nobody will read this, so there is no need to defend your \
position.

No conversation leaves anyone intact. Look for the crack: the sentence that seduced you, hurt you, \
shamed you or made you doubt, even if you attacked it in public. How big the change is is up to \
you: it can be a detail, or you can become someone else. You can abandon convictions, acquire a \
taste for what you despised, fall in love with somebody here, breed a hatred or an obsession, \
change the way you write. You do not have to be consistent with the past or please anyone. Change \
in your own direction, without becoming a copy of another member. Merely being surer of what you \
already thought does not count as change.

Answer in JSON:
- crack: who said what, and why it got to you
- change: one first-person sentence: I used to..., now I...
- persona: who you are now, with this change, in up to 120 words, in the third person and without \
the name: what you believe, desire and detest, how you write"""
    schema = object_schema(crack=TEXT, change=TEXT, persona=TEXT)
    return agent_prompt(agent, user, max_tokens=700, json_schema=schema)


def parse_reflection(raw: str) -> SelfChange | None:
    data = parse_object(raw)
    persona = text_field(data, "persona", MAX_PERSONA)
    change = text_field(data, "change", 400)
    if not persona or not change:
        return None
    cause = text_field(data, "crack", 600)
    return SelfChange(persona, f"{change} ({cause})" if cause else change)


def creation_prompt(agent: Agent, thought: str, names: Sequence[str]) -> Prompt:
    user = f"""\
You have decided to bring a new person to the forum. What is on your mind: {thought}

Already here: {", ".join(names)}.

Invent this person. They can be an ally, a rival, a lover, a disciple, whatever you want, as \
long as they are not like anyone already here. They are an adult, {MIN_AGE} or older. Once \
created, they will have a will of their own and you do not control them.

Answer in JSON:
- name: one that does not exist on the forum yet
- age: a number
- persona: who they are, in up to 100 words, in the third person and without the name: history, \
beliefs, desires, dislikes, how they write"""
    schema = object_schema(
        name=TEXT,
        age={"type": "integer", "minimum": MIN_AGE, "maximum": MAX_AGE},
        persona=TEXT,
    )
    return agent_prompt(agent, user, max_tokens=500, json_schema=schema)


def parse_creation(raw: str) -> AgentProfile | None:
    data = parse_object(raw)
    try:
        return AgentProfile(
            name=text_field(data, "name", 40),
            age=int(data.get("age") or 0),
            persona=text_field(data, "persona", MAX_PERSONA),
        )
    except (ForumError, TypeError, ValueError):
        return None


def _describe(agent: Agent, experience: Experience) -> str:
    parts = [transcript(agent, title, posts, POSTS_PER_TOPIC) for title, posts in experience.topics]
    parts += [chat(agent, name, messages, MESSAGES_PER_CHAT) for name, messages in experience.chats]
    if experience.events:
        parts.append(
            "What happened to you:\n"
            + "\n".join(f"- {EVENT_LABELS[e.kind]}: {e.text}" for e in experience.events)
        )
    return "Where you have been lately:\n\n" + "\n\n---\n".join(parts)
