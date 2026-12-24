"""Use case: an agent has the floor, decides what to do and does it."""

from agora.application.live import Draw, Phase
from agora.application.prompts import turn as prompts
from agora.application.prompts.turn import Decision, View
from agora.application.turn.assembly import Assemblies
from agora.application.turn.collaboration import Collaboration
from agora.application.turn.desk import Desk
from agora.application.turn.energy import Energy
from agora.application.turn.inner_life import InnerLife
from agora.application.turn.pots import Pots
from agora.application.turn.purpose import Purpose
from agora.application.turn.society import Society
from agora.application.turn.workshop import Workshop
from agora.application.turn.writing import Writer
from agora.domain.actions import Action
from agora.domain.energy import COST, affordable
from agora.domain.entities import Agent, ForumError, LifeEventKind, Verbosity
from agora.domain.goals import Goal
from agora.domain.policies import (
    POSTING,
    Situation,
    allowed_actions,
    boredom,
    draw_action,
    replyable_topics,
)
from agora.domain.safety import BlockedContentError

# What makes sense right after researching.
USES_RESEARCH = frozenset({Action.REPLY, Action.DISCUSS, Action.TALK, Action.WORK})


class TakeTurn:
    """Can be canceled at any time: each step is only stored once finished."""

    def __init__(
        self, desk: Desk, society: Society, energy: Energy, assemblies: Assemblies
    ) -> None:
        self._desk = desk
        self._society = society
        self._energy = energy
        self._assemblies = assemblies
        self._pots = Pots(desk, energy)
        self._writer = Writer(desk, energy)
        self._workshop = Workshop(desk)
        self._collaboration = Collaboration(desk, energy)
        self._purpose = Purpose(desk)
        self._inner_life = InnerLife(desk)

    async def execute(self, agent: Agent, *, must_post: bool = False) -> None:
        desk = self._desk
        desk.live.start_turn(agent.id)
        try:
            invite = None if must_post else self._society.invite_for(agent)
            if self._assemblies.calls(agent):
                await self._assemblies.attend(agent)
                # Spoken or voted: nothing that fails from here on gives it another chance.
                desk.storage.agents.record_turn(agent.id, desk.clock())
                await self._inner_life.after_turn(agent)
            elif invite:
                await self._society.answer(agent, invite)
            else:
                if not must_post and self._purpose.of(agent) is None:
                    await self._purpose.choose(agent)
                await self._act(agent, must_post)
                await self._inner_life.after_turn(agent)
        except BlockedContentError:
            desk.record(
                agent, LifeEventKind.BLOCKED, desk.say("Generated a text that mentioned minors.")
            )
        desk.storage.agents.record_turn(agent.id, desk.clock())
        self._assemblies.after_turn()

    async def _act(self, agent: Agent, must_post: bool) -> None:
        desk, goal = self._desk, self._purpose.of(agent)
        # Whoever the user asks to speak does so even without energy.
        situation = self._situation(agent, goal, competitive=self._energy.on and not must_post)
        allowed = allowed_actions(situation, desk.rules)
        if must_post:
            allowed &= POSTING
            if not allowed:
                raise ForumError("{name} has nowhere to post right now.", name=agent.profile.name)

        verbosity = agent.profile.verbosity or desk.storage.preferences.get().verbosity
        free = verbosity is Verbosity.FREE
        decision = await self._decide(agent, goal, allowed, choose_length=free)
        length = decision.length if free else verbosity

        action = self._draw(agent, goal, decision, allowed)
        if action is Action.RESEARCH:
            await self._workshop.research(agent, goal)
            self._energy.spend(agent, action)
            useful = allowed & USES_RESEARCH
            if self._energy.on:
                useful = affordable(useful, agent.energy - COST[Action.RESEARCH])
            action = self._draw(agent, goal, decision, useful)
        await self._perform(agent, action, decision, length)
        self._energy.spend(agent, action)

    def _draw(
        self, agent: Agent, goal: Goal | None, decision: Decision, allowed: frozenset[Action]
    ) -> Action:
        desires = decision.desires
        founding = self._desk.rules.communities.founding
        drawn = draw_action(
            desires,
            allowed,
            self._desk.rng,
            goal,
            founding,
            needs_allies=self._energy.needs_allies(agent),
        )
        wishes = sorted((a for a in desires if desires[a] > 0), key=lambda a: -desires[a])
        if drawn not in wishes:  # the goal, or the lack of choice, can bring something else
            wishes.append(drawn)
        self._desk.live.show_draw(Draw(agent.id, [a.value for a in wishes], drawn.value))
        return drawn

    async def _decide(
        self,
        agent: Agent,
        goal: Goal | None,
        allowed: frozenset[Action],
        *,
        choose_length: bool,
    ) -> Decision:
        storage, rules = self._desk.storage, self._desk.rules
        topics = storage.topics.list()
        replyable = replyable_topics(agent, topics, rules)
        view = View(
            replyable=replyable,
            boredom={t.id: boredom(agent, t.id, rules) for t in replyable},
            topics=topics,
            communities=[c for c in storage.communities.list() if c.member(agent.id)],
            artifacts=storage.workshop.artifacts(),
            goal=goal,
            project=storage.workshop.project(agent.id),
            standing=self._energy.standing(agent),
        )
        prompt = prompts.decision_prompt(
            agent, view, allowed, self._desk.rng, choose_length=choose_length
        )
        raw = await self._desk.generator.generate(prompt)
        return prompts.parse_decision(raw, replyable, self._desk.rng)

    async def _perform(
        self, agent: Agent, action: Action, decision: Decision, length: Verbosity
    ) -> None:
        research = self._workshop.fresh_research(agent)
        match action:
            case Action.REPLY:
                assert decision.topic is not None  # the action is only allowed if there is a topic
                await self._writer.reply(agent, decision.topic, research, length)
            case Action.DISCUSS:
                await self._writer.discuss(agent, research, length)
            case Action.STORY:
                await self._writer.tell_story(agent, length)
            case Action.TALK:
                await self._writer.talk(agent, research, length)
            case Action.WORK:
                await self._workshop.work(agent, self._purpose.of(agent))
            case Action.COWRITE:
                await self._collaboration.write(agent)
            case Action.PASS:
                reason = decision.mood or self._desk.say("Did not say why.")
                self._desk.record(agent, LifeEventKind.SILENCE, reason)
            case Action.FOUND:
                await self._society.found(agent)
            case Action.INVITE:
                await self._society.invite(agent)
            case Action.RULE:
                await self._society.rule(agent)
            case Action.FUND:
                await self._pots.fund(agent)
            case Action.ALLOCATE:
                await self._pots.hand_out(agent)
            case Action.LEAVE:
                await self._society.leave(agent)
            case Action.RETHINK:
                await self._purpose.choose(agent)
            case Action.CREATE:
                self._desk.live.enter(Phase.CREATING)
                await self._inner_life.create_agent(agent, decision.mood)

    def _situation(
        self, agent: Agent, goal: Goal | None, *, competitive: bool = False
    ) -> Situation:
        storage = self._desk.storage
        last = storage.tool_log.last(agent.id)
        follower = goal.follower(agent.id) if goal else None
        return Situation(
            agent=agent,
            topics=storage.topics.list(),
            communities=storage.communities.list(),
            agents=storage.agents.list(),
            invited=frozenset((i.community_id, i.agent_id) for i in storage.communities.invites()),
            has_tools=bool(self._desk.toolbox.enabled),
            acts_at_last_research=last.act_count if last else None,
            may_rethink=follower is not None and not follower.given_by_user,
            competitive=competitive,
        )
