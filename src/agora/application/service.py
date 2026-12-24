"""What the user can see and do on the forum."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from agora.application.engine import ForumEngine
from agora.application.faq import faq
from agora.application.interview import Interview
from agora.application.live import LiveStatus, Place
from agora.application.ports import (
    Event,
    EventKind,
    EventPublisher,
    LanguageModel,
    ModelInfo,
    Preferences,
    SavePoint,
    SavePoints,
)
from agora.application.study_forum import StudyForum, Subject
from agora.application.translation import explain
from agora.application.turn.code_game import CodeGame, can_play, teams
from agora.application.turn.desk import Desk
from agora.application.turn.energy import Energy
from agora.application.turn.society import Society
from agora.domain.actions import Action
from agora.domain.communities import Community, CommunityRules, Invite, Message, Role
from agora.domain.energy import START, Mode
from agora.domain.entities import (
    Agent,
    AgentProfile,
    ForumError,
    Language,
    LifeEvent,
    LifeEventKind,
    NotFoundError,
    Post,
    Report,
    Topic,
    TopicKind,
    ValidationError,
    Verbosity,
    required_text,
    topic_title,
)
from agora.domain.goals import Goal
from agora.domain.languages import Generation, Pace, Round, Word, WordLife, generations, tokens
from agora.domain.policies import highest_boredom
from agora.domain.safety import ensure_adults_only
from agora.domain.tools import ToolInfo, ToolUse
from agora.domain.workshop import Artifact


@dataclass(frozen=True)
class RoundView:
    """A round with its scenes in words."""

    round: Round
    scene: str
    guess: str
    stolen_guess: str


@dataclass(frozen=True)
class LanguageView:
    words: Sequence[WordLife]
    generations: Sequence[Generation]
    rounds: Sequence[RoundView]


@dataclass(frozen=True)
class Snapshot:
    live: LiveStatus
    agents: Sequence[Agent]
    boredom: dict[int, float]  # per agent
    topics: Sequence[Topic]
    interviews: dict[int, int]  # messages exchanged with each agent
    communities: Sequence[Community]
    invites: Sequence[Invite]
    goals: Sequence[Goal]
    artifacts: Sequence[Artifact]
    tools: Sequence[ToolInfo]
    tool_uses: dict[str, int]
    rivals: frozenset[int]
    code_rounds: dict[int, int]  # per community
    reports: Sequence[Report]
    preferences: Preferences
    model: str


class ForumService:
    def __init__(
        self,
        desk: Desk,
        society: Society,
        game: CodeGame,
        study_forum: StudyForum,
        interview: Interview,
        engine: ForumEngine,
        save_points: SavePoints,
        publisher: EventPublisher,
        model: LanguageModel,
    ) -> None:
        self._storage = desk.storage
        self._desk = desk
        self._society = society
        self._game = game
        self._energy = Energy(desk)
        self._study_forum = study_forum
        self._interview = interview
        self._engine = engine
        self._save_points = save_points
        self._publisher = publisher
        self._model = model

    def explain(self, error: ForumError) -> str:
        return explain(self._storage.preferences.get().language, error)

    @property
    def live(self) -> LiveStatus:
        return self._desk.live.status

    def snapshot(self) -> Snapshot:
        storage = self._storage
        agents, preferences = storage.agents.list(), storage.preferences.get()
        return Snapshot(
            live=self.live,
            agents=agents,
            boredom={a.id: highest_boredom(a, self._desk.rules) for a in agents},
            topics=storage.topics.list(),
            interviews=storage.interviews.counts(),
            communities=storage.communities.list(),
            invites=storage.communities.invites(),
            goals=storage.goals.list(),
            artifacts=storage.workshop.artifacts(),
            tools=self._desk.toolbox.all,
            tool_uses=storage.tool_log.counts(),
            rivals=storage.languages.rivals(),
            code_rounds=storage.languages.counts(),
            reports=storage.reports.list(),
            preferences=preferences,
            model=preferences.model or self._model.name,
        )

    def faq(self) -> list[dict[str, Any]]:
        return faq(self._storage.preferences.get().language, self._desk.rules)

    # Agents

    def add_agent(self, profile: AgentProfile) -> int:
        ensure_adults_only(profile.persona)
        self._require_free_name(profile.name)
        agent_id = self._storage.agents.add(
            profile, self._desk.clock(), self._desk.say("Added by you.")
        )
        self._forum_changed()
        return agent_id

    def update_agent(self, agent_id: int, profile: AgentProfile) -> None:
        ensure_adults_only(profile.persona, profile.memory)
        before = self._storage.agents.get(agent_id)
        if profile.name != before.profile.name:
            self._require_free_name(profile.name, before.profile.name)
        self._storage.agents.update(agent_id, profile)
        if profile.persona != before.profile.persona:
            after = self._storage.agents.get(agent_id)
            text = self._desk.say("You edited the persona.")
            self._desk.record(after, LifeEventKind.EDIT, text, profile.persona)
        self._forum_changed()

    def set_agent_active(self, agent_id: int, active: bool) -> None:
        self._storage.agents.set_active(agent_id, active)
        if not active:
            self._engine.interrupt_agent(agent_id)
        self._forum_changed()

    def set_agent_model(self, agent_id: int, model: str) -> None:
        """An empty name goes back to the default one. Counts from its next text on."""
        self._storage.agents.set_model(agent_id, model)
        self._forum_changed()

    def delete_agent(self, agent_id: int) -> None:
        self._storage.agents.get(agent_id)
        self._engine.interrupt_agent(agent_id)
        self._society.remove_everywhere(agent_id)
        self._storage.agents.delete(agent_id)
        self._forum_changed()

    def ask_to_speak(self, agent_id: int) -> None:
        self._storage.agents.get(agent_id)
        self._engine.request_turn(agent_id)

    def history(self, agent_id: int) -> Sequence[LifeEvent]:
        self._storage.agents.get(agent_id)
        return self._storage.agents.events(agent_id)

    # Private conversations with one agent

    def interview(self, agent_id: int) -> Sequence[Message]:
        self._storage.agents.get(agent_id)
        return self._storage.interviews.messages(agent_id)

    def ask(self, agent_id: int, question: str) -> None:
        self._interview.ask(agent_id, question)
        self._forum_changed()
        self._engine.request_answer(agent_id)

    def clear_interview(self, agent_id: int) -> None:
        self._storage.agents.get(agent_id)
        self._engine.interrupt_place(Place.INTERVIEW, agent_id)
        self._storage.interviews.clear(agent_id)
        self._forum_changed()

    # Topics

    def search_topics(self, query: str) -> Sequence[int]:
        """The topics with every word of the query in the title, the posts or the authors."""
        words = _plain(query).split()
        texts = {t.id: [t.title] for t in self._storage.topics.list()}
        for item in self._storage.topics.posts_everywhere():
            texts[item.topic_id] += [item.post.author, item.post.text]
        plain = {id: _plain(" ".join(parts)) for id, parts in texts.items()}
        return [id for id, text in plain.items() if all(word in text for word in words)]

    def posts(self, topic_id: int) -> Sequence[Post]:
        self._storage.topics.get(topic_id)
        return self._storage.topics.posts(topic_id)

    def open_topic(self, title: str, text: str) -> int:
        ensure_adults_only(title, text)
        post = self._user_post(text)
        topic_id = self._storage.topics.add(topic_title(title), post, TopicKind.DISCUSSION)
        self._forum_changed()
        return topic_id

    def reply(self, topic_id: int, text: str) -> None:
        """Whoever is answered gains energy, as with the replies of the agents."""
        ensure_adults_only(text)
        before = self.posts(topic_id)
        self._storage.topics.add_post(topic_id, self._user_post(text))
        self._energy.reward(before[-1].agent_id)
        self._forum_changed()

    def delete_topic(self, topic_id: int) -> None:
        self._storage.topics.delete(topic_id)
        self._engine.interrupt_place(Place.TOPIC, topic_id)
        self._forum_changed()

    # Communities and library

    def messages(self, community_id: int) -> Sequence[Message]:
        self._storage.communities.get(community_id)
        return self._storage.communities.messages(community_id)

    def create_community(self, name: str, purpose: str, members: Mapping[int, Role]) -> int:
        ensure_adults_only(name, purpose)
        community_id = self._society.create(name, purpose, members)
        self._forum_changed()
        return community_id

    def set_community_rules(self, rules: CommunityRules) -> None:
        self._change_preferences(communities=rules)

    def delete_community(self, community_id: int) -> None:
        self._storage.communities.delete(community_id)
        self._engine.interrupt_place(Place.COMMUNITY, community_id)
        self._forum_changed()

    def artifact(self, artifact_id: int) -> Artifact:
        return self._storage.workshop.artifact(artifact_id)

    def delete_artifact(self, artifact_id: int) -> None:
        self._storage.workshop.delete_artifact(artifact_id)
        self._forum_changed()

    # Languages

    def set_rivalry(self, pace: Pace, community_ids: Sequence[int]) -> None:
        """Without a pace the game stops, but the languages stay."""
        if pace is not Pace.OFF:
            if len(set(community_ids)) != 2:
                raise ValidationError("Choose two different communities.")
            chosen = [self._storage.communities.get(id) for id in community_ids]
            if not can_play(teams(chosen, self._storage.agents.list())):
                raise ValidationError(
                    "Each community needs two active members who are not in the other one."
                )
            self._storage.languages.set_rivals(community_ids)
        self._change_preferences(language_pace=pace)

    def language(self, community_id: int) -> LanguageView:
        self._storage.communities.get(community_id)
        rounds = self._storage.languages.rounds(community_id)
        words = self._storage.languages.words(community_id)
        describe = self._game.describe
        return LanguageView(
            [self._life(word, rounds, community_id) for word in words],
            generations(rounds, words),
            [
                RoundView(
                    r,
                    describe(r.scene),
                    describe(r.guess) if r.guess else "",
                    describe(r.stolen_guess) if r.stolen_guess else "",
                )
                for r in rounds
            ],
        )

    def _life(self, word: Word, rounds: Sequence[Round], community_id: int) -> WordLife:
        texts = [
            (item.post.created_at, item.post.text)
            for item in self._storage.topics.posts_everywhere()
        ] + [(m.created_at, m.text) for m in self._storage.communities.messages(community_id)]
        written = [at for at, text in texts if word.word in tokens(text)]
        senders = [r.sender_id for r in rounds if word.word in tokens(r.message)]
        return WordLife(
            word,
            uses=len(senders),
            users=len(set(senders)),
            outside=sum(at >= word.created_at for at in written),
            invented=not any(at < word.created_at for at in written),
        )

    # Goals

    def add_goal(self, name: str, description: str, favors: frozenset[Action]) -> int:
        ensure_adults_only(name, description)
        author = self._storage.preferences.get().user_name
        goal = Goal(name, description, favors, author)
        if goal.name.casefold() in {g.name.casefold() for g in self._storage.goals.list()}:
            raise ValidationError("There is already a goal called {name}.", name=goal.name)
        goal_id = self._storage.goals.add(goal)
        self._forum_changed()
        return goal_id

    def set_goal_enabled(self, goal_id: int, enabled: bool) -> None:
        """Whoever followed a disabled goal chooses another in the next turn."""
        self._storage.goals.set_enabled(goal_id, enabled)
        self._forum_changed()

    def delete_goal(self, goal_id: int) -> None:
        self._storage.goals.delete(goal_id)
        self._forum_changed()

    def assign_goal(self, agent_id: int, goal_id: int | None) -> None:
        """An agent does not change a goal given by the user. Without one, it chooses again."""
        agent = self._storage.agents.get(agent_id)
        goals = self._storage.goals.list()
        self._engine.interrupt_agent(agent_id)  # it may be choosing one right now
        if goal_id is None:
            self._storage.goals.unfollow(agent_id)
        else:
            goal = next((g for g in goals if g.id == goal_id), None)
            if goal is None:
                raise NotFoundError("This goal no longer exists.")
            if not goal.enabled:
                raise ValidationError("The goal {name} is disabled.", name=goal.name)
            self._storage.goals.follow(goal_id, agent_id, given_by_user=True)
            text = self._desk.say(
                "“{name}”: {description} Given by the owner of the forum.",
                name=goal.name,
                description=goal.description,
            )
            self._desk.record(agent, LifeEventKind.GOAL, text)
        self._forum_changed()

    # Tools

    def tool_uses(self, tool: str) -> Sequence[ToolUse]:
        self._require_tool(tool)
        return self._storage.tool_log.list(tool)

    def set_tool_enabled(self, tool: str, enabled: bool) -> None:
        self._require_tool(tool)
        disabled = self._storage.preferences.get().disabled_tools
        self._change_preferences(disabled_tools=disabled - {tool} if enabled else disabled | {tool})

    # Anthropologist

    def report(self, report_id: int) -> Report:
        return self._storage.reports.get(report_id)

    def request_study(
        self, subject: Subject, subject_id: int | None, until_post: int | None, question: str
    ) -> None:
        ensure_adults_only(question)
        request = self._study_forum.prepare(subject, subject_id, until_post, question)
        self._engine.request_study(request)

    def delete_report(self, report_id: int) -> None:
        self._storage.reports.delete(report_id)
        self._forum_changed()

    # Preferences

    def set_verbosity(self, verbosity: Verbosity) -> None:
        self._change_preferences(verbosity=verbosity)

    def set_language(self, language: Language) -> None:
        """What is already written stays as it is; the agents switch from the next turn on."""
        self._change_preferences(language=language)

    def set_model(self, model: str) -> None:
        """For the anthropologist and for the agents without a model of their own."""
        self._change_preferences(model=model)

    async def models(self) -> Sequence[ModelInfo]:
        return await self._model.installed()

    def set_mode(self, mode: Mode) -> None:
        """Everybody enters a competition with the same energy."""
        if mode is Mode.COMPETITIVE and self._storage.preferences.get().mode is Mode.FREE:
            self._storage.agents.reset_energy(START)
        self._change_preferences(mode=mode)

    def set_pause(self, seconds: int) -> None:
        self._change_preferences(pause_seconds=seconds)

    def set_user_name(self, name: str) -> None:
        name = required_text(name, "your name", 40)
        self._require_free_name(name, self._storage.preferences.get().user_name)
        self._change_preferences(user_name=name)

    # Starting over and going back

    def start_over(self) -> None:
        self._engine.stop()
        self._storage.start_over(
            self._desk.clock(), self._desk.say("Started over, with no memory.")
        )
        self._forum_changed()

    def save_points(self) -> Sequence[SavePoint]:
        return self._save_points.list()

    def save(self, name: str) -> None:
        self._save_points.save(required_text(name, "the name", 80), self._desk.clock())

    def restore(self, save_id: str) -> None:
        """Saves the current state before going back, so that nothing is lost."""
        target = next((p for p in self._save_points.list() if p.id == save_id), None)
        if target is None:
            raise NotFoundError("This save point no longer exists.")
        self._engine.stop()
        if self._storage.topics.list():
            self.save(self._desk.say("Before going back to “{name}”", name=target.name)[:80])
        self._save_points.restore(save_id)
        self._forum_changed()

    def delete_save_point(self, save_id: str) -> None:
        self._save_points.delete(save_id)

    def _user_post(self, text: str) -> Post:
        return Post(self._storage.preferences.get().user_name, text, self._desk.clock())

    def _change_preferences(self, **changes: object) -> None:
        current = self._storage.preferences.get()
        self._storage.preferences.save(replace(current, **changes))  # type: ignore[arg-type]
        self._forum_changed()

    def _require_tool(self, name: str) -> None:
        if name not in {tool.name for tool in self._desk.toolbox.all}:
            raise NotFoundError("This tool does not exist.")

    def _require_free_name(self, name: str, current: str = "") -> None:
        """Agents refer to each other, and to the user, by name."""
        taken = {a.profile.name.casefold() for a in self._storage.agents.list()}
        taken.add(self._storage.preferences.get().user_name.casefold())
        if name.casefold() in taken - {current.casefold()}:
            raise ValidationError("Somebody is already called {name}.", name=name)

    def _forum_changed(self) -> None:
        self._publisher.publish(Event(EventKind.FORUM))
        self._engine.notify()


def _plain(text: str) -> str:
    """Without case or accents, so that "praca" finds "Praça"."""
    letters = unicodedata.normalize("NFD", text.casefold())
    return re.sub(r"[\u0300-\u036f]", "", letters)
