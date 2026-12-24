"""Puts the use cases together from the implementations chosen by the caller."""

import random
from collections.abc import Sequence
from dataclasses import dataclass

from agora.application.engine import ForumEngine
from agora.application.generator import Generator
from agora.application.interview import Interview
from agora.application.live import LiveBoard
from agora.application.ports import (
    Clock,
    EventPublisher,
    LanguageModel,
    SavePoints,
    Storage,
    Tool,
)
from agora.application.service import ForumService
from agora.application.study_forum import StudyForum
from agora.application.toolbox import ForumSearch, Toolbox
from agora.application.turn.assembly import Assemblies
from agora.application.turn.desk import Desk
from agora.application.turn.energy import Energy
from agora.application.turn.society import Society
from agora.application.turn.take_turn import TakeTurn


@dataclass(frozen=True)
class Forum:
    engine: ForumEngine
    service: ForumService
    turn: TakeTurn


def assemble(
    *,
    storage: Storage,
    save_points: SavePoints,
    model: LanguageModel,
    tools: Sequence[Tool],
    publisher: EventPublisher,
    clock: Clock,
    rng: random.Random,
) -> Forum:
    live = LiveBoard(publisher, clock)
    generator = Generator(model, live, storage.preferences)
    toolbox = Toolbox([ForumSearch(storage), *tools], storage)
    desk = Desk(storage, generator, live, toolbox, clock, rng)
    society = Society(desk)
    energy = Energy(desk)
    assemblies = Assemblies(desk, energy)
    turn = TakeTurn(desk, society, energy, assemblies)
    study = StudyForum(storage, generator, live, clock)
    interview = Interview(desk)
    engine = ForumEngine(storage, turn, study, interview, live, clock, rng, model.name)
    service = ForumService(
        desk, society, energy, study, interview, engine, save_points, publisher, model
    )
    return Forum(engine, service, turn)
