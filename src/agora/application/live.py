"""What is happening on the forum right now."""

from contextvars import Context, ContextVar, copy_context
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import count

from agora.application.ports import Clock, Event, EventKind, EventPublisher

_ids = count(1)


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


@dataclass(eq=False)
class Act:
    """What one agent, or the anthropologist, is doing. There may be several at the same time."""

    agent_id: int | None = None
    phase: Phase | None = None
    phase_started_at: float = 0
    place: Place | None = None  # only while WRITING
    place_id: int | None = None  # None: does not exist yet
    title: str = ""
    thought: str = ""
    draft: str = ""
    study_title: str = ""  # set when the anthropologist is at work
    study_progress: str = ""
    id: int = field(default_factory=lambda: next(_ids))


@dataclass
class LiveStatus:
    running: bool = False
    acts: list[Act] = field(default_factory=list)  # oldest first
    queue: list[int] = field(default_factory=list)  # agents the user asked to speak
    pending_interviews: list[int] = field(default_factory=list)  # agents the user questioned
    pending_studies: list[str] = field(default_factory=list)
    draw: Draw | None = None  # the latest one, kept until the next
    error: str = ""
    tokens_per_second: float | None = None


# Each turn runs in a task of its own, so whatever it calls finds its own act here.
_current: ContextVar[Act] = ContextVar("act")


class LiveBoard:
    """Owner of LiveStatus: every change goes through here and is announced."""

    def __init__(self, publisher: EventPublisher, clock: Clock) -> None:
        self.status = LiveStatus()
        self._publisher = publisher
        self._clock = clock

    def context_of(self, act: Act) -> Context:
        """For a task in which everything that happens belongs to this act."""
        context = copy_context()
        context.run(_current.set, act)
        return context

    def start_turn(self, agent_id: int) -> None:
        self._start().agent_id = agent_id
        self.enter(Phase.READING)

    def start_study(self, title: str) -> None:
        self._start().study_title = title
        self.enter(Phase.STUDYING)

    def study_progressed(self, progress: str) -> None:
        self._act.study_progress = progress
        self.announce()

    def enter(self, phase: Phase, title: str = "") -> None:
        act = self._act
        act.phase, act.phase_started_at, act.title = phase, self._clock(), title
        act.place = act.place_id = None
        act.draft = ""
        self.announce()

    def show_draw(self, draw: Draw | None) -> None:
        self.status.draw = draw
        self.announce()

    def start_writing(self, place: Place, title: str = "", place_id: int | None = None) -> None:
        self.enter(Phase.WRITING, title)
        self._act.place, self._act.place_id = place, place_id
        self.announce()

    def show_draft(self, text: str, thought: str = "") -> None:
        """Takes the whole text so far."""
        act = self._act
        if thought != act.thought:
            act.thought = thought
            self.announce()
        if text != act.draft:
            act.draft = text
            self._publisher.publish(Event(EventKind.DRAFT))

    def saved(self) -> None:
        """What was being written has been stored."""
        act = self._act
        act.draft = ""
        act.phase = act.place = act.place_id = None
        self._publisher.publish(Event(EventKind.FORUM))

    def end(self, act: Act, error: str = "") -> None:
        if act in self.status.acts:
            self.status.acts.remove(act)
        self.status.error = error
        self.announce()

    def announce(self) -> None:
        self._publisher.publish(Event(EventKind.LIVE))

    @property
    def _act(self) -> Act:
        act = _current.get(None)
        if act is None:
            _current.set(act := Act())
        return act

    def _start(self) -> Act:
        act, acts = self._act, self.status.acts
        if act not in acts:
            if not acts:  # otherwise the error may belong to somebody else's turn
                self.status.error = ""
            acts.append(act)
        act.thought = act.study_title = act.study_progress = ""
        return act
