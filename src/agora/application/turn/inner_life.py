"""What conversations do to an agent: memory, changes of persona and the creation of others."""

from dataclasses import replace

from agora.application.live import Phase
from agora.application.prompts import inner_life as prompts
from agora.application.prompts.inner_life import Experience
from agora.application.turn.desk import Desk
from agora.domain.entities import Agent, LifeEventKind

REMEMBER_EVERY = 3
REFLECT_EVERY = 6
TOPICS_REVISITED = 3
EVENTS_RECALLED = 5

# What the agent has lived; silences and blocked texts teach it nothing.
LIVED = frozenset(LifeEventKind) - {
    LifeEventKind.BIRTH,
    LifeEventKind.EDIT,
    LifeEventKind.SILENCE,
    LifeEventKind.BLOCKED,
}


class InnerLife:
    def __init__(self, desk: Desk) -> None:
        self._desk = desk

    async def after_turn(self, before: Agent) -> None:
        agent = self._desk.storage.agents.get(before.id)
        if agent.act_count == before.act_count:
            return
        if agent.act_count % REMEMBER_EVERY == 0:
            await self._remember(agent)
        if agent.act_count % REFLECT_EVERY == 0:
            await self._reflect(self._desk.storage.agents.get(agent.id))

    async def create_agent(self, parent: Agent, thought: str) -> None:
        desk, creator = self._desk, parent.profile.name
        names = [a.profile.name for a in desk.storage.agents.list()]
        prompt = prompts.creation_prompt(parent, thought, names)
        profile = prompts.parse_creation(await desk.generator.generate(prompt))
        names = [a.profile.name for a in desk.storage.agents.list()]
        if profile is None or profile.name.casefold() in (name.casefold() for name in names):
            desk.record(
                parent,
                LifeEventKind.SILENCE,
                desk.say("Wanted to create somebody and gave up halfway."),
            )
            return
        reason = desk.say("Created by {creator}, who felt: {mood}", creator=creator, mood=thought)
        # It is born with the model that imagined it.
        profile = replace(profile, model=parent.profile.model)
        desk.storage.agents.add(profile, desk.clock(), reason, parent.id)
        desk.live.saved()

    async def _remember(self, agent: Agent) -> None:
        self._desk.live.enter(Phase.REMEMBERING)
        prompt = prompts.memory_prompt(agent, self._experience(agent, REMEMBER_EVERY))
        memory = await self._desk.generator.generate(prompt)
        if memory:
            self._desk.storage.agents.set_memory(agent.id, memory)

    async def _reflect(self, agent: Agent) -> None:
        self._desk.live.enter(Phase.REFLECTING)
        prompt = prompts.reflection_prompt(agent, self._experience(agent, REFLECT_EVERY))
        change = prompts.parse_reflection(await self._desk.generator.generate(prompt))
        if change:
            self._desk.record(agent, LifeEventKind.CHANGE, change.summary, change.persona)

    def _experience(self, agent: Agent, posts: int) -> Experience:
        """The topics of its latest posts, its private chats and what happened to it."""
        storage = self._desk.storage
        topic_ids = list(dict.fromkeys(agent.recent_topic_ids[:posts]))[:TOPICS_REVISITED]
        return Experience(
            topics=[
                (storage.topics.get(id).title, storage.topics.posts(id))
                for id in reversed(topic_ids)
            ],
            chats=[
                (community.name, storage.communities.messages(community.id))
                for community in storage.communities.list()
                if community.member(agent.id)
            ],
            events=[e for e in storage.agents.events(agent.id) if e.kind in LIVED][
                -EVENTS_RECALLED:
            ],
        )
