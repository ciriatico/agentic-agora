"""Composition root: the only place that knows every concrete implementation."""

import asyncio
import random
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agora.application.assembly import assemble
from agora.application.default_agents import DEFAULT_AGENTS
from agora.application.default_goals import default_goals
from agora.application.ports import LanguageModel
from agora.application.service import ForumService
from agora.domain.entities import ForumError, NotFoundError
from agora.infrastructure.event_bus import EventBus
from agora.infrastructure.ollama import OllamaModel
from agora.infrastructure.settings import Settings
from agora.infrastructure.sqlite.database import open_database
from agora.infrastructure.sqlite.save_points import SqliteSavePoints
from agora.infrastructure.sqlite.storage import SqliteStorage
from agora.infrastructure.web_tools import web_tools
from agora.web.routes import router

STATIC = Path(__file__).parent / "static"


class PageFiles(StaticFiles):
    """Makes the browser check every file, or it could mix the page of one version with the scripts
    of another. Unchanged files are not sent again."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


ModelFactory = Callable[[httpx.AsyncClient, Settings], LanguageModel]


def ollama_model(client: httpx.AsyncClient, settings: Settings) -> LanguageModel:
    return OllamaModel(client, settings.ollama_url, settings.ollama_model, settings.context_tokens)


def create_app(
    settings: Settings | None = None, model_factory: ModelFactory = ollama_model
) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = open_database(settings.database_path)
        storage = SqliteStorage(db)
        storage.agents.seed(DEFAULT_AGENTS, time.time())
        storage.goals.seed(default_goals(storage.preferences.get().language))
        async with httpx.AsyncClient() as client:
            bus = EventBus()
            forum = assemble(
                storage=storage,
                save_points=SqliteSavePoints(db, settings.database_path.parent / "saves"),
                model=model_factory(client, settings),
                tools=web_tools(client, settings.search_url, settings.wikipedia_contact),
                publisher=bus,
                clock=time.time,
                rng=random.Random(),
            )
            app.state.bus = bus
            app.state.engine = forum.engine
            app.state.service = forum.service
            loop = asyncio.create_task(forum.engine.run())
            try:
                yield
            finally:
                loop.cancel()
                with suppress(asyncio.CancelledError):
                    await loop
        db.close()

    app = FastAPI(title="Agentic Agora", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.add_exception_handler(ForumError, _forum_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.include_router(router)
    app.mount("/", PageFiles(directory=STATIC, html=True))
    return app


async def _forum_error(request: Request, error: Exception) -> JSONResponse:
    status = 404 if isinstance(error, NotFoundError) else 422
    assert isinstance(error, ForumError)
    service: ForumService = request.app.state.service
    return JSONResponse({"detail": service.explain(error)}, status)


async def _invalid_request(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    fields = ", ".join(str(e["loc"][-1]) for e in error.errors())
    return JSONResponse({"detail": f"Invalid data: {fields}."}, 422)
