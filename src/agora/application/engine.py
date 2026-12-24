"""The loop that uses the model: as many turns at once as the user allows, one by default."""

import asyncio
import logging
import random
from collections import deque
from collections.abc import Callable, Coroutine
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from typing import Any

from agora.application.interview import Interview
from agora.application.live import Act, LiveBoard, Place
from agora.application.ports import MOST_PARALLEL, Clock, Storage
from agora.application.study_forum import StudyForum, StudyRequest
from agora.application.translation import explain
from agora.application.turn.take_turn import TakeTurn
from agora.domain.entities import Agent, ForumError
from agora.domain.policies import pick_speaker

logger = logging.getLogger(__name__)

RETRY_SECONDS = 10

Work = Coroutine[Any, Any, None]


@dataclass(frozen=True)
class Job:
    work: Work
    act: Act
    model: str


class ForumEngine:
    def __init__(
        self,
        storage: Storage,
        take_turn: TakeTurn,
        study_forum: StudyForum,
        interview: Interview,
        live: LiveBoard,
        clock: Clock,
        rng: random.Random,
        default_model: str,
    ) -> None:
        self._storage = storage
        self._take_turn = take_turn
        self._study_forum = study_forum
        self._interview = interview
        self._live = live
        self._clock = clock
        self._rng = rng
        self._changed = asyncio.Event()
        self._studies: deque[StudyRequest] = deque()
        self._turns: dict[asyncio.Task[None], Job] = {}
        self._ends: list[float] = []  # of the latest turns
        self._failures: list[float] = []
        self._default_model = default_model

    async def run(self) -> None:
        try:
            while True:
                self._changed.clear()
                while job := self._next_job():
                    self._start(job)
                await self._wait_for_change()
        finally:
            for turn in self._turns:  # the server is shutting down
                turn.cancel()

    def notify(self) -> None:
        """Something changed on the forum: reconsider who can speak."""
        self._changed.set()

    def set_running(self, running: bool) -> None:
        """Pausing lets the current turns finish."""
        self._live.status.running = running
        self._live.announce()
        self.notify()

    def request_turn(self, agent_id: int) -> None:
        """Jumps the queue, even while the forum is paused."""
        if agent_id not in self._live.status.queue:
            self._live.status.queue.append(agent_id)
        self._live.announce()
        self.notify()

    def request_answer(self, agent_id: int) -> None:
        """Goes ahead of everything: the user is waiting in front of the screen."""
        if agent_id not in self._live.status.pending_interviews:
            self._live.status.pending_interviews.append(agent_id)
        self._live.announce()
        self.notify()

    def request_study(self, request: StudyRequest) -> None:
        """Goes ahead of the agents, even while the forum is paused."""
        self._studies.append(request)
        self._announce_studies()
        self.notify()

    def cancel_studies(self) -> None:
        self._studies.clear()
        self._announce_studies()
        self._cancel(lambda act: bool(act.study_title))

    def stop(self) -> None:
        """Pauses the forum and discards everything under way or queued."""
        self._live.status.queue.clear()
        self._live.status.pending_interviews.clear()
        self._live.show_draw(None)
        self.cancel_studies()
        self._cancel(lambda _: True)
        self.set_running(False)

    def interrupt_agent(self, agent_id: int) -> None:
        self._cancel(lambda act: act.agent_id == agent_id)

    def interrupt_place(self, place: Place, place_id: int) -> None:
        """Cancels the turns whose text was going to this place."""
        self._cancel(lambda act: (act.place, act.place_id) == (place, place_id))

    def _cancel(self, concerned: Callable[[Act], bool]) -> None:
        for turn, job in self._turns.items():
            if concerned(job.act):
                turn.cancel()

    def _next_job(self) -> Job | None:
        """Nothing goes ahead of whoever waits for the model to be free, or it would never be."""
        if len(self._turns) >= self._storage.preferences.get().parallel:
            return None
        status = self._live.status
        if agent := self._first_free(status.pending_interviews):
            return self._called(agent, status.pending_interviews, self._interview.answer)
        if self._studies and not any(job.act.study_title for job in self._turns.values()):
            if not self._fits(""):
                return None
            request = self._studies.popleft()
            self._announce_studies()
            act = Act(study_title=request.title)
            return Job(self._study_forum.execute(request), act, self._model_of(""))
        if agent := self._first_free(status.queue, active=True):
            return self._called(
                agent, status.queue, partial(self._take_turn.execute, must_post=True)
            )
        return self._drawn() if status.running else None

    def _first_free(self, line: list[int], *, active: bool = False) -> Agent | None:
        """The first in line who is not busy. Whoever no longer can be called leaves the line."""
        agents = {a.id: a for a in self._storage.agents.list() if a.active or not active}
        line[:] = [id for id in line if id in agents]
        return next((agents[id] for id in line if id not in self._busy), None)

    def _called(self, agent: Agent, line: list[int], start: Callable[[Agent], Work]) -> Job | None:
        if not self._fits(agent.profile.model):
            return None
        line.remove(agent.id)
        return self._job(agent, start)

    def _drawn(self) -> Job | None:
        if len(self._turns) + len(self._resting()) >= self._storage.preferences.get().parallel:
            return None
        speaker = pick_speaker(
            self._storage.agents.list(),
            self._rng,
            self._busy,
            lambda agent: self._fits(agent.profile.model),
        )
        return self._job(speaker, self._take_turn.execute) if speaker else None

    def _job(self, agent: Agent, start: Callable[[Agent], Work]) -> Job:
        return Job(start(agent), Act(agent.id), self._model_of(agent.profile.model))

    @property
    def _busy(self) -> frozenset[int]:
        ids = (job.act.agent_id for job in self._turns.values())
        return frozenset(id for id in ids if id is not None)

    def _model_of(self, chosen: str) -> str:
        return chosen or self._storage.preferences.get().model or self._default_model

    def _fits(self, chosen: str) -> bool:
        """Turns only overlap on one model: a common GPU does not hold two, and swapping them at
        every request would take longer than waiting."""
        model = self._model_of(chosen)
        return all(job.model == model for job in self._turns.values())

    def _announce_studies(self) -> None:
        self._live.status.pending_studies = [request.title for request in self._studies]
        self._live.announce()

    def _resting(self) -> list[float]:
        """When each of the latest turns lets another begin in its place, if not yet."""
        pause, now = self._storage.preferences.get().pause_seconds, self._clock()
        ends = [end + pause for end in self._ends]
        ends += [end + max(pause, RETRY_SECONDS) for end in self._failures]
        return [end for end in ends if end > now]

    async def _wait_for_change(self) -> None:
        resting = self._resting() if self._live.status.running else []
        timeout = min(resting) - self._clock() if resting else None
        with suppress(TimeoutError):
            await asyncio.wait_for(self._changed.wait(), timeout)

    def _start(self, job: Job) -> None:
        turn = asyncio.create_task(job.work, context=self._live.context_of(job.act))
        self._turns[turn] = job
        turn.add_done_callback(self._finish)

    def _finish(self, turn: asyncio.Task[None]) -> None:
        job = self._turns.pop(turn)
        job.work.close()  # no effect if it ran; canceled before the first step, it never did
        failure = None if turn.cancelled() else turn.exception()
        # Only the latest ones matter: no more than those can be waited for.
        if failure:
            self._failures = [*self._failures, self._clock()][-MOST_PARALLEL:]
        else:
            self._failures = []  # it works again
            self._ends = [*self._ends, self._clock()][-MOST_PARALLEL:]
        self._live.end(job.act, self._describe(failure) if failure else "")
        self.notify()

    def _describe(self, failure: BaseException) -> str:
        if not isinstance(failure, ForumError):
            logger.error("Unexpected failure during the turn", exc_info=failure)
            failure = ForumError(
                "Unexpected failure during the turn. The details are in the server log."
            )
        return explain(self._storage.preferences.get().language, failure)
