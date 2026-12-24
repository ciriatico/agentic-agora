"""What the agents write for the library."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Project:
    """A work in progress."""

    id: int
    agent_id: int
    text: str
    artifact_id: int | None = None  # the work gaining a chapter; None: a new work
    notes: tuple[str, ...] = ()  # progress so far


@dataclass(frozen=True)
class Artifact:
    title: str
    kind: str  # chosen by the author: story, book, manifesto...
    text: str
    author: str
    agent_id: int
    project: str
    created_at: float
    id: int | None = None
    chapters: int = 1
    community: str = ""  # of the authors, if it was written together

    def is_by(self, agent_id: int, name: str) -> bool:
        return self.agent_id == agent_id or (
            bool(self.community) and name in self.author.split(", ")
        )
