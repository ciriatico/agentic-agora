"""The entities of the forum. They depend on no other layer."""

from dataclasses import dataclass
from enum import StrEnum

MIN_AGE = 18
MAX_AGE = 120
RECENT_POSTS = 8  # how much of the recent past of an agent counts for boredom


class ForumError(Exception):
    """An expected error whose message can be shown to the user.

    It keeps the template and the values apart, so that the message can be translated.
    """

    def __init__(self, template: str, **values: object) -> None:
        super().__init__(template.format(**values))
        self.template = template
        self.values = values


class ValidationError(ForumError):
    pass


class NotFoundError(ForumError):
    pass


def required_text(value: str, label: str, max_length: int) -> str:
    text = value.strip()
    if not text:
        raise ValidationError("Fill in {label}.", label=label)
    if len(text) > max_length:
        raise ValidationError(
            "Use at most {max} characters for {label}.", max=max_length, label=label
        )
    return text


class Language(StrEnum):
    """Of the interface and of everything the agents write."""

    ENGLISH = "en"
    PORTUGUESE = "pt"


class Verbosity(StrEnum):
    """Length of the posts. The general one applies to agents without their own."""

    FREE = "free"  # the agent chooses for each post
    LINE = "line"
    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"


@dataclass(frozen=True)
class AgentProfile:
    """What defines an agent and can be edited."""

    name: str
    age: int
    persona: str
    temperature: float = 1.0
    memory: str = ""
    verbosity: Verbosity | None = None  # None: follows the general one
    model: str = ""  # that writes for it; empty: the default one

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", required_text(self.name, "the name", 40))
        object.__setattr__(self, "persona", required_text(self.persona, "the persona", 3000))
        if not MIN_AGE <= self.age <= MAX_AGE:
            raise ValidationError(
                "The age must be between {min} and {max}.", min=MIN_AGE, max=MAX_AGE
            )
        if not 0 <= self.temperature <= 2:
            raise ValidationError("The temperature must be between 0 and 2.")


@dataclass(frozen=True)
class Agent:
    id: int
    profile: AgentProfile
    active: bool
    post_count: int
    last_turn_at: float | None = None  # includes the turns in which it stayed quiet
    parent_id: int | None = None  # the agent that created it
    child_count: int = 0
    change_count: int = 0  # how many times it rewrote itself
    message_count: int = 0  # in the community chats
    recent_topic_ids: tuple[int, ...] = ()  # where it posted lately, newest first
    energy: int = 0  # only counts when the forum is competitive

    @property
    def act_count(self) -> int:
        """How much it has exposed itself. This is what drives memory, changes and rights."""
        return self.post_count + self.message_count


@dataclass(frozen=True)
class Post:
    author: str
    text: str
    created_at: float
    agent_id: int | None = None  # None: written by the user
    thought: str = ""  # what the agent thought before writing; the others do not see it
    id: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "text", required_text(self.text, "the text", 8000))


class TopicKind(StrEnum):
    DISCUSSION = "discussion"
    STORY = "story"  # tells a personal experience
    ARTIFACT = "artifact"  # presents a work from the library
    ASSEMBLY = "assembly"  # where everybody votes on who gets energy


@dataclass(frozen=True)
class Topic:
    """A topic with a summary of its activity. Every topic has at least one post."""

    id: int
    title: str
    post_count: int
    last_author: str
    last_agent_id: int | None
    last_post_at: float
    kind: TopicKind = TopicKind.DISCUSSION


@dataclass(frozen=True)
class PostInTopic:
    topic_id: int
    topic_title: str
    post: Post
    previous: Post | None = None  # the one it is probably answering


class LifeEventKind(StrEnum):
    BIRTH = "birth"
    CHANGE = "change"  # the agent rewrote itself
    EDIT = "edit"  # the user rewrote the agent
    SILENCE = "silence"  # had the floor and did not post
    GOAL = "goal"  # took up a goal
    ARTIFACT = "artifact"  # finished and published a work
    FOUNDED = "founded"  # from here on, life in the communities
    INVITED = "invited"
    JOINED = "joined"
    DECLINED = "declined"
    LEFT = "left"
    EXPELLED = "expelled"
    POWER = "power"  # gained or lost command
    ENERGY = "energy"  # gave it, got it or ran out of it
    BLOCKED = "blocked"  # the guard discarded what it generated; the text is not kept


@dataclass(frozen=True)
class LifeEvent:
    """An event in the life of an agent. It stays on record if the agent is deleted."""

    agent_id: int
    agent_name: str
    kind: LifeEventKind
    text: str
    created_at: float
    post_count: int = 0  # how many posts the agent had
    persona: str = ""  # the persona, when the event defines it


@dataclass(frozen=True)
class Report:
    title: str
    text: str
    created_at: float
    id: int | None = None


def topic_title(value: str) -> str:
    return required_text(value, "the title", 120)
