"""Works that the members of a community write together, in their private chat."""

from agora.application.live import Place
from agora.application.ports import ModelError
from agora.application.prompts import collaboration as prompts
from agora.application.prompts.common import Writing, parse_writing
from agora.application.turn.desk import Desk
from agora.application.turn.energy import Energy
from agora.domain.communities import Community, JointWork, Message
from agora.domain.entities import Agent, LifeEventKind, NotFoundError, Post, TopicKind
from agora.domain.policies import writable_together
from agora.domain.workshop import Artifact


class Collaboration:
    def __init__(self, desk: Desk, energy: Energy) -> None:
        self._desk = desk
        self._energy = energy

    async def write(self, agent: Agent) -> None:
        """Adds a part to a work under way or, if there is none, starts one."""
        desk = self._desk
        options = writable_together(
            agent, self._energy.with_voice(self._desk.storage.communities.list())
        )
        under_way = [c for c in options if c.work]
        community = self._desk.rng.choice(under_way or options)
        if community.work:
            written = await self._continue(agent, community, community.work)
        else:
            written = await self._start(agent, community)
        if written:
            self._energy.pay_message(community)
        else:
            story = desk.say("Wrote for a work, but somebody was faster.")
            desk.record(agent, LifeEventKind.SILENCE, story)
        self._desk.live.saved()

    async def _start(self, agent: Agent, community: Community) -> bool:
        desk, communities = self._desk, self._desk.storage.communities
        parts = desk.rules.communities.parts_per_work
        desk.live.start_writing(Place.COMMUNITY, community.name, community.id)
        prompt = prompts.opening_prompt(agent, community, communities.messages(community.id), parts)
        raw = await desk.generator.generate(prompt, show_field="text")
        writing, kind, project = prompts.parse_opening(raw, agent.profile.name)
        if not self._unchanged(agent, community):
            return False
        kind = kind or desk.say("work")
        work_id = communities.start_work(community.id, writing.title, kind, project, parts)
        self._add_part(agent, community, work_id, writing)
        return True

    async def _continue(self, agent: Agent, community: Community, work: JointWork) -> bool:
        desk = self._desk
        desk.live.start_writing(Place.COMMUNITY, community.name, community.id)
        prompt = prompts.part_prompt(agent, community, work, self._parts(community, work))
        raw = await desk.generator.generate(prompt, show_field="text")
        writing = parse_writing(raw, agent.profile.name)
        if not writing.text:
            raise ModelError("The model did not manage to write the work.")
        if not self._unchanged(agent, community):
            return False
        self._add_part(agent, community, work.id, writing)
        if work.written + 1 >= work.parts:
            self._publish(agent, community, work)
        return True

    def _unchanged(self, agent: Agent, community: Community) -> bool:
        """Whether nobody else has written in the meantime."""
        now = self._desk.joined(community.id, agent)
        return now is not None and now.work == community.work

    def _parts(self, community: Community, work: JointWork) -> list[Message]:
        messages = self._desk.storage.communities.messages(community.id)
        return [m for m in messages if m.work_id == work.id]

    def _add_part(self, agent: Agent, community: Community, work_id: int, writing: Writing) -> None:
        message = Message(
            agent.profile.name,
            writing.text,
            self._desk.clock(),
            agent.id,
            writing.thought,
            work_id=work_id,
        )
        self._desk.storage.communities.add_message(community.id, message)

    def _publish(self, agent: Agent, community: Community, work: JointWork) -> None:
        """Whoever writes the ending presents the work to the forum, in the name of all."""
        desk, storage = self._desk, self._desk.storage
        parts, now = self._parts(community, work), desk.clock()
        text = "\n\n".join(part.text for part in parts)
        authors = {part.agent_id: part.author for part in parts if part.agent_id}
        names = ", ".join(authors.values())
        storage.communities.finish_work(work.id)
        storage.workshop.publish(
            Artifact(
                work.title,
                work.kind,
                text,
                names,
                agent.id,
                work.project,
                now,
                community=community.name,
            )
        )
        credit = desk.say(
            "Written together by {authors}, of the community “{community}”.",
            authors=names,
            community=community.name,
        )
        post = Post(agent.profile.name, f"{credit}\n\n{text}", now, agent.id, parts[-1].thought)
        storage.topics.add(work.title, post, TopicKind.ARTIFACT)
        story = desk.say(
            "“{title}” ({kind}), written together in “{community}”.",
            title=work.title,
            kind=work.kind,
            community=community.name,
        )
        for agent_id in authors:
            try:
                author = storage.agents.get(agent_id)
            except NotFoundError:
                continue  # deleted before the work was finished
            desk.record(author, LifeEventKind.ARTIFACT, story)
        notice = desk.say("“{title}” is finished and went to the library.", title=work.title)
        storage.communities.add_message(community.id, Message(desk.say("Notice"), notice, now))
