"""Speaking, voting and dividing in the assembly."""

from collections.abc import Sequence

from agora.application.ports import Prompt
from agora.application.prompts.common import (
    LENGTHS,
    NOBODY,
    TEXT,
    THOUGHT,
    THOUGHT_TOKENS,
    Writing,
    agent_prompt,
    object_schema,
    one_of,
    parse_object,
    parse_writing,
    transcript,
    writing_prompt,
)
from agora.domain.assembly import Assembly, Tally, Win
from agora.domain.entities import Agent, Post, Verbosity

POSTS_IN_CONTEXT = 26  # everybody's speech and vote, with the largest population
SHARES = 3


def speech_prompt(
    agent: Agent, assembly: Assembly, title: str, posts: Sequence[Post], standing: str
) -> Prompt:
    user = f"""\
{_material(agent, title, posts, standing)}
The assembly gives {assembly.prize} of energy to one of you, by open vote. This is your turn to \
speak; the voting comes after everybody has spoken. You cannot vote for yourself, and whoever wins \
divides the energy as they please.

Say who should get it and how the {assembly.prize} should be divided, by name and in numbers. You \
can ask for votes and promise a share, propose a deal to somebody, call in a debt that is on \
record above, support an ally or expose whoever does not pay back. Answer the offers already made. \
Speak in your own voice, but about energy: this is not the place for theory. Speaking here is \
free."""
    return writing_prompt(agent, user, LENGTHS[Verbosity.SHORT])


def vote_prompt(
    agent: Agent,
    assembly: Assembly,
    title: str,
    posts: Sequence[Post],
    standing: str,
    candidates: Sequence[str],
) -> Prompt:
    user = f"""\
{_material(agent, title, posts, standing)}
Vote on who gets the {assembly.prize} of energy. The vote is public and will be remembered. Weigh \
what you were promised, whom you trust, what you owe, whom you desire and whom you want to see \
without a voice. You can keep your word or break it.

Answer in JSON:
- thought: {THOUGHT}
- vote: who gets your vote
- text: what you tell everybody as you vote, without repeating the name of the vote. Length: \
{LENGTHS[Verbosity.LINE].instruction}"""
    schema = object_schema(thought=TEXT, vote=one_of(candidates), text=TEXT)
    max_tokens = LENGTHS[Verbosity.LINE].max_tokens + THOUGHT_TOKENS + 40
    return agent_prompt(agent, user, max_tokens=max_tokens, json_schema=schema)


def parse_vote(raw: str, author: str) -> tuple[str, Writing]:
    return str(parse_object(raw).get("vote") or ""), parse_writing(raw, author)


def division_prompt(
    agent: Agent,
    win: Win,
    title: str,
    posts: Sequence[Post],
    standing: str,
    won: Tally | None,
    receivers: Sequence[str],
) -> Prompt:
    voters = ", ".join(won.voters) if won else "nobody"
    shares = "\n".join(
        f"- to_{i} and amount_{i}: "
        + ("somebody, or the pot of a community, and how much they get" if i == 1 else "another")
        for i in range(1, SHARES + 1)
    )
    user = f"""\
{_material(agent, title, posts, standing)}
You won the assembly, with the votes of {voters}. The {win.amount} of energy are in your hands. \
Whatever you do not give stays with you, but nobody can hold more than the maximum: the rest is \
lost. Pay your promises or break them, reward, buy, punish: everybody will see it and remember it.

Answer in JSON:
- thought: {THOUGHT}
{shares}
  Use {NOBODY} and 0 when you do not want to give more
- text: what you tell everybody as you divide it, consistent with the amounts. Length: \
{LENGTHS[Verbosity.SHORT].instruction}"""
    amount = {"type": "integer", "enum": list(range(win.amount + 1))}
    fields = {"thought": TEXT}
    for i in range(1, SHARES + 1):
        fields |= {f"to_{i}": one_of([NOBODY, *receivers]), f"amount_{i}": amount}
    max_tokens = LENGTHS[Verbosity.SHORT].max_tokens + THOUGHT_TOKENS + 120
    return agent_prompt(
        agent,
        user,
        max_tokens=max_tokens,
        json_schema=object_schema(**fields, text=TEXT),
    )


def parse_division(
    raw: str, author: str, win: Win, receivers: Sequence[str]
) -> tuple[dict[str, int], Writing]:
    """What each receiver gets, never more in all than what there is."""
    data, left = parse_object(raw), win.amount
    shares: dict[str, int] = {}
    for i in range(1, SHARES + 1):
        name, wanted = str(data.get(f"to_{i}")), data.get(f"amount_{i}")
        amount = min(wanted, left) if isinstance(wanted, int) else 0
        if name in receivers and amount > 0:
            shares[name] = shares.get(name, 0) + amount
            left -= amount
    return shares, parse_writing(raw, author)


def _material(agent: Agent, title: str, posts: Sequence[Post], standing: str) -> str:
    return f"{standing}\n\n---\n{transcript(agent, title, posts, POSTS_IN_CONTEXT)}\n\n---"
