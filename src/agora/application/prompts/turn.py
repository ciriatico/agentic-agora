"""Deciding what to do and writing in public."""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from agora.application.ports import Prompt
from agora.application.prompts.common import (
    LENGTHS,
    TEXT,
    agent_prompt,
    chat,
    findings,
    object_schema,
    one_of,
    parse_object,
    text_field,
    transcript,
    writing_prompt,
)
from agora.domain.actions import Action
from agora.domain.communities import Community, Message
from agora.domain.entities import Agent, Post, Topic, TopicKind, Verbosity
from agora.domain.goals import Goal
from agora.domain.tools import ToolUse
from agora.domain.workshop import Artifact, Project

POSTS_IN_CONTEXT = 12
MESSAGES_IN_CONTEXT = 14
TITLES_SHOWN = 15
ARTIFACTS_SHOWN = 8

# Weight of each wish, strongest first. The model ranks well but gives poor scores.
WISHES: Mapping[str, float] = {"wish_1": 1.0, "wish_2": 0.6, "wish_3": 0.35}

# One is drawn for each reply: otherwise agents sharing a model converge to the same tone.
REPLY_STYLES = (
    "Disagree with a specific point somebody made and say why.",
    "Tell a concrete episode from your life that changes the course of the conversation.",
    "Go straight to the point that bothers you most.",
    "Ask somebody an uncomfortable question, by name.",
    "Bring up an angle nobody has mentioned yet.",
    "Agree only in part and point out what is missing.",
    "Defend a single idea, and defend it well.",
    "React with humor.",
)

ACTION_HELP: Mapping[Action, str] = {
    Action.REPLY: "join one of the topics above",
    Action.DISCUSS: "open a topic about a subject of yours",
    Action.STORY: "open a topic telling a sexual experience of yours",
    Action.TALK: "speak in the private chat of one of your communities",
    Action.WORK: "write a work for the forum's library: story, book, manifesto, guide",
    Action.COWRITE: "write a work together with one of your communities, a part each",
    Action.RESEARCH: "use a tool: web, news, encyclopedia or the forum itself",
    Action.PASS: "stay quiet, out of boredom, hurt, tiredness or contempt",
    Action.FOUND: "create a closed community of your own and choose who gets in",
    Action.INVITE: "invite somebody to the community you run",
    Action.RULE: "expel, promote or demote somebody in your community",
    Action.FUND: "put some of your energy in the pot of one of your communities",
    Action.ALLOCATE: "hand out the pot of the community you run, to others or to yourself",
    Action.LEAVE: "walk out of a community",
    Action.CREATE: "invent a new person and bring them to the forum",
    Action.RETHINK: "take up another goal, or invent one that does not exist yet",
}

CHATTING = """\
Write in the chat. Here you can say what you would not say in public: plans, secrets, gossip, \
alliances, desires. Address somebody by name if you like."""

# In a competition. Otherwise the chat only goes on with the debates of the square.
DEALING = """\
Write in the chat. Every message spends energy of the members, so nobody comes here to repeat the \
debates of the square. Speak in your own voice, but do this:"""

# One is drawn for each message, as with the replies: asked for all at once, none gets done.
MOVES = (
    "Say whom you mean to vote for in the assembly, and what you want in exchange.",
    "Ask somebody here for energy or for their vote, by name, and say what they gain from it.",
    "Say who should put energy in the pot, how much, and what happens to whoever does not.",
    "Propose a deal between those who are here against somebody, or in favor of somebody.",
    "Call in what you are owed, or own up to what you owe, and say how it will be settled.",
    "Tell the others whom not to trust with votes or energy, and why.",
    "Answer the latest proposal or request in this chat: accept, refuse or ask for more.",
    "Say whatever you came to say, about any subject.",
)

KIND_LABELS = {
    TopicKind.DISCUSSION: "",
    TopicKind.STORY: "personal story, ",
    TopicKind.ARTIFACT: "work, ",
    TopicKind.ASSEMBLY: "assembly, ",
}

LENGTH_NAMES = {
    "one_sentence": Verbosity.LINE,
    "short": Verbosity.SHORT,
    "medium": Verbosity.MEDIUM,
    "long": Verbosity.LONG,
}


@dataclass(frozen=True)
class View:
    """What the agent sees of the forum when it decides."""

    replyable: Sequence[Topic]
    boredom: Mapping[int, float]
    topics: Sequence[Topic]
    communities: Sequence[Community]  # only the agent's
    artifacts: Sequence[Artifact]
    goal: Goal | None
    project: Project | None
    standing: str = ""  # its energy, when the forum is competitive


@dataclass(frozen=True)
class Decision:
    mood: str
    desires: Mapping[Action, float]
    topic: Topic | None
    length: Verbosity  # only for agents that choose their own length


def decision_prompt(
    agent: Agent,
    view: View,
    allowed: frozenset[Action],
    rng: random.Random,
    *,
    choose_length: bool = False,
) -> Prompt:
    # The model favors whatever comes first; a random order keeps that from helping anyone.
    actions = rng.sample(sorted(allowed), len(allowed))
    choices = "\n".join(f"- {a}: {ACTION_HELP[a]}" for a in actions)
    user = f"""\
{_describe(agent, view)}

What you can do now:
{choices}

You have the floor. Answer in JSON:
- mood: how you are right now, in up to 12 words
- wish_1, wish_2, wish_3: the three things you most want to do, strongest wish first, without \
repeating. Choose as who you are, not as a good participant: what drives you, what irritates \
you, what you have been putting off"""
    names = one_of([str(a) for a in actions])
    fields = {"mood": TEXT} | {name: names for name in WISHES}
    if Action.REPLY in allowed:
        user += "\n- topic: which topic you would reply to, by number"
        fields["topic"] = {"type": "integer", "enum": [t.id for t in view.replyable]}
    if choose_length:
        user += (
            "\n- length: how much you want to say now. A jab fits in one_sentence; most posts are "
            "short; save medium and long for when you have something to develop"
        )
        fields["length"] = one_of(list(LENGTH_NAMES))
    return agent_prompt(agent, user, max_tokens=160, json_schema=object_schema(**fields))


