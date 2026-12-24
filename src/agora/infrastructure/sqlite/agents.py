import sqlite3
from collections.abc import Iterable, Sequence

from agora.domain.energy import MOST
from agora.domain.entities import (
    RECENT_POSTS,
    Agent,
    AgentProfile,
    LifeEvent,
    LifeEventKind,
    NotFoundError,
    Verbosity,
)
from agora.infrastructure.sqlite.database import new_id, require_change

GONE = "This agent no longer exists."

SELECT = f"""
SELECT a.*,
    (SELECT COUNT(*) FROM posts WHERE agent_id = a.id) AS post_count,
    (SELECT COUNT(*) FROM messages WHERE agent_id = a.id) AS message_count,
    (SELECT COUNT(*) FROM agents WHERE parent_id = a.id) AS child_count,
    (SELECT COUNT(*) FROM life_events WHERE agent_id = a.id AND kind = '{LifeEventKind.CHANGE}')
        AS change_count
FROM agents a
"""


class SqliteAgents:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def seed(self, profiles: Iterable[AgentProfile], at: float) -> None:
        """Creates the first members, only if this database never had agents."""
        ever = self._db.execute("SELECT 1 FROM sqlite_sequence WHERE name = 'agents'").fetchone()
        if ever is None:
            for profile in profiles:
                self.add(profile, at, "Founded the forum.")

    def list(self) -> Sequence[Agent]:
        return [self._agent(r) for r in self._db.execute(SELECT + "ORDER BY a.id")]

    def get(self, agent_id: int) -> Agent:
        row = self._db.execute(SELECT + "WHERE a.id = ?", (agent_id,)).fetchone()
        if row is None:
            raise NotFoundError(GONE)
        return self._agent(row)

    def add(
        self, profile: AgentProfile, at: float, reason: str, parent_id: int | None = None
    ) -> int:
        with self._db:
            agent_id = new_id(
                self._db.execute(
                    "INSERT INTO agents "
                    "(name, age, persona, temperature, memory, verbosity, model, parent_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (*_profile_values(profile), parent_id),
                )
            )
            birth = LifeEvent(
                agent_id, profile.name, LifeEventKind.BIRTH, reason, at, persona=profile.persona
            )
            self._insert_event(birth)
        return agent_id

    def update(self, agent_id: int, profile: AgentProfile) -> None:
        self._change(
            "UPDATE agents SET name = ?, age = ?, persona = ?, temperature = ?, memory = ?, "
            "verbosity = ?, model = ? WHERE id = ?",
            (*_profile_values(profile), agent_id),
        )

    def set_active(self, agent_id: int, active: bool) -> None:
        self._change("UPDATE agents SET active = ? WHERE id = ?", (active, agent_id))

    def set_model(self, agent_id: int, model: str) -> None:
        self._change("UPDATE agents SET model = ? WHERE id = ?", (model, agent_id))

    def set_memory(self, agent_id: int, memory: str) -> None:
        self._change("UPDATE agents SET memory = ? WHERE id = ?", (memory, agent_id))

    def change_energy(self, agent_id: int, amount: int) -> None:
        self._change(
            "UPDATE agents SET energy = MAX(0, MIN(?, energy + ?)) WHERE id = ?",
            (MOST, amount, agent_id),
        )

    def have_acted(self) -> bool:
        row = self._db.execute(
            "SELECT EXISTS (SELECT 1 FROM agents WHERE last_turn_at IS NOT NULL) "
            "OR EXISTS (SELECT 1 FROM posts WHERE agent_id IS NOT NULL) "
            "OR EXISTS (SELECT 1 FROM messages WHERE agent_id IS NOT NULL)"
        ).fetchone()
        return bool(row[0])

    def record_turn(self, agent_id: int, at: float) -> None:
        self._change("UPDATE agents SET last_turn_at = ? WHERE id = ?", (at, agent_id))

    def delete(self, agent_id: int) -> None:
        self._change("DELETE FROM agents WHERE id = ?", (agent_id,))

    def add_event(self, event: LifeEvent) -> None:
        """A change made by the agent also becomes its current persona."""
        with self._db:
            self._insert_event(event)
            if event.kind is LifeEventKind.CHANGE:
                self._db.execute(
                    "UPDATE agents SET persona = ? WHERE id = ?", (event.persona, event.agent_id)
                )

    def events(self, agent_id: int | None = None) -> Sequence[LifeEvent]:
        rows = self._db.execute(
            "SELECT * FROM life_events WHERE $agent IS NULL OR agent_id = $agent ORDER BY id",
            {"agent": agent_id},
        )
        return [
            LifeEvent(
                r["agent_id"],
                r["agent_name"],
                LifeEventKind(r["kind"]),
                r["text"],
                r["created_at"],
                r["post_count"],
                r["persona"],
            )
            for r in rows
        ]

    def _change(self, sql: str, values: tuple[object, ...]) -> None:
        with self._db:
            require_change(self._db.execute(sql, values), GONE)

    def _insert_event(self, e: LifeEvent) -> None:
        self._db.execute(
            "INSERT INTO life_events "
            "(agent_id, agent_name, kind, text, created_at, post_count, persona) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (e.agent_id, e.agent_name, e.kind, e.text, e.created_at, e.post_count, e.persona),
        )

    def _agent(self, row: sqlite3.Row) -> Agent:
        recent = self._db.execute(
            "SELECT topic_id FROM posts WHERE agent_id = ? ORDER BY id DESC LIMIT ?",
            (row["id"], RECENT_POSTS),
        )
        return Agent(
            id=row["id"],
            profile=AgentProfile(
                row["name"],
                row["age"],
                row["persona"],
                row["temperature"],
                row["memory"],
                Verbosity(row["verbosity"]) if row["verbosity"] else None,
                row["model"],
            ),
            active=bool(row["active"]),
            post_count=row["post_count"],
            last_turn_at=row["last_turn_at"],
            parent_id=row["parent_id"],
            child_count=row["child_count"],
            change_count=row["change_count"],
            message_count=row["message_count"],
            recent_topic_ids=tuple(r["topic_id"] for r in recent),
            energy=row["energy"],
        )


def _profile_values(p: AgentProfile) -> tuple[str, int, str, float, str, Verbosity | None, str]:
    return p.name, p.age, p.persona, p.temperature, p.memory, p.verbosity, p.model
