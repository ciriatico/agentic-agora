"""Lookup tools the agents can use."""

from dataclasses import dataclass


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
