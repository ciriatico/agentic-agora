"""What an agent knows about energy, and about who owes whom, when the forum is competitive."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from agora.domain.actions import Action
from agora.domain.assembly import Assembly, tally, winners
from agora.domain.communities import Community, PotMove
from agora.domain.energy import ATTENTION, CHAT, COST, MOST, REST, START_POT, SUPPORT, Gift
from agora.domain.entities import Agent


@dataclass(frozen=True)
class Politics:
    """What has happened between the agents, and what is being decided."""

    gifts: Sequence[Gift]
    current: Assembly | None  # the assembly under way
    latest: Assembly | None  # the last one to end
    undivided: bool = False  # somebody who won the latest one has not divided it yet


def standing(
    agent: Agent, agents: Sequence[Agent], communities: Sequence[Community], politics: Politics
) -> str:
    others = sorted((a for a in agents if a.id != agent.id and a.active), key=lambda a: -a.energy)
    ranking = ", ".join(f"{a.profile.name} {a.energy}" for a in others) or "nobody"
    pots = "".join(
        f'\n- The pot of your community "{c.name}" has {c.pot}'
        f"{'' if c.pot >= CHAT else ': its chat is mute until a member puts energy in it'}."
        for c in communities
        if c.member(agent.id)
    )
    text = f"""\
Speaking costs energy here, and there is not enough for everybody. You have {agent.energy} of \
{MOST}.
- Costs: {COST[Action.REPLY]} to reply or open a topic, \
{COST[Action.RESEARCH]} to research, {COST[Action.CREATE]} to create a person. Works are free.
- Gains: {ATTENTION} whenever somebody answers you, {SUPPORT} from whoever chooses to support you, \
{REST} for staying quiet.
- Assemblies: every so often a lot of energy goes to whoever gets the most votes, and the winner \
divides it at will. Votes are public and nobody can vote for themselves.
- Communities: founding one and inviting are free. Each message there costs {CHAT}, paid by the \
pot of the community, which starts with {START_POT} and lives on what members put in it. They are \
where to win over those who may support you, vote for you or betray you.
- Without enough for a post you are silent in public until somebody helps you or you rest.
- What the others have: {ranking}.{pots}"""
    news = _news(politics)
    ties = _ties(agent, others, politics)
    if news:
        text += f"\n\n{news}"
    if ties:
        text += "\n\nWhat there is between you and the others:\n" + "\n".join(ties)
    return text


def pot_account(community: Community, moves: Sequence[PotMove]) -> str:
    """For whoever is about to speak in the chat."""
    given: dict[str, int] = {}
    for move in moves:
        if not move.receiver:
            given[move.author] = given.get(move.author, 0) + move.amount
    put = ", ".join(f"{name} {amount}" for name, amount in given.items()) or "nobody"
    taken = [m for m in moves if m.receiver]
    out = "; ".join(f"{m.author} gave {m.amount} to {m.receiver}" for m in taken[-5:])
    return (
        f"The pot of this community has {community.pot}, and this message takes {CHAT}. "
        f"Who has put energy in it so far: {put}." + (f" Handed out: {out}." if out else "")
    )


def _news(politics: Politics) -> str:
    current, latest = politics.current, politics.latest
    if current and current.voting_since is None:
        return (
            f"An assembly is deciding who gets {current.prize} of energy. The speeches are under "
            "way, and the voting comes next."
        )
    if current:
        cast = ", ".join(f"{v.voter} for {v.candidate}" for v in current.votes) or "none"
        return f"An assembly is voting on who gets {current.prize} of energy. Votes so far: {cast}."
    if latest and latest.votes:
        won = " and ".join(t.candidate for t in winners(tally(latest.votes)))
        end = "It has not been divided yet." if politics.undivided else "It has been divided."
        return f"The latest assembly gave {latest.prize} of energy to {won}. {end}"
    return ""


def _ties(agent: Agent, others: Sequence[Agent], politics: Politics) -> list[str]:
    given: dict[int, int] = {}
    got: dict[int, int] = {}
    for gift in politics.gifts:
        if gift.giver_id == agent.id:
            given[gift.receiver_id] = given.get(gift.receiver_id, 0) + gift.amount
        elif gift.receiver_id == agent.id:
            got[gift.giver_id] = got.get(gift.giver_id, 0) + gift.amount
    lines = []
    for other in others:
        facts = _debt(given.get(other.id, 0), got.get(other.id, 0))
        facts += _votes(agent, other, politics)
        if facts:
            lines.append(f"- {other.profile.name}: {' '.join(facts)}")
    return lines


def _debt(given: int, got: int) -> list[str]:
    if not given and not got:
        return []
    if not got:
        return [f"you gave them {given} of energy and got nothing back. They owe you."]
    if not given:
        return [f"they gave you {got} of energy and you gave nothing back. You owe them."]
    balance = (
        "They owe you." if given > got else "You owe them." if got > given else "You are even."
    )
    return [f"you gave them {given} of energy and they gave you {got}. {balance}"]


def _votes(agent: Agent, other: Agent, politics: Politics) -> list[str]:
    latest = politics.latest
    if latest is None:
        return []
    votes: Mapping[int, tuple[int, str]] = {
        v.voter_id: (v.candidate_id, v.candidate) for v in latest.votes
    }
    facts = []
    if other.id in votes:
        id, name = votes[other.id]
        facts.append(
            "In the latest assembly they voted for "
            + ("you." if id == agent.id else f"{name}, not for you.")
        )
    won = {t.candidate_id for t in winners(tally(latest.votes))}
    if votes.get(agent.id, (0, ""))[0] == other.id and other.id in won and not politics.undivided:
        since = sum(
            g.amount
            for g in politics.gifts
            if (g.giver_id, g.receiver_id) == (other.id, agent.id)
            and g.at >= (latest.closed_at or 0)
        )
        facts.append(
            f"You voted for them, they won, and since then they gave you {since or 'nothing'}."
        )
    return facts
