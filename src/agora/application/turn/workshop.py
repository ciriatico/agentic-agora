"""Researching and writing works."""

from agora.application.live import Phase, Place
from agora.application.ports import ModelError, ToolError
from agora.application.prompts import workshop as prompts
from agora.application.prompts.common import parse_object, text_field
from agora.application.turn.desk import Desk
from agora.domain.entities import Agent, LifeEventKind, Post, TopicKind
from agora.domain.goals import Goal
from agora.domain.tools import ToolResult, ToolUse
from agora.domain.workshop import Artifact, Project


class Workshop:
    def __init__(self, desk: Desk) -> None:
        self._desk = desk

    def fresh_research(self, agent: Agent) -> ToolUse | None:
        """Its latest research, if it has not written anything since."""
        use = self._desk.storage.tool_log.last(agent.id)
        return use if use and use.act_count == agent.act_count else None

    async def research(self, agent: Agent, goal: Goal | None) -> None:
        desk = self._desk
        desk.live.enter(Phase.RESEARCHING)
        tools = desk.toolbox.enabled
        prompt = prompts.research_prompt(
            agent, tools, goal, desk.storage.workshop.project(agent.id)
        )
        name, query, reason = prompts.parse_research(await desk.generator.generate(prompt))
        if not query or name not in {t.name for t in tools}:
            raise ModelError("The model wanted to research but did not say what.")
        desk.live.enter(Phase.RESEARCHING, query)
        results: tuple[ToolResult, ...] = ()
        error = ""
        try:
            results = await desk.toolbox.run(name, query)
        except ToolError as failure:
            error = str(failure)
        desk.storage.tool_log.add(
            ToolUse(
                agent.id,
                agent.profile.name,
                name,
                query,
                reason,
                results,
                desk.clock(),
                agent.act_count,
                error,
            )
        )

    async def work(self, agent: Agent, goal: Goal | None) -> None:
        """One step at a time: choose what to write, make progress a few times and publish."""
        project = self._desk.storage.workshop.project(agent.id)
        if project is None:
            await self._start(agent, goal)
        elif len(project.notes) < self._desk.rules.notes_before_artifact:
            await self._advance(agent, project)
        else:
            await self._publish(agent, project)

    async def _start(self, agent: Agent, goal: Goal | None) -> None:
        desk = self._desk
        desk.live.enter(Phase.WORKING, desk.say("choosing what to write"))
        artifacts = desk.storage.workshop.artifacts()
        own = [a for a in artifacts if a.agent_id == agent.id and not a.community]
        prompt = prompts.project_prompt(agent, goal, artifacts, own)
        text, artifact_id = prompts.parse_project(await desk.generator.generate(prompt), own)
        if not text:
            raise ModelError("The model did not manage to choose what to write.")
        desk.storage.workshop.start(agent.id, text, artifact_id)

    async def _advance(self, agent: Agent, project: Project) -> None:
        desk = self._desk
        desk.live.enter(Phase.WORKING, project.text)
        research = self.fresh_research(agent)
        prompt = prompts.progress_prompt(agent, project, research)
        note = prompts.parse_progress(await desk.generator.generate(prompt))
        if note:
            desk.storage.workshop.add_note(project.id, note)
            desk.credit(research, project_id=project.id)

    async def _publish(self, agent: Agent, project: Project) -> None:
        desk, name = self._desk, agent.profile.name
        workshop = desk.storage.workshop
        continued = workshop.artifact(project.artifact_id) if project.artifact_id else None
        desk.live.start_writing(Place.ARTIFACT, project.text, project.artifact_id)
        research = self.fresh_research(agent)
        prompt = prompts.artifact_prompt(agent, project, continued, research)
        raw = await desk.generator.generate(prompt, show_field="text")
        writing = prompts.parse_artifact(raw, name)
        now = desk.clock()
        desk.credit(research, project_id=project.id)
        lookups = desk.storage.tool_log.of_project(project.id)  # the project ends below
        if continued and continued.id:
            title, kind = f"{continued.title}: {writing.title}"[:120], desk.say("chapter")
            workshop.add_chapter(continued.id, f"{writing.title}\n\n{writing.text}")
        else:
            title = writing.title
            kind = text_field(parse_object(raw), "kind", 40) or desk.say("work")
            workshop.publish(Artifact(title, kind, writing.text, name, agent.id, project.text, now))
        # It also becomes a topic, for the others to read and discuss.
        post = Post(name, writing.text, now, agent.id, writing.thought)
        topic_id = desk.storage.topics.add(title, post, TopicKind.ARTIFACT)
        post_id = desk.storage.topics.posts(topic_id)[0].id
        for use_id in lookups:
            desk.storage.tool_log.link(use_id, post_id=post_id)
        desk.record(agent, LifeEventKind.ARTIFACT, f"“{title}” ({kind}). {project.text}")
        desk.live.saved()
