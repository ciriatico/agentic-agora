"""HTTP routes: they turn requests into calls to the use cases."""

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from agora.application.engine import ForumEngine
from agora.application.ports import EventKind
from agora.application.service import ForumService
from agora.domain.network import Tie
from agora.infrastructure.event_bus import EventBus
from agora.web.schemas import (
    ActiveIn,
    AgentIn,
    AssignIn,
    CommunityIn,
    CreatedOut,
    EnabledIn,
    EngineIn,
    GoalIn,
    ModelIn,
    PostIn,
    PreferencesIn,
    ResetIn,
    SaveIn,
    StudyIn,
    TopicIn,
    live_out,
    snapshot_out,
)

KEEP_ALIVE_SECONDS = 15


def reject_other_sites(request: Request) -> None:
    """Keeps other sites open in the browser from touching the forum."""
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "Request from another site.")


# async on purpose: the service and SQLite live in the event loop's thread.
async def get_service(request: Request) -> ForumService:
    service: ForumService = request.app.state.service
    return service


async def get_engine(request: Request) -> ForumEngine:
    engine: ForumEngine = request.app.state.engine
    return engine


async def get_bus(request: Request) -> EventBus:
    bus: EventBus = request.app.state.bus
    return bus


Service = Annotated[ForumService, Depends(get_service)]
Engine = Annotated[ForumEngine, Depends(get_engine)]
Bus = Annotated[EventBus, Depends(get_bus)]

router = APIRouter(prefix="/api", dependencies=[Depends(reject_other_sites)])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/faq")
async def get_faq(service: Service) -> list[dict[str, Any]]:
    return service.faq()


@router.get("/numbers")
async def get_numbers(
    service: Service,
    hours: Annotated[int | None, Query(ge=1, le=24 * 365)] = None,
    offset: Annotated[int, Query(ge=-86400, le=86400)] = 0,
) -> dict[str, Any]:
    """`offset` is how far the user's clock is ahead of UTC, in seconds."""
    return asdict(service.numbers(hours, offset))


@router.get("/network")
async def get_network(
    service: Service,
    kinds: Annotated[list[Tie], Query()],
    hours: Annotated[int | None, Query(ge=1, le=24 * 365)] = None,
) -> dict[str, Any]:
    return asdict(service.network(kinds, hours))


@router.get("/events")
async def events(service: Service, bus: Bus) -> StreamingResponse:
    return StreamingResponse(
        _event_stream(service, bus),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store"},
    )


async def _event_stream(service: ForumService, bus: EventBus) -> AsyncIterator[str]:
    with bus.subscribe() as queue:
        shown = _drafts(service)  # what the page already has of the texts being written
        yield _message(EventKind.FORUM, snapshot_out(service.snapshot()))
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), KEEP_ALIVE_SECONDS)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            # The state is read now, not when the event was created, so it may already include
            # pieces of the draft whose events are still in the queue.
            drafts = _drafts(service)
            match event.kind:
                case EventKind.FORUM:
                    message = _message(event.kind, snapshot_out(service.snapshot()))
                case EventKind.LIVE:
                    message = _message(event.kind, live_out(service.live))
                case EventKind.DRAFT:
                    # The rest is already there, or is another text, which comes with its LIVE.
                    grown = {
                        id: text[len(shown[id]) :]
                        for id, text in drafts.items()
                        if id in shown and text != shown[id] and text.startswith(shown[id])
                    }
                    if not grown:
                        continue
                    message = _message(event.kind, grown)
                    drafts = {id: drafts[id] if id in grown else shown[id] for id in shown}
            shown = drafts
            yield message


def _drafts(service: ForumService) -> dict[int, str]:
    return {act.id: act.draft for act in service.live.acts}


def _message(kind: EventKind, data: Any) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.put("/engine", status_code=204)
async def control_engine(body: EngineIn, engine: Engine) -> None:
    engine.set_running(body.running)


@router.patch("/preferences", status_code=204)
async def change_preferences(body: PreferencesIn, service: Service) -> None:
    if body.user_name is not None:
        service.set_user_name(body.user_name)
    if body.mode is not None:
        service.set_mode(body.mode)
    if body.language is not None:
        service.set_language(body.language)
    if body.verbosity is not None:
        service.set_verbosity(body.verbosity)
    if body.parallel is not None:
        service.set_parallel(body.parallel)
    if body.pause_seconds is not None:
        service.set_pause(body.pause_seconds)
    if body.model is not None:
        service.set_model(body.model)
    if body.communities is not None:
        service.set_community_rules(body.communities.to_rules())


@router.post("/reset", status_code=204)
async def start_over(body: ResetIn, service: Service) -> None:
    service.start_over(body.mode)


@router.get("/saves")
async def list_save_points(service: Service) -> list[dict[str, Any]]:
    return [asdict(p) for p in service.save_points()]


@router.post("/saves", status_code=201)
async def save(body: SaveIn, service: Service) -> None:
    service.save(body.name)


@router.post("/saves/{save_id}/restore", status_code=204)
async def restore(save_id: str, service: Service) -> None:
    service.restore(save_id)


@router.delete("/saves/{save_id}", status_code=204)
async def delete_save_point(save_id: str, service: Service) -> None:
    service.delete_save_point(save_id)


@router.post("/agents", status_code=201)
async def add_agent(body: AgentIn, service: Service) -> CreatedOut:
    return CreatedOut(id=service.add_agent(body.to_profile()))


