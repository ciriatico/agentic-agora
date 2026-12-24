"""Shape of the data that goes in and out of the API."""

from dataclasses import asdict
from typing import Any

from pydantic import BaseModel, Field

from agora.application.live import LiveStatus
from agora.application.service import LanguageView, Snapshot
from agora.application.study_forum import Subject
from agora.domain.actions import Action
from agora.domain.communities import CommunityRules, Frequency, Role
from agora.domain.energy import MOST, Mode
from agora.domain.entities import Agent, AgentProfile, Language, Report, Verbosity
from agora.domain.languages import GENERATION, MESSAGE_LENGTH, OPTIONS, Pace
from agora.domain.workshop import Artifact


class AgentIn(BaseModel):
    name: str
    age: int
    persona: str
    temperature: float = 1.0
    memory: str = Field("", max_length=4000)
    verbosity: Verbosity | None = None
    model: str = Field("", max_length=300)

    def to_profile(self) -> AgentProfile:
        return AgentProfile(**self.model_dump())


class ModelIn(BaseModel):
    model: str = Field(max_length=300)  # empty: the default one


class ActiveIn(BaseModel):
    active: bool


class EnabledIn(BaseModel):
    enabled: bool


class GoalIn(BaseModel):
    name: str
    description: str
    favors: frozenset[Action]


class AssignIn(BaseModel):
    goal_id: int | None


class SaveIn(BaseModel):
    name: str


class TopicIn(BaseModel):
    title: str
    text: str


class PostIn(BaseModel):
    text: str


class EngineIn(BaseModel):
    running: bool


class CommunityIn(BaseModel):
    name: str
    purpose: str
    members: dict[int, Role]  # by the id of the agent


class CommunityRulesIn(BaseModel):
    founding: Frequency
    acts_before_founding: int = Field(ge=0, le=100)
    max_communities: int = Field(ge=0, le=50)
    communities_per_agent: int = Field(ge=1, le=50)
    max_members: int = Field(ge=2, le=50)
    parts_per_work: int = Field(ge=2, le=20)

    def to_rules(self) -> CommunityRules:
        return CommunityRules(**self.model_dump())


class PreferencesIn(BaseModel):
    """Only changes what is given."""

    user_name: str | None = None
    language: Language | None = None
    verbosity: Verbosity | None = None
    pause_seconds: int | None = Field(None, ge=0, le=600)
    communities: CommunityRulesIn | None = None
    model: str | None = Field(None, min_length=1, max_length=300)
    mode: Mode | None = None


class RivalryIn(BaseModel):
    pace: Pace
    communities: list[int] = Field(default_factory=list, max_length=2)


class StudyIn(BaseModel):
    subject: Subject
    subject_id: int | None = None
    until_post: int | None = Field(None, ge=1)
    question: str = Field("", max_length=500)


class CreatedOut(BaseModel):
    id: int


def live_out(live: LiveStatus) -> dict[str, Any]:
    return asdict(live)


def agent_out(agent: Agent, boredom: float, interview_count: int) -> dict[str, Any]:
    data = asdict(agent)
    del data["recent_topic_ids"]
    return {**data.pop("profile"), **data, "boredom": boredom, "interview_count": interview_count}


def snapshot_out(snapshot: Snapshot) -> dict[str, Any]:
    preferences = snapshot.preferences
    rivals = [c for c in snapshot.communities if c.id in snapshot.rivals]
    return {
        "live": live_out(snapshot.live),
        "agents": [
            agent_out(a, snapshot.boredom[a.id], snapshot.interviews.get(a.id, 0))
            for a in snapshot.agents
        ],
        "topics": [asdict(t) for t in snapshot.topics],
        "goals": [{**asdict(g), "favors": sorted(g.favors)} for g in snapshot.goals],
        "communities": [asdict(c) for c in snapshot.communities],
        "invites": [asdict(i) for i in snapshot.invites],
        # Long texts only come when somebody opens them.
        "artifacts": [_without_text(a) for a in snapshot.artifacts],
        "reports": [_without_text(r) for r in snapshot.reports],
        "tools": [
            {
                **asdict(tool),
                "enabled": tool.name not in preferences.disabled_tools,
                "uses": snapshot.tool_uses.get(tool.name, 0),
            }
            for tool in snapshot.tools
        ],
        "verbosity": preferences.verbosity,
        "pause_seconds": preferences.pause_seconds,
        "user_name": preferences.user_name,
        "language": preferences.language,
        "community_rules": asdict(preferences.communities),
        "model": snapshot.model,
        "mode": preferences.mode,
        "max_energy": MOST,
        "language_pace": preferences.language_pace,
        "rivals": sorted(snapshot.rivals),
        "languages": [
            {
                "id": c.id,
                "name": c.name,
                "rounds": snapshot.code_rounds.get(c.id, 0),
                "playing": c.id in snapshot.rivals and preferences.language_pace is not Pace.OFF,
                "rival": next((r.name for r in rivals if r.id != c.id), ""),
            }
            for c in snapshot.communities
            if c.id in snapshot.rivals or c.id in snapshot.code_rounds
        ],
    }


def language_out(language: LanguageView) -> dict[str, Any]:
    return {
        "message_length": MESSAGE_LENGTH,
        "generation_rounds": GENERATION,
        "chance": 1 / OPTIONS,
        "words": [{**asdict(w.word), **_except(asdict(w), "word")} for w in language.words],
        "generations": [asdict(g) for g in language.generations],
        "rounds": [
            {
                **_except(asdict(r.round), "scene", "guess", "stolen_guess"),
                "scene": r.scene,
                "guess": r.guess,
                "stolen_guess": r.stolen_guess,
                "understood": r.round.understood,
                "cracked": r.round.cracked,
            }
            for r in language.rounds
        ],
    }


def _except(data: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {key: value for key, value in data.items() if key not in keys}


def _without_text(item: Artifact | Report) -> dict[str, Any]:
    data = asdict(item)
    del data["text"]
    return data
