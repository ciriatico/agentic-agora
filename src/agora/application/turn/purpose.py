"""The goal that drives each agent."""

from collections.abc import Sequence

from agora.application.live import Phase
from agora.application.prompts import goals as prompts
from agora.application.turn.desk import Desk
from agora.domain.entities import Agent, LifeEventKind
from agora.domain.goals import Goal, draw_goal, goal_of


class Purpose:
    def __init__(self, desk: Desk) -> None:
        self._desk = desk

    def of(self, agent: Agent) -> Goal | None:
        return goal_of(self._desk.storage.goals.list(), agent.id)

    async def choose(self, agent: Agent) -> None:
        """Takes up another goal: one from the catalog or one it invents.

        Asked whether it wants to invent one, the model never does; so a draw decides.
        """
        desk = self._desk
        desk.live.enter(Phase.CHOOSING)
        goals = desk.storage.goals.list()
        current = goal_of(goals, agent.id)
        options = [g for g in goals if g.enabled and g != current]
        may_invent = len(goals) < desk.rules.max_goals
        if may_invent and (not options or desk.rng.random() < desk.rules.invention_chance):
            await self._invent(agent, goals, current)
        elif options:
            await self._pick(agent, options, current)

    async def _pick(self, agent: Agent, options: Sequence[Goal], current: Goal | None) -> None:
        desk = self._desk
        raw = await desk.generator.generate(
            prompts.choice_prompt(agent, options, current, desk.rng)
        )
        desires, thought = prompts.parse_choice(raw, options)
        goal = draw_goal(desires, options, desk.rng)
        self._follow(agent, goal, goal.id, thought)

    async def _invent(self, agent: Agent, goals: Sequence[Goal], current: Goal | None) -> None:
        desk = self._desk
        prompt = prompts.invention_prompt(agent, goals, current, desk.rng)
        invention = prompts.parse_invention(await desk.generator.generate(prompt), agent)
        if invention is None:
            return
        goal, thought = invention
        goals = desk.storage.goals.list()
        if goal.name.casefold() in {g.name.casefold() for g in goals}:
            return
        self._follow(
            agent,
            goal,
            desk.storage.goals.add(goal),
            f"{thought} ({desk.say('Invented the goal.')})",
        )

    def _follow(self, agent: Agent, goal: Goal, goal_id: int, thought: str) -> None:
        self._desk.storage.goals.follow(goal_id, agent.id, given_by_user=False)
        text = self._desk.say(
            "“{name}”: {description} Thought: {thought}",
            name=goal.name,
            description=goal.description,
            thought=thought,
        )
        self._desk.record(agent, LifeEventKind.GOAL, text)
        self._desk.live.saved()
