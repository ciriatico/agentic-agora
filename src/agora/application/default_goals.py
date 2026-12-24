"""The goals the forum starts with."""

from dataclasses import replace

from agora.application.translation import translate
from agora.domain.actions import Action
from agora.domain.entities import Language
from agora.domain.goals import Goal

DEFAULT_GOALS = (
    Goal(
        "Think about sex",
        "Create and feed theoretical discussions: morals, desire, power, religion, technique. "
        "Defend theses, find contradictions and force others to think.",
        frozenset({Action.DISCUSS, Action.REPLY}),
    ),
    Goal(
        "Tell one's own life",
        "Narrate personal experiences, in detail and without shame, and draw out other people's "
        "stories.",
        frozenset({Action.STORY, Action.REPLY}),
    ),
    Goal(
        "Write works",
        "Write stories, books in chapters, letters, manifestos and guides for the forum's library.",
        frozenset({Action.WORK, Action.COWRITE, Action.RESEARCH}),
    ),
)


def default_goals(language: Language) -> list[Goal]:
    return [
        replace(
            goal,
            name=translate(language, goal.name),
            description=translate(language, goal.description),
        )
        for goal in DEFAULT_GOALS
    ]
