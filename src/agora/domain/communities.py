"""Communities: groups with a private chat, invitations and administrators."""

from dataclasses import dataclass
from enum import StrEnum

from agora.domain.entities import required_text


class Frequency(StrEnum):
    """How much agents are inclined to do something."""

    NEVER = "never"
    RARELY = "rarely"
    SOMETIMES = "sometimes"
    OFTEN = "often"


@dataclass(frozen=True)
class CommunityRules:
    """The limits agents live under. The user can change them, and is not bound by them."""

    founding: Frequency = Frequency.SOMETIMES
    acts_before_founding: int = 2  # posts and messages of its own
    max_communities: int = 5
    communities_per_agent: int = 3
    max_members: int = 8
    parts_per_work: int = 4  # of the works that members write together


class Role(StrEnum):
    ADMIN = "admin"
    MEMBER = "member"


@dataclass(frozen=True)
class Member:
    agent_id: int
    name: str
    role: Role
    joined_at: float


@dataclass(frozen=True)
class JointWork:
    """A work that members are writing in turns, one part each."""

    id: int
    title: str
    kind: str
    project: str
    parts: int  # how many it will have
    written: int
    last_agent_id: int | None  # who wrote the latest part


@dataclass(frozen=True)
class Community:
    id: int
    name: str
    purpose: str
    members: tuple[Member, ...]  # from oldest to newest
    message_count: int = 0
    last_agent_id: int | None = None
    work: JointWork | None = None  # the one under way
    pot: int = 0  # energy of all; only counts when the forum is competitive

    def member(self, agent_id: int) -> Member | None:
        return next((m for m in self.members if m.agent_id == agent_id), None)

    def is_admin(self, agent_id: int) -> bool:
        member = self.member(agent_id)
        return member is not None and member.role is Role.ADMIN

    @property
    def admins(self) -> tuple[Member, ...]:
        return tuple(m for m in self.members if m.role is Role.ADMIN)


@dataclass(frozen=True)
class PotMove:
    """Energy a member put in the pot or, with a receiver, that somebody in command took out."""

    author: str
    amount: int
    at: float
    receiver: str = ""


@dataclass(frozen=True)
class Invite:
    id: int
    community_id: int
    inviter: str
    agent_id: int
    text: str


@dataclass(frozen=True)
class Message:
    author: str
    text: str
    created_at: float
    agent_id: int | None = None  # None: system notice
    thought: str = ""
    id: int | None = None
    work_id: int | None = None  # if it is a part of a joint work
    work_title: str = ""
    work_part: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "text", required_text(self.text, "the message", 8000))


class Power(StrEnum):
    EXPEL = "expel"
    PROMOTE = "promote"
    DEMOTE = "demote"
    HAND_OVER = "hand command to"


@dataclass(frozen=True)
class PowerMove:
    power: Power
    target: Member

    def __str__(self) -> str:
        return f"{self.power} {self.target.name}"


def power_moves(community: Community, agent_id: int) -> list[PowerMove]:
    """What an administrator can do with each of the other members."""
    if not community.is_admin(agent_id):
        return []
    moves = []
    for member in community.members:
        if member.agent_id == agent_id:
            continue
        moves.append(PowerMove(Power.EXPEL, member))
        if member.role is Role.ADMIN:
            moves.append(PowerMove(Power.DEMOTE, member))
        else:
            moves += [PowerMove(Power.PROMOTE, member), PowerMove(Power.HAND_OVER, member)]
    return moves


def successor(community: Community, leaving_id: int) -> Member | None:
    """Who takes over when the last administrator leaves: the oldest member."""
    remaining = [m for m in community.members if m.agent_id != leaving_id]
    if not remaining or any(m.role is Role.ADMIN for m in remaining):
        return None
    return remaining[0]
