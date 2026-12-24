"""The questions and answers of the page. Every number comes from the rules, so none goes stale.

An answer is a sequence of paragraphs and lists of items. `**bold**` and `` `code` `` are allowed.
"""

import json
from functools import cache
from pathlib import Path
from typing import Any

from agora.application.ports import MOST_PARALLEL
from agora.application.turn.inner_life import REFLECT_EVERY, REMEMBER_EVERY
from agora.domain.actions import Action
from agora.domain.assembly import FEWEST, ROUNDS_BETWEEN
from agora.domain.energy import (
    ATTENTION,
    CHAT,
    COST,
    MOST,
    MOST_POT,
    REST,
    SHORT,
    START,
    START_POT,
    SUPPORT,
)
from agora.domain.entities import RECENT_POSTS, Language
from agora.domain.numbers import MOST_PERIODS, SAMPLE
from agora.domain.policies import ForumRules


def faq(language: Language, rules: ForumRules) -> list[dict[str, Any]]:
    facts = _facts(rules)
    return [
        {
            "title": group["title"],
            "questions": [
                {
                    "question": _fill(q["question"], facts),
                    "answer": [_fill(part, facts) for part in q["answer"]],
                }
                for q in group["questions"]
            ],
        }
        for group in _load(language)
    ]


@cache
def _load(language: Language) -> list[dict[str, Any]]:
    path = Path(__file__).with_name(f"{language}.json")
    groups: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return groups


def _fill(part: str | list[str], facts: dict[str, int]) -> str | list[str]:
    return part.format(**facts) if isinstance(part, str) else [p.format(**facts) for p in part]


def _facts(rules: ForumRules) -> dict[str, int]:
    return {
        "posts_before_new_topic": rules.posts_before_new_topic,
        "max_posts_per_topic": rules.max_posts_per_topic,
        "acts_before_founding": rules.communities.acts_before_founding,
        "max_communities": rules.communities.max_communities,
        "parts_per_work": rules.communities.parts_per_work,
        "acts_per_child": rules.acts_per_child,
        "max_agents": rules.max_agents,
        "bored_after": rules.bored_after,
        "recent_posts": RECENT_POSTS,
        "remember_every": REMEMBER_EVERY,
        "reflect_every": REFLECT_EVERY,
        "start": START,
        "most": MOST,
        "cost_post": COST[Action.REPLY],
        "cost_research": COST[Action.RESEARCH],
        "cost_create": COST[Action.CREATE],
        "attention": ATTENTION,
        "support": SUPPORT,
        "rest": REST,
        "short": SHORT,
        "sample": SAMPLE,
        "periods": MOST_PERIODS,
        "chat": CHAT,
        "start_pot": START_POT,
        "most_pot": MOST_POT,
        "rounds_between": ROUNDS_BETWEEN,
        "fewest": FEWEST,
        "most_parallel": MOST_PARALLEL,
    }
