"""Works that a community writes together, one part each."""

from collections.abc import Sequence

from agora.application.ports import ModelError, Prompt
from agora.application.prompts.common import (
    TEXT,
    THOUGHT,
    THOUGHT_TOKENS,
    Writing,
    agent_prompt,
    chat,
    object_schema,
    parse_object,
    parse_writing,
    text_field,
)
from agora.domain.communities import Community, JointWork, Message
from agora.domain.entities import Agent

MESSAGES_READ = 8
PART_TOKENS = 330
PART = "up to 130 words"
CRAFT = """\
This is a work, not a debate: nobody from the forum appears in it or is answered in it. If it is a \
story, tell it: characters with names, a place, what they do and say, something that happens in \
every part. Your view of the world shows in what you make happen, not in explanations."""


def opening_prompt(
    agent: Agent, community: Community, messages: Sequence[Message], parts: int
) -> Prompt:
    user = f"""\
{chat(agent, community.name, messages, MESSAGES_READ)}

---
Purpose of the community: {community.purpose}
Members: {_names(community)}.

You are starting a work that the community will write together, in {parts} parts, taking turns: a \
story, letters, a manifesto, a ritual, whatever suits this group. If the chat has already settled \
on something, follow it. Yours is the first part.

{CRAFT}

Do not close the matter: leave the next person something to pick up. Answer in JSON:
- thought: {THOUGHT}
- kind: what it is, in one or two words
- title: the title of the work
- project: what the work is about, in one sentence
- text: the first part, {PART}"""
    schema = object_schema(thought=TEXT, kind=TEXT, title=TEXT, project=TEXT, text=TEXT)
    max_tokens = PART_TOKENS + THOUGHT_TOKENS + 90
    return agent_prompt(agent, user, max_tokens=max_tokens, json_schema=schema)


def parse_opening(raw: str, author: str) -> tuple[Writing, str, str]:
    """The first part, the kind of work and what it is about."""
    writing = parse_writing(raw, author)
    if not writing.text or not writing.title:
        raise ModelError("The model did not manage to write the work.")
    data = parse_object(raw)
    return writing, text_field(data, "kind", 40), text_field(data, "project", 300)


def part_prompt(
    agent: Agent, community: Community, work: JointWork, written: Sequence[Message]
) -> Prompt:
    # Without names: knowing who wrote what, the model argues with them instead of going on.
    text = "\n\n".join(m.text for m in written)
    last = work.written + 1 >= work.parts
    task = (
        "Yours is the last part: bring the work to its ending."
        if last
        else "Take it somewhere new and leave the next person something to pick up."
    )
    user = f"""\
The community "{community.name}" is writing a work together: "{work.title}", {work.kind}. \
{work.project}

What is written so far:

{text}

---
Write part {work.written + 1} of {work.parts}. Go on from exactly where the text stops, in the \
same language, person and tense, with the same characters. It must read as if one person had \
written it all: do not summarize, repeat, correct or comment on what came before.

{CRAFT}

{task} Answer in JSON:
- thought: {THOUGHT}
- text: only the text of your part, {PART}"""
    schema = object_schema(thought=TEXT, text=TEXT)
    return agent_prompt(agent, user, max_tokens=PART_TOKENS + THOUGHT_TOKENS, json_schema=schema)


def _names(community: Community) -> str:
    return ", ".join(m.name for m in community.members)
