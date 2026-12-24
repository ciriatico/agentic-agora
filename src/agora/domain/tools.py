"""Lookup tools the agents can use."""

from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True)
class ToolInfo:
    name: str  # what the agent calls it
    label: str
    description: str
    online: bool  # the query leaves this computer


@dataclass(frozen=True)
class ToolResult:
    title: str
    text: str
    url: str = ""


class Destination(StrEnum):
    TOPIC = "topic"
    COMMUNITY = "community"
    PROJECT = "project"  # the notes of a work not finished yet


@dataclass(frozen=True)
class UsedIn:
    """Where an agent wrote with the results in front of it."""

    kind: Destination
    id: int
    title: str
    item_id: int | None = None  # the post or message


@dataclass(frozen=True)
class ToolUse:
    agent_id: int
    agent_name: str
    tool: str
    query: str
    reason: str
    results: tuple[ToolResult, ...]
    created_at: float
    act_count: int  # how many acts the agent had
    error: str = ""
    id: int | None = None
    used_in: tuple[UsedIn, ...] = ()
