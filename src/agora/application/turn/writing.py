"""Writing: topics, replies and private messages."""

from agora.application.live import Place
from agora.application.ports import Prompt
from agora.application.prompts import turn as prompts
from agora.application.prompts.common import Writing
from agora.application.prompts.languages import chat_words
from agora.application.turn.desk import Desk
from agora.application.turn.energy import Energy
from agora.domain.actions import Action
from agora.domain.communities import Community, Message
from agora.domain.energy import COST
from agora.domain.entities import Agent, Post, Topic, TopicKind, Verbosity
from agora.domain.policies import talkable
from agora.domain.tools import ToolUse


class Writer:
    def __init__(self, desk: Desk, energy: Energy) -> None:
        self._desk = desk
        self._energy = energy

    async def reply(
        self, agent: Agent, topic: Topic, research: ToolUse | None, length: Verbosity
    ) -> None:
        desk = self._desk
        desk.live.start_writing(Place.TOPIC, topic.title, topic.id)
        posts = desk.storage.topics.posts(topic.id)
        cost = COST[Action.REPLY]
        supportable = self._energy.candidates(agent, [p.agent_id for p in posts], cost)
        prompt = prompts.reply_prompt(
            agent,
            topic,
            posts,
            research,
            length,
            desk.rng,
            standing=self._energy.standing(agent),
            supportable=list(supportable),
        )
        writing = await desk.generator.write(prompt, agent.profile.name)
        post_id = desk.storage.topics.add_post(topic.id, self._post(agent, writing))
        desk.credit(research, post_id=post_id)
        self._energy.reward(posts[-1].agent_id)
        self._energy.support(agent, writing.supports, supportable)
        desk.live.saved()

    async def discuss(self, agent: Agent, research: ToolUse | None, length: Verbosity) -> None:
        topics = self._desk.storage.topics.list()
        prompt = prompts.discussion_prompt(agent, topics, research, length)
        await self._open(agent, prompt, TopicKind.DISCUSSION, research)

    async def tell_story(self, agent: Agent, length: Verbosity) -> None:
        prompt = prompts.story_prompt(agent, self._desk.storage.topics.list(), length)
        await self._open(agent, prompt, TopicKind.STORY)

    async def talk(self, agent: Agent, research: ToolUse | None, length: Verbosity) -> None:
        desk = self._desk
        community = desk.rng.choice(talkable(agent, desk.storage.communities.list()))
        desk.live.start_writing(Place.COMMUNITY, community.name, community.id)
        messages = desk.storage.communities.messages(community.id)
        supportable = self._energy.candidates(agent, [m.agent_id for m in community.members])
        prompt = prompts.message_prompt(
            agent,
            community,
            messages,
            research,
            length,
            standing=self._energy.standing(agent),
            supportable=list(supportable),
            words=self._words(community),
        )
        writing = await desk.generator.write(prompt, agent.profile.name)
        message = Message(agent.profile.name, writing.text, desk.clock(), agent.id, writing.thought)
        message_id = desk.storage.communities.add_message(community.id, message)
        desk.credit(research, message_id=message_id)
        self._energy.support(agent, writing.supports, supportable)
        desk.live.saved()

    def _words(self, community: Community) -> str:
        """The language of the community, if it is playing the game that creates one."""
        storage = self._desk.storage
        rivals = storage.languages.rivals()
        if community.id not in rivals:
            return ""
        others = [c.name for c in storage.communities.list() if c.id in rivals - {community.id}]
        words = [w for w in storage.languages.words(community.id) if w.forgotten_at is None]
        return chat_words(words, others[0]) if others else ""

    async def _open(
        self, agent: Agent, prompt: Prompt, kind: TopicKind, research: ToolUse | None = None
    ) -> None:
        desk = self._desk
        title = desk.say("a personal story" if kind is TopicKind.STORY else "a new topic")
        desk.live.start_writing(Place.TOPIC, title)
        writing = await desk.generator.write(prompt, agent.profile.name)
        # Without a title, the first words of the text will do.
        name = writing.title or " ".join(writing.text.split()[:8])[:120]
        topic_id = desk.storage.topics.add(name, self._post(agent, writing), kind)
        desk.credit(research, post_id=desk.storage.topics.posts(topic_id)[0].id)
        desk.live.saved()

    def _post(self, agent: Agent, writing: Writing) -> Post:
        return Post(agent.profile.name, writing.text, self._desk.clock(), agent.id, writing.thought)
