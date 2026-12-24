"""The loop that uses the model: one agent or one study at a time, since there is a single GPU."""

import asyncio
import logging
import random
from collections import deque
from collections.abc import Coroutine
from contextlib import suppress
from typing import Any

from agora.application.interview import Interview
from agora.application.live import LiveBoard, Place
from agora.application.ports import Clock, Storage
from agora.application.study_forum import StudyForum, StudyRequest
from agora.application.translation import explain
from agora.application.turn.code_game import CodeGame, can_play
from agora.application.turn.take_turn import TakeTurn
from agora.domain.entities import ForumError, NotFoundError
from agora.domain.languages import Pace
from agora.domain.policies import pick_speaker

logger = logging.getLogger(__name__)

RETRY_SECONDS = 10
TURNS_PER_ROUND = 2  # of the forum, between two rounds of the game of languages

Job = Coroutine[Any, Any, None]


class ForumEngine:
    def __init__(
        self,
        storage: Storage,
        take_turn: TakeTurn,
        game: CodeGame,
        study_forum: StudyForum,
        interview: Interview,
        live: LiveBoard,
        clock: Clock,
        rng: random.Random,
    ) -> None:
        self._storage = storage
        self._take_turn = take_turn
        self._game = game
        self._turns_since_round = 0
        self._study_forum = study_forum
        self._interview = interview
        self._live = live
        self._clock = clock
        self._rng = rng
        self._changed = asyncio.Event()
        self._studies: deque[StudyRequest] = deque()
        self._current: asyncio.Task[None] | None = None
        self._last_turn_at = 0.0
        self._failed = False

    async def run(self) -> None:
        while True:
            self._changed.clear()
            job = self._next_job()
            if job:
                await self._run(job)
            else:
                await self._wait_for_change()

    def notify(self) -> None:
        """Something changed on the forum: reconsider who can speak."""
        self._changed.set()

    def set_running(self, running: bool) -> None:
        """Pausing lets the current turn finish."""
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
        if self._live.status.study_title:
            self._cancel_turn()

    def stop(self) -> None:
        """Pauses the forum and discards everything under way or queued."""
        self._live.status.queue.clear()
        self._live.status.pending_interviews.clear()
        self._live.show_draw(None)
        self.cancel_studies()
        self._cancel_turn()
        self.set_running(False)

    def interrupt_agent(self, agent_id: int) -> None:
        if self._live.status.agent_id == agent_id:
            self._cancel_turn()

    def interrupt_place(self, place: Place, place_id: int) -> None:
        """Cancels the current turn if its text was going to this place."""
        if (self._live.status.place, self._live.status.place_id) == (place, place_id):
            self._cancel_turn()

    def _cancel_turn(self) -> None:
        if self._current:
            self._current.cancel()

    def _next_job(self) -> Job | None:
        interviews = self._live.status.pending_interviews
        while interviews:
            with suppress(NotFoundError):
                return self._interview.answer(self._storage.agents.get(interviews.pop(0)))
        if self._studies:
            request = self._studies.popleft()
            self._announce_studies()
            return self._study_forum.execute(request)
        queue = self._live.status.queue
        while queue:
            with suppress(NotFoundError):
                agent = self._storage.agents.get(queue.pop(0))
                if agent.active:
                    return self._take_turn.execute(agent, must_post=True)
        if not self._live.status.running or self._seconds_left() > 0:
            return None
        if self._is_time_for_a_round():
            self._turns_since_round = 0
            return self._game.play()
        self._turns_since_round += 1
        speaker = pick_speaker(self._storage.agents.list(), self._rng)
        return self._take_turn.execute(speaker) if speaker else None

    def _is_time_for_a_round(self) -> bool:
        pace = self._storage.preferences.get().language_pace
        if pace is Pace.OFF or not can_play(self._game.sides()):
            return False
        return pace is Pace.ONLY or self._turns_since_round >= TURNS_PER_ROUND

    def _announce_studies(self) -> None:
        self._live.status.pending_studies = [request.title for request in self._studies]
        self._live.announce()

    def _seconds_left(self) -> float:
        pause = self._storage.preferences.get().pause_seconds
        if self._failed:
            pause = max(pause, RETRY_SECONDS)
        return self._last_turn_at + pause - self._clock()

    async def _wait_for_change(self) -> None:
        seconds = self._seconds_left()
        timeout = seconds if self._live.status.running and seconds > 0 else None
        with suppress(TimeoutError):
            await asyncio.wait_for(self._changed.wait(), timeout)

    async def _run(self, job: Job) -> None:
        self._current = task = asyncio.create_task(job)
        error = ""
        try:
            await asyncio.wait({task})
            if not task.cancelled() and (failure := task.exception()):
                error = self._describe(failure)
        finally:
            task.cancel()  # no effect if it is over; needed when the server shuts down
            self._current = None
        self._failed = bool(error)
        self._last_turn_at = self._clock()
        self._live.end_turn(error)

    def _describe(self, failure: BaseException) -> str:
        if not isinstance(failure, ForumError):
            logger.error("Unexpected failure during the turn", exc_info=failure)
            failure = ForumError(
                "Unexpected failure during the turn. The details are in the server log."
            )
        return explain(self._storage.preferences.get().language, failure)
