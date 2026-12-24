"""Use case: the user questions one agent in private.

Whatever is said stays in the conversation: it does not reach the agent's memory, its persona or the
forum. Asking an agent what it believes should not change what it believes.
"""

from agora.application.live import Place
from agora.application.prompts import interview as prompts
from agora.application.prompts.interview import Background
from agora.application.turn.desk import Desk
from agora.domain.communities import Message
from agora.domain.entities import Agent, LifeEventKind, Verbosity
from agora.domain.safety import BlockedContentError, ensure_adults_only

POSTS_RECALLED = 8
MESSAGES_RECALLED = 3  # of each community


class Interview:
    def __init__(self, desk: Desk) -> None:
        self._desk = desk

    def ask(self, agent_id: int, question: str) -> None:
        ensure_adults_only(question)
        self._desk.storage.agents.get(agent_id)
        host = self._desk.storage.preferences.get().user_name
        self._desk.storage.interviews.add(agent_id, Message(host, question, self._desk.clock()))

    async def answer(self, agent: Agent) -> None:
        desk, name = self._desk, agent.profile.name
        messages = desk.storage.interviews.messages(agent.id)
        if not messages or messages[-1].agent_id is not None:
            return  # erased, or already answered
        desk.live.start_turn(agent.id)
        desk.live.start_writing(Place.INTERVIEW, name, agent.id)
        preferences = desk.storage.preferences.get()
        length = agent.profile.verbosity or preferences.verbosity
        prompt = prompts.interview_prompt(
            agent,
            preferences.user_name,
            self._background(agent),
            messages,
            Verbosity.MEDIUM if length is Verbosity.FREE else length,
        )
        try:
            writing = await desk.generator.write(prompt, name)
        except BlockedContentError:
            text = desk.say("Generated a text that mentioned minors.")
            desk.record(agent, LifeEventKind.BLOCKED, text)
            raise
        desk.storage.interviews.add(
            agent.id, Message(name, writing.text, desk.clock(), agent.id, writing.thought)
        )
        desk.live.saved()

    def _background(self, agent: Agent) -> Background:
        storage = self._desk.storage
        goals = storage.goals.list()
        return Background(
            goal=next((g for g in goals if g.follower(agent.id)), None),
            posts=storage.topics.posts_everywhere(agent.id)[-POSTS_RECALLED:],
            communities=[
                (community, storage.communities.messages(community.id)[-MESSAGES_RECALLED:])
                for community in storage.communities.list()
                if community.member(agent.id)
            ],
            works=[
                a.title
                for a in storage.workshop.artifacts()
                if a.is_by(agent.id, agent.profile.name)
            ],
        )
