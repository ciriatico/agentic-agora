"""Hands events out to the open pages."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

from agora.application.ports import Event, EventKind

MAX_PENDING = 1000


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[Event]] = set()

    def publish(self, event: Event) -> None:
        for queue in self._subscribers:
            if queue.full():
                # The page is too slow: drop the backlog. FORUM makes it reload the whole state.
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(Event(EventKind.FORUM))
            else:
                queue.put_nowait(event)

    @contextmanager
    def subscribe(self) -> Iterator[asyncio.Queue[Event]]:
        queue: asyncio.Queue[Event] = asyncio.Queue(MAX_PENDING)
        self._subscribers.add(queue)
        try:
            yield queue
        finally:
            self._subscribers.discard(queue)