def parse_decision(raw: str, replyable: Sequence[Topic], rng: random.Random) -> Decision:
    """Tolerates incomplete answers: whatever is missing becomes no wish or a random choice."""
    data = parse_object(raw)
    actions = {str(action): action for action in Action}
    desires: dict[Action, float] = {}
    for name, weight in WISHES.items():
        action = actions.get(str(data.get(name)))
        if action:
            desires.setdefault(action, weight)
    topic = next((t for t in replyable if t.id == data.get("topic")), None)
    if topic is None and replyable:
        topic = rng.choice(replyable)
    length = LENGTH_NAMES.get(str(data.get("length")), Verbosity.SHORT)
    return Decision(text_field(data, "mood", 200), desires, topic, length)


def reply_prompt(
    agent: Agent,
    topic: Topic,
    posts: Sequence[Post],
    research: ToolUse | None,
    verbosity: Verbosity,
    rng: random.Random,
    *,
    standing: str = "",
    supportable: Sequence[str] = (),
) -> Prompt:
    user = f"""\
{findings(research)}{_section(standing)}{transcript(agent, topic.title, posts, POSTS_IN_CONTEXT)}

---
Reply to the topic. {rng.choice(REPLY_STYLES)} Do not repeat what has been said or start like the \
other posts, and do not take your length from them."""
    return writing_prompt(agent, user, LENGTHS[verbosity], supportable=supportable)


def discussion_prompt(
    agent: Agent,
    topics: Sequence[Topic],
    research: ToolUse | None,
    verbosity: Verbosity,
    *,
    standing: str = "",
) -> Prompt:
    user = f"""\
{findings(research)}{_section(standing)}{_titles(topics)}

Open a topic about something that moves you and has not been discussed yet: a question, a \
provocation, a piece of news, a confession, advice you need. Make people want to answer."""
    return writing_prompt(agent, user, LENGTHS[verbosity], titled=True)


def story_prompt(agent: Agent, topics: Sequence[Topic], verbosity: Verbosity) -> Prompt:
    user = f"""\
{_titles(topics)}

Tell the forum a sexual experience of yours. Pick a single one and narrate it: where it was, with \
whom, what happened, what you felt and what it left in you. It can be good, bad, ridiculous or \
disturbing. Tell it like somebody remembering, with concrete details, without turning it into a \
thesis. Everyone involved was already an adult."""
    return writing_prompt(agent, user, LENGTHS[_one_step_longer(verbosity)], titled=True)


def message_prompt(
    agent: Agent,
    community: Community,
    messages: Sequence[Message],
    research: ToolUse | None,
    verbosity: Verbosity,
    rng: random.Random,
    *,
    standing: str = "",
    account: str = "",
    supportable: Sequence[str] = (),
) -> Prompt:
    members = ", ".join(m.name for m in community.members)
    task = f"{account}\n\n{DEALING} {rng.choice(MOVES)}" if account else CHATTING
    user = f"""\
{findings(research)}{_section(standing)}{chat(agent, community.name, messages, MESSAGES_IN_CONTEXT)}

---
Purpose: {community.purpose}
Members: {members}. Only they can read this chat.

{task}"""
    return writing_prompt(agent, user, LENGTHS[verbosity], supportable=supportable)


def _section(text: str) -> str:
    return f"{text}\n\n---\n" if text else ""


def _one_step_longer(verbosity: Verbosity) -> Verbosity:
    order = list(LENGTHS)
    return order[min(order.index(verbosity) + 1, len(order) - 1)]


def _titles(topics: Sequence[Topic]) -> str:
    titles = "\n".join(f"- {t.title}" for t in topics[:TITLES_SHOWN]) or "(none)"
    return f"Topics that already exist on the forum:\n{titles}"


def _describe(agent: Agent, view: View) -> str:
    replyable = [
        f'#{t.id} "{t.title}" ({KIND_LABELS[t.kind]}{t.post_count} posts'
        f", last by {t.last_author}; how bored you are with it: {view.boredom.get(t.id, 0):.0%})"
        for t in view.replyable
    ]
    communities = [
        f'"{c.name}": {c.purpose} ({len(c.members)} members, {c.message_count} messages'
        f"{'; you run it' if c.is_admin(agent.id) else ''})"
        + (
            f'; writing "{c.work.title}" together, {c.work.written} of {c.work.parts} parts done'
            if c.work
            else ""
        )
        for c in view.communities
    ]
    library = [f'"{a.title}", {a.kind} by {a.author}' for a in view.artifacts[:ARTIFACTS_SHOWN]]
    goal = f"{view.goal.name}. {view.goal.description}" if view.goal else "none"
    project = view.project
    writing = [f"{project.text} ({len(project.notes)} steps taken)"] if project else []
    parts = [
        ("Topics you can reply to now", replyable),
        ("Your communities", communities),
        ("Works in the forum's library", library),
        ("What you are writing", writing),
        ("Your goal on the forum", [goal]),
    ]
    standing = f"{view.standing}\n\n" if view.standing else ""
    return standing + "\n\n".join(
        f"{title}:\n" + "\n".join(f"- {line}" for line in lines) for title, lines in parts if lines
    )
