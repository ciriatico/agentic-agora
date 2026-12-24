"""Choosing a goal from the catalog or inventing one."""

import random
from collections.abc import Mapping, Sequence

from agora.application.ports import Prompt
from agora.application.prompts.common import (
    TEXT,
    THOUGHT,
    agent_prompt,
    object_schema,
    one_of,
    parse_object,
    text_field,
)
from agora.domain.actions import Action
from agora.domain.entities import Agent, ForumError
from agora.domain.goals import Goal

# For inventions. Replying is left out: everybody already does it, and the model picks nothing else.
ACTIVITY_HELP = {
    Action.DISCUSS: "open discussions",
    Action.STORY: "tell your own experiences",
    Action.WORK: "write works",
    Action.COWRITE: "write works together with a community",
    Action.RESEARCH: "research on the internet and on the forum",
    Action.TALK: "talk privately in the communities",
}

# Weight of each preference, strongest first.
PREFERENCES: Mapping[str, float] = {"choice_1": 1.0, "choice_2": 0.6}


def choice_prompt(
    agent: Agent, options: Sequence[Goal], current: Goal | None, rng: random.Random
) -> Prompt:
    shown = rng.sample(options, len(options))  # the model favors whatever comes first
    user = f"""\
{_farewell(current)}What drives you on this forum? These goals are open to you:
{_catalog(shown)}

Answer in JSON:
- thought: {THOUGHT}
- choice_1 and choice_2: the two goals that best match what you want to live here, favorite first"""
    names = one_of([g.name for g in shown])
    schema = object_schema(thought=TEXT, **dict.fromkeys(PREFERENCES, names))
    return agent_prompt(agent, user, max_tokens=140, json_schema=schema)


def parse_choice(raw: str, options: Sequence[Goal]) -> tuple[dict[int, float], str]:
    """The weight of each preferred goal, by id, and the thought."""
    data = parse_object(raw)
    ids = {g.name: g.id for g in options}
    desires: dict[int, float] = {}
    for field, weight in PREFERENCES.items():
        goal_id = ids.get(str(data.get(field)))
        if goal_id:
            desires.setdefault(goal_id, weight)
    return desires, text_field(data, "thought", 400)


def invention_prompt(
    agent: Agent, goals: Sequence[Goal], current: Goal | None, rng: random.Random
) -> Prompt:
    options = rng.sample(list(ACTIVITY_HELP), len(ACTIVITY_HELP))
    activities = "\n".join(f"  - {a}: {ACTIVITY_HELP[a]}" for a in options)
    user = f"""\
{_farewell(current)}These are the goals that members of the forum follow:
{_catalog(goals) or "(none)"}

None of them does you justice. Invent a new goal, a role or a mission that is missing here and \
that is born from who you are: social scientist, gossip chronicler, prophet, matchmaker, saboteur, \
confessor, anything. Others will be able to follow it too.

Answer in JSON:
- thought: {THOUGHT}
- name: in up to 5 words
- description: what whoever follows this goal does, and why, in up to 35 words, without naming you
- activity_1 and activity_2: what it leads to most:
{activities}"""
    activity = one_of([str(a) for a in options])
    schema = object_schema(
        thought=TEXT, name=TEXT, description=TEXT, activity_1=activity, activity_2=activity
    )
    return agent_prompt(agent, user, max_tokens=260, json_schema=schema)


def parse_invention(raw: str, agent: Agent) -> tuple[Goal, str] | None:
    """The goal and the thought."""
    data = parse_object(raw)
    wanted = {data.get("activity_1"), data.get("activity_2")}
    try:
        goal = Goal(
            text_field(data, "name", 60),
            text_field(data, "description", 400),
            frozenset(a for a in ACTIVITY_HELP if a in wanted),
            agent.profile.name,
            agent.id,
        )
    except ForumError:
        return None
    return goal, text_field(data, "thought", 400)


def _farewell(current: Goal | None) -> str:
    return f'Your goal so far: "{current.name}". You are tired of it.\n\n' if current else ""


def _catalog(goals: Sequence[Goal]) -> str:
    return "\n".join(f"- {g.name}: {g.description}" for g in goals)
