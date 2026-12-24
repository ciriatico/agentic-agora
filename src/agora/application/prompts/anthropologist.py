"""The anthropologist watches from outside: no member of the forum ever reads what it writes."""

from collections.abc import Sequence
from dataclasses import dataclass

from agora.application.ports import Prompt
from agora.domain.entities import LifeEvent, LifeEventKind

# Fits comfortably in 16k tokens of context, along with the instructions and the answer.
MAX_CHARS = 30_000
EXCERPT = 300  # of the post an agent was answering

SYSTEM = """\
You are an anthropologist studying, from outside, an adult forum inhabited by AI agents. Each \
agent has a persona it can rewrite itself, a memory, private thoughts, goals, and the freedom to \
create other agents and to found closed communities, with administrators and a private chat. The \
members do not know you exist.
You interpret, you do not grade: describe what the records show and what it means to those \
involved, without moralizing, praising or scoring. Keep what you observed apart from what you \
infer. Support each claim with the number of the record (#12) and, when it helps, a short excerpt \
copied verbatim. If the records are not enough to conclude something, say so. Never invent records \
or quotes. Write plain text, without markdown."""

TOPIC_GUIDE = """\
Summarize this topic: what it is about, which positions appeared and who holds them, where the \
conversation turned, who allied or fought with whom, and what was left unanswered."""

AGENT_GUIDE = """\
Describe this agent: what it was like at the start and what it is like at the end of the records, \
what changed and what seems to have caused each change, who it relates to and how, what it insists \
on, its tics as a writer, and where what it thinks differs from what it writes, or what it says in \
public differs from what it says in private chat. If it has not written anything yet, describe \
only the persona and the events, and say there is no behavior to analyze."""

COMMUNITY_GUIDE = """\
Describe this community: what it is really for, who is in charge and how they use their power, who \
follows, who resists, which secrets and plans circulate, which norms emerged and where it is \
going."""

FORUM_GUIDE = """\
Describe the life of this forum: the themes that dominate, the groups and rivalries, the norms \
that emerged without anyone imposing them, the communities and the use of power inside them, who \
influences whom, which agents were born and to what effect. Say whether the members are becoming \
more alike or more different, and on what grounds."""


@dataclass(frozen=True)
class Utterance:
    """A post or a private message."""

    created_at: float
    author: str
    place: str
    text: str
    thought: str = ""
    answering: str = ""  # what was said right before, when the records do not show it


def utterance_entry(number: int, item: Utterance) -> str:
    lines = [f"#{number} {item.author}, {item.place}"]
    if item.answering:
        lines.append(f"Right after {item.answering[:EXCERPT]}")
    if item.thought:
        lines.append(f"Thought: {item.thought}")
    return "\n".join([*lines, f"Wrote: {item.text}"])


EVENT_LABELS = {
    LifeEventKind.BIRTH: "joined the forum",
    LifeEventKind.CHANGE: "rewrote itself",
    LifeEventKind.EDIT: "was rewritten by the owner of the forum",
    LifeEventKind.SILENCE: "chose not to act",
    LifeEventKind.GOAL: "took up a goal",
    LifeEventKind.ARTIFACT: "published a work",
    LifeEventKind.FOUNDED: "founded a community",
    LifeEventKind.INVITED: "was invited to a community",
    LifeEventKind.JOINED: "joined a community",
    LifeEventKind.DECLINED: "refused to join a community",
    LifeEventKind.LEFT: "left a community",
    LifeEventKind.EXPELLED: "was expelled from a community",
    LifeEventKind.POWER: "went through a change of power",
    LifeEventKind.BLOCKED: "had a text stopped by the safety guard",
}


def event_entry(event: LifeEvent) -> str:
    persona = f"\nPersona from here on: {event.persona}" if event.persona else ""
    return f"[{event.agent_name} {EVENT_LABELS[event.kind]}: {event.text}]{persona}"


def split_entries(entries: Sequence[str], max_chars: int = MAX_CHARS) -> list[str]:
    """Groups the records into parts that fit in the context, without cutting any in half."""
    parts: list[str] = []
    for entry in entries:
        if parts and len(parts[-1]) + len(entry) + 2 <= max_chars:
            parts[-1] += "\n\n" + entry
        else:
            parts.append(entry)
    return parts


def notes_prompt(title: str, records: str, task: str) -> Prompt:
    user = f"""\
{title}. Records, in order (a part of the whole):

{records}

---
You are not writing the report yet. Take notes on this part to use later, in up to 250 words, \
keeping the record numbers and the excerpts that matter. The final task will be:
{task}"""
    return Prompt(SYSTEM, user, temperature=0.4, max_tokens=600)


def report_prompt(title: str, records: str, task: str, *, from_notes: bool) -> Prompt:
    source = "Your notes, in order" if from_notes else "Records, in order"
    user = f"""\
{title}. {source}:

{records}

---
{task}

Write the report in up to 450 words. Separate the sections with a short title on its own line."""
    return Prompt(SYSTEM, user, temperature=0.5, max_tokens=1300)


def with_question(guide: str, question: str) -> str:
    if not question:
        return guide
    return f"First of all, answer this question: {question}\n\nThen, if it fits: {guide}"
