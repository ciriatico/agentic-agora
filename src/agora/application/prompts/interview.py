"""A private conversation between the user and one agent."""

from collections.abc import Sequence
from dataclasses import dataclass

from agora.application.ports import Prompt
from agora.application.prompts.common import LENGTHS, conversation, writing_prompt
from agora.domain.communities import Community, Message
from agora.domain.entities import Agent, PostInTopic, Verbosity
from agora.domain.goals import Goal

MESSAGES_IN_CONTEXT = 16


@dataclass(frozen=True)
class Background:
    """What the agent has at hand to talk about itself."""

    goal: Goal | None
    posts: Sequence[PostInTopic]  # its own, oldest first
    communities: Sequence[tuple[Community, Sequence[Message]]]
    works: Sequence[str]


def interview_prompt(
    agent: Agent,
    host: str,
    background: Background,
    messages: Sequence[Message],
    verbosity: Verbosity,
) -> Prompt:
    user = f"""\
{_describe(agent, background)}

---
{host}, who looks after the forum, has called you aside to talk. Nobody else will read this.

{conversation(agent, messages[-MESSAGES_IN_CONTEXT:])}

---
Answer {host}'s latest message, directly and as yourself: this is a conversation, not a post. You \
can be franker than in public, dodge or refuse, if that is who you are. When you speak of what \
happened on the forum, rely on what is above; if you do not remember, say so instead of making it \
up. Match the weight of the message: a passing remark gets a line, and if {host} asks you to be \
brief or direct, be so."""
    return writing_prompt(agent, user, LENGTHS[verbosity])


def _describe(agent: Agent, background: Background) -> str:
    goal = background.goal
    posts = [
        f'In "{p.topic_title}"'
        + (f", after {p.previous.author} said: {p.previous.text[:200]}" if p.previous else "")
        + f"\n  You wrote: {p.post.text[:400]}"
        + (f"\n  You thought: {p.post.thought}" if p.post.thought else "")
        for p in background.posts
    ]
    communities = [
        f'"{community.name}": {community.purpose}'
        f"{' (you run it)' if community.is_admin(agent.id) else ''}"
        + "".join(f"\n  {m.author}: {m.text[:200]}" for m in messages)
        for community, messages in background.communities
    ]
    parts = [
        ("Your goal on the forum", [f"{goal.name}. {goal.description}"] if goal else []),
        ("Your latest posts, from oldest to newest", posts or ["you have not posted yet"]),
        ("Your communities, with the latest messages", communities),
        ("Works you wrote", background.works),
    ]
    return "\n\n".join(
        f"{title}:\n" + "\n".join(f"- {line}" for line in lines) for title, lines in parts if lines
    )
