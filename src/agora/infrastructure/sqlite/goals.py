import sqlite3
from collections.abc import Iterable, Sequence

from agora.domain.actions import Action
from agora.domain.goals import Follower, Goal
from agora.infrastructure.sqlite.database import new_id, require_change

GONE = "This goal no longer exists."


class SqliteGoals:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def seed(self, goals: Iterable[Goal]) -> None:
        """Creates the first catalog, only if this database never had goals."""
        ever = self._db.execute("SELECT 1 FROM sqlite_sequence WHERE name = 'goals'").fetchone()
        if ever is None:
            for goal in goals:
                self.add(goal)

    def list(self) -> Sequence[Goal]:
        followers: dict[int, list[Follower]] = {}
        for row in self._db.execute("SELECT * FROM followers ORDER BY agent_id"):
            follower = Follower(row["agent_id"], bool(row["given_by_user"]))
            followers.setdefault(row["goal_id"], []).append(follower)
        return [
            Goal(
                r["name"],
                r["description"],
                frozenset(map(Action, r["favors"].split(","))),
                r["author"],
                r["agent_id"],
                bool(r["enabled"]),
                tuple(followers.get(r["id"], [])),
                r["id"],
            )
            for r in self._db.execute("SELECT * FROM goals ORDER BY id")
        ]

    def add(self, goal: Goal) -> int:
        with self._db:
            return new_id(
                self._db.execute(
                    "INSERT INTO goals (name, description, favors, author, agent_id) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        goal.name,
                        goal.description,
                        ",".join(sorted(goal.favors)),
                        goal.author,
                        goal.agent_id,
                    ),
                )
            )

    def set_enabled(self, goal_id: int, enabled: bool) -> None:
        with self._db:
            sql = "UPDATE goals SET enabled = ? WHERE id = ?"
            require_change(self._db.execute(sql, (enabled, goal_id)), GONE)
            if not enabled:
                self._db.execute("DELETE FROM followers WHERE goal_id = ?", (goal_id,))

    def delete(self, goal_id: int) -> None:
        with self._db:
            require_change(self._db.execute("DELETE FROM goals WHERE id = ?", (goal_id,)), GONE)

    def follow(self, goal_id: int, agent_id: int, given_by_user: bool) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO followers (agent_id, goal_id, given_by_user) "
                "VALUES (?, ?, ?)",
                (agent_id, goal_id, given_by_user),
            )

    def unfollow(self, agent_id: int) -> None:
        with self._db:
            self._db.execute("DELETE FROM followers WHERE agent_id = ?", (agent_id,))
