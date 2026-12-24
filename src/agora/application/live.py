"""What is happening on the forum right now."""

from dataclasses import dataclass, field
from enum import StrEnum

from agora.application.ports import Clock, Event, EventKind, EventPublisher


class Phase(StrEnum):
    READING = "reading"
    WRITING = "writing"
    RESEARCHING = "researching"
    WORKING = "working"  # on a work
    CHOOSING = "choosing"  # a goal
    ORGANIZING = "organizing"  # dealing with communities
    REMEMBERING = "remembering"
    REFLECTING = "reflecting"  # rewriting itself
    CREATING = "creating"  # inventing another agent
    STUDYING = "studying"  # the anthropologist reading and taking notes


class Place(StrEnum):
    """Where the text being written will appear."""

    TOPIC = "topic"
    COMMUNITY = "community"
    ARTIFACT = "artifact"
    REPORT = "report"
    INTERVIEW = "interview"  # the id is the agent's


@dataclass(frozen=True)
class Draw:
    """What an agent wished for, strongest first, and what came out."""

    agent_id: int
    wishes: list[str]
    drawn: str


@dataclass
class LiveStatus:
    running: bool = False
    queue: list[int] = field(default_factory=list)  # agents the user asked to speak
    agent_id: int | None = None
    phase: Phase | None = None
    phase_started_at: float = 0
    place: Place | None = None  # only while WRITING
    place_id: int | None = None  # None: does not exist yet
    title: str = ""
    thought: str = ""
    draft: str = ""
    pending_interviews: list[int] = field(default_factory=list)  # agents the user questioned
    study_title: str = ""  # set when the anthropologist is at work
    study_progress: str = ""
    pending_studies: list[str] = field(default_factory=list)
    draw: Draw | None = None  # the latest one, kept until the next
    error: str = ""
    tokens_per_second: float | None = None


class LiveBoard:
    """Owner of LiveStatus: every change goes through here and is announced."""

    def __init__(self, publisher: EventPublisher, clock: Clock) -> None:
        self.status = LiveStatus()
        self._publisher = publisher
        self._clock = clock

    def start_turn(self, agent_id: int) -> None:
        self._clear_turn()
        self.status.agent_id = agent_id
        self.status.error = ""
        self.enter(Phase.READING)

    def start_study(self, title: str) -> None:
        self._clear_turn()
        self.status.study_title = title
        self.status.error = ""
        self.enter(Phase.STUDYING)

    def study_progressed(self, progress: str) -> None:
        self.status.study_progress = progress
        self.announce()

    def enter(self, phase: Phase, title: str = "") -> None:
        status = self.status
        status.phase, status.phase_started_at, status.title = phase, self._clock(), title
        status.place = status.place_id = None
        status.draft = ""
        self.announce()

    def show_draw(self, draw: Draw | None) -> None:
        self.status.draw = draw
        self.announce()

    def start_writing(self, place: Place, title: str = "", place_id: int | None = None) -> None:
        self.enter(Phase.WRITING, title)
        self.status.place, self.status.place_id = place, place_id
        self.announce()

    def show_draft(self, text: str, thought: str = "") -> None:
        """Takes the whole text so far and broadcasts only what is new."""
        added = text[len(self.status.draft) :]
        if thought != self.status.thought:
            self.status.thought = thought
            self.announce()
        if added:
            self.status.draft = text
            self._publisher.publish(Event(EventKind.DRAFT, added))

    def saved(self) -> None:
        """What was being written has been stored."""
        self.status.draft = ""
        self.status.phase = self.status.place = self.status.place_id = None
        self._publisher.publish(Event(EventKind.FORUM))

    def end_turn(self, error: str = "") -> None:
        self._clear_turn()
        self.status.error = error
        self.announce()

    def announce(self) -> None:
        self._publisher.publish(Event(EventKind.LIVE))

    def _clear_turn(self) -> None:
        status = self.status
        status.agent_id = status.phase = status.place = status.place_id = None
        status.title = status.thought = status.draft = ""
        status.study_title = status.study_progress = ""
