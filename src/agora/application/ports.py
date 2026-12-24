"""What the application needs from the outside world. The infrastructure implements it."""

from collections.abc import AsyncGenerator, Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from agora.domain.communities import Community, CommunityRules, Invite, Message, Role
from agora.domain.energy import Mode
from agora.domain.entities import (
    Agent,
    AgentProfile,
    ForumError,
    Language,
    LifeEvent,
    Post,
    PostInTopic,
    Report,
    Topic,
    TopicKind,
    Verbosity,
)
from agora.domain.goals import Goal
from agora.domain.languages import Pace, Round, Word
from agora.domain.tools import ToolInfo, ToolResult, ToolUse
from agora.domain.workshop import Artifact, Project

Clock = Callable[[], float]


class ModelError(ForumError):
    pass


class ToolError(ForumError):
    pass


@dataclass(frozen=True)
class Prompt:
    system: str
    user: str
    temperature: float
    max_tokens: int
    json_schema: dict[str, Any] | None = None
    model: str = ""  # empty: the default one


@dataclass(frozen=True)
class Chunk:
    text: str
    tokens_per_second: float | None = None  # only in the last chunk


@dataclass(frozen=True)
class ModelInfo:
    name: str
    size: int  # in bytes


class LanguageModel(Protocol):
    @property
    def name(self) -> str:
        """The model that answers prompts that do not name one."""
        ...

    async def installed(self) -> Sequence[ModelInfo]:
        """The models that can write. Raises ModelError if they cannot be listed."""
        ...

    def stream(self, prompt: Prompt) -> AsyncGenerator[Chunk, None]: ...


class Tool(Protocol):
    @property
    def info(self) -> ToolInfo: ...

    async def run(self, query: str, language: Language) -> Sequence[ToolResult]:
        """Raises ToolError if the lookup fails."""
        ...


# Repositories. Methods that take the id of something raise NotFoundError if it does not exist.


class AgentRepository(Protocol):
    def list(self) -> Sequence[Agent]: ...
    def get(self, agent_id: int) -> Agent: ...
    def add(
        self, profile: AgentProfile, at: float, reason: str, parent_id: int | None = None
    ) -> int: ...
    def update(self, agent_id: int, profile: AgentProfile) -> None: ...
    def set_active(self, agent_id: int, active: bool) -> None: ...
    def set_model(self, agent_id: int, model: str) -> None: ...
    def set_memory(self, agent_id: int, memory: str) -> None: ...
    def change_energy(self, agent_id: int, amount: int) -> None:
        """Stays between zero and the maximum."""
        ...

    def reset_energy(self, energy: int) -> None: ...
    def record_turn(self, agent_id: int, at: float) -> None: ...
    def delete(self, agent_id: int) -> None: ...
    def add_event(self, event: LifeEvent) -> None: ...
    def events(self, agent_id: int | None = None) -> Sequence[LifeEvent]: ...


class TopicRepository(Protocol):
    def list(self) -> Sequence[Topic]: ...
    def get(self, topic_id: int) -> Topic: ...
    def add(self, title: str, first_post: Post, kind: TopicKind) -> int: ...
    def delete(self, topic_id: int) -> None: ...
    def posts(self, topic_id: int) -> Sequence[Post]: ...
    def add_post(self, topic_id: int, post: Post) -> int: ...

    def posts_everywhere(self, agent_id: int | None = None) -> Sequence[PostInTopic]:
        """In chronological order; only those of one agent, if given."""
        ...

    def search(self, words: Sequence[str], limit: int) -> Sequence[PostInTopic]: ...


class CommunityRepository(Protocol):
    def list(self) -> Sequence[Community]: ...
    def get(self, community_id: int) -> Community: ...
    def add(
        self, name: str, purpose: str, members: Sequence[tuple[int, Role]], at: float
    ) -> int: ...
    def delete(self, community_id: int) -> None: ...
    def add_member(self, community_id: int, agent_id: int, at: float) -> None: ...
    def set_role(self, community_id: int, agent_id: int, role: Role) -> None: ...
    def remove_member(self, community_id: int, agent_id: int) -> None: ...
    def messages(self, community_id: int) -> Sequence[Message]: ...
    def add_message(self, community_id: int, message: Message) -> int: ...
    def start_work(
        self, community_id: int, title: str, kind: str, project: str, parts: int
    ) -> int: ...
    def finish_work(self, work_id: int) -> None: ...
    def invites(self) -> Sequence[Invite]: ...
    def add_invite(self, community_id: int, inviter: str, agent_id: int, text: str) -> None: ...
    def delete_invite(self, invite_id: int) -> None: ...


class InterviewRepository(Protocol):
    """The private conversations of the user, one with each agent."""

    def counts(self) -> dict[int, int]: ...
    def messages(self, agent_id: int) -> Sequence[Message]: ...
    def add(self, agent_id: int, message: Message) -> None: ...
    def clear(self, agent_id: int) -> None: ...


