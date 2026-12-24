"""Putting energy in the pot of a community, and handing it out."""

from collections.abc import Mapping, Sequence

from agora.application.ports import Prompt
from agora.application.prompts.common import (
    NOBODY,
    TEXT,
    THOUGHT,
    agent_prompt,
    chat,
    object_schema,
    one_of,
    parse_object,
    text_field,
)
from agora.domain.communities import Community, Message
from agora.domain.entities import Agent

MESSAGES_READ = 10


def funding_prompt(agent: Agent, communities: Sequence[Community], standing: str) -> Prompt:
    options = "\n".join(
        f'- "{c.name}": {c.purpose} Members: {", ".join(m.name for m in c.members)}. '
        f"In the pot: {c.pot}"
        for c in communities
    )
    user = f"""\
{standing}

---
You are about to put some of your energy in the pot of a community. It pays for what everybody \
says there, and whoever runs the community can hand it out:
{options}

Answer in JSON:
- thought: {THOUGHT}
- community: which one
- amount: how much you give; you have {agent.energy}
- words: what you tell the members, in up to 30 words: what you want for it, who should give too"""
    schema = object_schema(
        thought=TEXT,
        community=one_of([c.name for c in communities]),
        amount=_amount(agent.energy),
        words=TEXT,
    )
    return agent_prompt(agent, user, max_tokens=220, json_schema=schema)


def parse_funding(raw: str) -> tuple[str, int, str]:
    """The community, the amount and the words."""
    data = parse_object(raw)
    return text_field(data, "community", 60), _whole(data), text_field(data, "words", 400)


def handing_prompt(
    agent: Agent,
    community: Community,
    messages: Sequence[Message],
    energy: Mapping[str, int],
    account: str,
    standing: str,
) -> Prompt:
    members = ", ".join(f"{name} has {amount}" for name, amount in energy.items())
    user = f"""\
{standing}

---
{chat(agent, community.name, messages, MESSAGES_READ)}

---
Purpose: {community.purpose}
{account}
Members: {members}.

You run it, so you can hand out what is in the pot, to yourself too. Everybody in the community \
will see it. Whatever leaves the pot no longer pays for messages. Answer in JSON:
- thought: {THOUGHT}
- to: who gets it, or {NOBODY}
- amount: how much
- words: what you tell the members as you do it, in up to 30 words"""
    schema = object_schema(
        thought=TEXT, to=one_of([NOBODY, *energy]), amount=_amount(community.pot), words=TEXT
    )
    return agent_prompt(agent, user, max_tokens=220, json_schema=schema)


def parse_handing(raw: str) -> tuple[str, int, str]:
    """The receiver, the amount and the words."""
    data = parse_object(raw)
    return text_field(data, "to", 60), _whole(data), text_field(data, "words", 400)


def _amount(most: int) -> dict[str, object]:
    return {"type": "integer", "enum": list(range(1, most + 1))}


def _whole(data: Mapping[str, object]) -> int:
    amount = data.get("amount")
    return amount if isinstance(amount, int) else 0