@router.put("/agents/{agent_id}", status_code=204)
async def update_agent(agent_id: int, body: AgentIn, service: Service) -> None:
    service.update_agent(agent_id, body.to_profile())


@router.get("/models")
async def list_models(service: Service) -> list[dict[str, Any]]:
    return [asdict(m) for m in await service.models()]


@router.put("/agents/{agent_id}/model", status_code=204)
async def set_agent_model(agent_id: int, body: ModelIn, service: Service) -> None:
    service.set_agent_model(agent_id, body.model)


@router.put("/agents/{agent_id}/active", status_code=204)
async def set_agent_active(agent_id: int, body: ActiveIn, service: Service) -> None:
    service.set_agent_active(agent_id, body.active)


@router.put("/agents/{agent_id}/goal", status_code=204)
async def assign_goal(agent_id: int, body: AssignIn, service: Service) -> None:
    service.assign_goal(agent_id, body.goal_id)


@router.post("/agents/{agent_id}/turns", status_code=202)
async def ask_to_speak(agent_id: int, service: Service) -> None:
    service.ask_to_speak(agent_id)


@router.delete("/agents/{agent_id}", status_code=204)
async def delete_agent(agent_id: int, service: Service) -> None:
    service.delete_agent(agent_id)


@router.get("/agents/{agent_id}/history")
async def agent_history(agent_id: int, service: Service) -> list[dict[str, Any]]:
    return [asdict(e) for e in service.history(agent_id)]


@router.get("/agents/{agent_id}/interview")
async def list_interview(agent_id: int, service: Service) -> list[dict[str, Any]]:
    return [asdict(m) for m in service.interview(agent_id)]


@router.post("/agents/{agent_id}/interview", status_code=202)
async def ask(agent_id: int, body: PostIn, service: Service) -> None:
    service.ask(agent_id, body.text)


@router.delete("/agents/{agent_id}/interview", status_code=204)
async def clear_interview(agent_id: int, service: Service) -> None:
    service.clear_interview(agent_id)


@router.get("/topics")
async def search_topics(search: str, service: Service) -> list[int]:
    return list(service.search_topics(search))


@router.post("/topics", status_code=201)
async def open_topic(body: TopicIn, service: Service) -> CreatedOut:
    return CreatedOut(id=service.open_topic(body.title, body.text))


@router.delete("/topics/{topic_id}", status_code=204)
async def delete_topic(topic_id: int, service: Service) -> None:
    service.delete_topic(topic_id)


@router.get("/topics/{topic_id}/posts")
async def list_posts(topic_id: int, service: Service) -> list[dict[str, Any]]:
    return [asdict(p) for p in service.posts(topic_id)]


@router.post("/topics/{topic_id}/posts", status_code=201)
async def reply(topic_id: int, body: PostIn, service: Service) -> None:
    service.reply(topic_id, body.text)


@router.post("/communities", status_code=201)
async def create_community(body: CommunityIn, service: Service) -> CreatedOut:
    return CreatedOut(id=service.create_community(body.name, body.purpose, body.members))


@router.get("/communities/{community_id}/messages")
async def list_messages(community_id: int, service: Service) -> list[dict[str, Any]]:
    return [asdict(m) for m in service.messages(community_id)]


@router.delete("/communities/{community_id}", status_code=204)
async def delete_community(community_id: int, service: Service) -> None:
    service.delete_community(community_id)


@router.get("/artifacts/{artifact_id}")
async def get_artifact(artifact_id: int, service: Service) -> dict[str, Any]:
    return asdict(service.artifact(artifact_id))


@router.delete("/artifacts/{artifact_id}", status_code=204)
async def delete_artifact(artifact_id: int, service: Service) -> None:
    service.delete_artifact(artifact_id)


@router.post("/goals", status_code=201)
async def add_goal(body: GoalIn, service: Service) -> CreatedOut:
    return CreatedOut(id=service.add_goal(body.name, body.description, body.favors))


@router.put("/goals/{goal_id}/enabled", status_code=204)
async def set_goal_enabled(goal_id: int, body: EnabledIn, service: Service) -> None:
    service.set_goal_enabled(goal_id, body.enabled)


@router.delete("/goals/{goal_id}", status_code=204)
async def delete_goal(goal_id: int, service: Service) -> None:
    service.delete_goal(goal_id)


@router.get("/tools/{name}/uses")
async def list_tool_uses(name: str, service: Service) -> list[dict[str, Any]]:
    return [asdict(u) for u in service.tool_uses(name)]


@router.put("/tools/{name}/enabled", status_code=204)
async def set_tool_enabled(name: str, body: EnabledIn, service: Service) -> None:
    service.set_tool_enabled(name, body.enabled)


@router.post("/studies", status_code=202)
async def request_study(body: StudyIn, service: Service) -> None:
    service.request_study(body.subject, body.subject_id, body.until_post, body.question)


@router.delete("/studies", status_code=204)
async def cancel_studies(engine: Engine) -> None:
    engine.cancel_studies()


@router.get("/reports/{report_id}")
async def get_report(report_id: int, service: Service) -> dict[str, Any]:
    return asdict(service.report(report_id))


@router.delete("/reports/{report_id}", status_code=204)
async def delete_report(report_id: int, service: Service) -> None:
    service.delete_report(report_id)