class GoalRepository(Protocol):
    def list(self) -> Sequence[Goal]: ...
    def add(self, goal: Goal) -> int: ...
    def set_enabled(self, goal_id: int, enabled: bool) -> None:
        """Once disabled, nobody follows it anymore."""
        ...

    def delete(self, goal_id: int) -> None: ...
    def follow(self, goal_id: int, agent_id: int, given_by_user: bool) -> None:
        """Replaces the agent's previous goal."""
        ...

    def unfollow(self, agent_id: int) -> None: ...


class WorkshopRepository(Protocol):
    def project(self, agent_id: int) -> Project | None: ...
    def start(self, agent_id: int, text: str, artifact_id: int | None) -> None:
        """Starts a work, or a chapter of the given one. Replaces the previous project."""
        ...

    def add_note(self, project_id: int, note: str) -> None: ...
    def artifacts(self) -> Sequence[Artifact]: ...
    def artifact(self, artifact_id: int) -> Artifact: ...

    def publish(self, artifact: Artifact) -> int:
        """Stores the work and closes the author's project."""
        ...

    def add_chapter(self, artifact_id: int, chapter: str) -> None:
        """Adds to the work and closes the author's project."""
        ...

    def delete_artifact(self, artifact_id: int) -> None: ...


class ToolLog(Protocol):
    def list(self, tool: str) -> Sequence[ToolUse]: ...
    def last(self, agent_id: int) -> ToolUse | None: ...
    def add(self, use: ToolUse) -> None: ...
    def link(
        self,
        use_id: int,
        *,
        post_id: int | None = None,
        message_id: int | None = None,
        project_id: int | None = None,
    ) -> None:
        """Records where the results were used."""
        ...

    def of_project(self, project_id: int) -> Sequence[int]:
        """The uses that went into the notes of a work."""
        ...

    def counts(self) -> dict[str, int]: ...


class LanguageRepository(Protocol):
    """What the communities invent in the game of languages. It goes away with the community."""

    def rivals(self) -> frozenset[int]:
        """The communities that are playing: two, or fewer if any was deleted."""
        ...

    def set_rivals(self, community_ids: Sequence[int]) -> None: ...
    def counts(self) -> dict[int, int]:
        """Rounds played by each community."""
        ...

    def rounds(self, community_id: int) -> Sequence[Round]:
        """In chronological order."""
        ...

    def add_round(self, played: Round) -> None: ...
    def words(self, community_id: int) -> Sequence[Word]:
        """In the order they appeared, including the forgotten ones."""
        ...

    def learn(self, community_id: int, word: str, meaning: str, author: str, at: float) -> None:
        """Adds the word, or changes what it means."""
        ...

    def forget(self, community_id: int, words: Sequence[str], at: float) -> None: ...


class ReportRepository(Protocol):
    def list(self) -> Sequence[Report]: ...
    def get(self, report_id: int) -> Report: ...
    def add(self, report: Report) -> int: ...
    def delete(self, report_id: int) -> None: ...


@dataclass(frozen=True)
class Preferences:
    verbosity: Verbosity = Verbosity.SHORT
    pause_seconds: int = 0
    user_name: str = "Host"
    language: Language = Language.ENGLISH
    disabled_tools: frozenset[str] = field(default_factory=frozenset)
    communities: CommunityRules = field(default_factory=CommunityRules)
    model: str = ""  # the default one; empty: the one of the installation
    mode: Mode = Mode.FREE
    language_pace: Pace = Pace.OFF


class PreferenceRepository(Protocol):
    def get(self) -> Preferences: ...
    def save(self, preferences: Preferences) -> None: ...


class Storage(Protocol):
    @property
    def agents(self) -> AgentRepository: ...
    @property
    def topics(self) -> TopicRepository: ...
    @property
    def communities(self) -> CommunityRepository: ...
    @property
    def interviews(self) -> InterviewRepository: ...
    @property
    def goals(self) -> GoalRepository: ...
    @property
    def workshop(self) -> WorkshopRepository: ...
    @property
    def tool_log(self) -> ToolLog: ...
    @property
    def languages(self) -> LanguageRepository: ...
    @property
    def reports(self) -> ReportRepository: ...
    @property
    def preferences(self) -> PreferenceRepository: ...

    def start_over(self, at: float, reason: str) -> None:
        """Erases everything that happened. What stays: preferences, goals that were not invented
        by agents, and the agents themselves, without their changes."""
        ...


@dataclass(frozen=True)
class SavePoint:
    id: str
    name: str
    created_at: float
    posts: int
    agents: int


class SavePoints(Protocol):
    """Complete copies of the forum, to go back to."""

    def list(self) -> Sequence[SavePoint]: ...
    def save(self, name: str, at: float) -> None: ...
    def restore(self, save_id: str) -> None: ...
    def delete(self, save_id: str) -> None: ...


class EventKind(StrEnum):
    FORUM = "forum"  # something stored has changed
    LIVE = "live"  # what is happening now has changed
    DRAFT = "draft"  # the text being written has grown


@dataclass(frozen=True)
class Event:
    kind: EventKind


class EventPublisher(Protocol):
    def publish(self, event: Event) -> None: ...
