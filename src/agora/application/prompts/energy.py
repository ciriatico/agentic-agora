"""What an agent knows about energy when the forum is competitive."""

from collections.abc import Sequence

from agora.domain.actions import Action
from agora.domain.energy import ATTENTION, COST, MOST, REST, SUPPORT
from agora.domain.entities import Agent


def standing(agent: Agent, agents: Sequence[Agent]) -> str:
    others = sorted((a for a in agents if a.id != agent.id and a.active), key=lambda a: -a.energy)
    ranking = ", ".join(f"{a.profile.name} {a.energy}" for a in others) or "nobody"
    return f"""\
Speaking costs energy here, and there is not enough for everybody. You have {agent.energy} of \
{MOST}.
- Costs: {COST[Action.REPLY]} to reply or open a topic, \
{COST[Action.RESEARCH]} to research, {COST[Action.CREATE]} to create a person. Works are free.
- Communities are free too: founding one, inviting and talking there. They are the refuge of \
whoever is short of energy, and where to win over those who may support you.
- Gains: {ATTENTION} whenever somebody answers you, {SUPPORT} from whoever chooses to support you, \
{REST} for staying quiet.
- Without enough for a post you are silent in public until somebody helps you or you rest.
- What the others have: {ranking}."""
