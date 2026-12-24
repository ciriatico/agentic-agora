"""Storage on SQLite.

Queries are synchronous on purpose: the database is small and local, and each takes microseconds.
"""

import sqlite3

from agora.domain.energy import START
from agora.domain.entities import LifeEventKind
from agora.infrastructure.sqlite.agents import SqliteAgents
from agora.infrastructure.sqlite.assemblies import SqliteAssemblies
from agora.infrastructure.sqlite.communities import SqliteCommunities
from agora.infrastructure.sqlite.energy import SqliteEnergy
from agora.infrastructure.sqlite.goals import SqliteGoals
from agora.infrastructure.sqlite.interviews import SqliteInterviews
from agora.infrastructure.sqlite.records import SqlitePreferences, SqliteReports, SqliteToolLog
from agora.infrastructure.sqlite.topics import SqliteTopics
from agora.infrastructure.sqlite.workshop import SqliteWorkshop

HAPPENINGS = (
    "topics",
    "communities",
    "interviews",
    "followers",
    "projects",
    "artifacts",
    "tool_uses",
    "reports",
    "life_events",
    "energy_changes",
    "energy_gifts",
)  # posts, messages, members, invitations, notes and assemblies go by cascade


class SqliteStorage:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db
        self.agents = SqliteAgents(db)
        self.topics = SqliteTopics(db)
        self.communities = SqliteCommunities(db)
        self.interviews = SqliteInterviews(db)
        self.goals = SqliteGoals(db)
        self.workshop = SqliteWorkshop(db)
        self.tool_log = SqliteToolLog(db)
        self.energy = SqliteEnergy(db)
        self.assemblies = SqliteAssemblies(db)
        self.reports = SqliteReports(db)
        self.preferences = SqlitePreferences(db)

    def start_over(self, at: float, reason: str) -> None:
        with self._db:
            # Back to the last persona that was not the agent's own doing.
            self._db.execute(
                "UPDATE agents SET memory = '', last_turn_at = NULL, energy = ?, "
                "persona = COALESCE("
                "(SELECT persona FROM life_events WHERE agent_id = agents.id AND kind IN (?, ?) "
                "ORDER BY id DESC LIMIT 1), persona)",
                (START, LifeEventKind.BIRTH, LifeEventKind.EDIT),
            )
            for table in HAPPENINGS:
                self._db.execute(f"DELETE FROM {table}")
            self._db.execute("UPDATE assembly_wait SET turns = 0")
            self._db.execute("DELETE FROM goals WHERE agent_id IS NOT NULL")
            self._db.execute(
                "INSERT INTO life_events "
                "(agent_id, agent_name, kind, text, created_at, post_count, persona) "
                "SELECT id, name, ?, ?, ?, 0, persona FROM agents",
                (LifeEventKind.BIRTH, reason, at),
            )
