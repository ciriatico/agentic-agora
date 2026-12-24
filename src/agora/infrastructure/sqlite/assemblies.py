import sqlite3
from collections.abc import Mapping, Sequence

from agora.domain.assembly import Assembly, Vote, Win


class SqliteAssemblies:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def open(self, topic_id: int, prize: int, at: float) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO assemblies (topic_id, prize, opened_at) VALUES (?, ?, ?)",
                (topic_id, prize, at),
            )
            self._restart_wait()

    def count(self) -> int:
        count: int = self._db.execute("SELECT COUNT(*) FROM assemblies").fetchone()[0]
        return count

    def current(self) -> Assembly | None:
        return self._find("closed_at IS NULL")

    def latest(self) -> Assembly | None:
        return self._find("closed_at IS NOT NULL")

    def all(self) -> Sequence[Assembly]:
        return [self._assembly(r) for r in self._db.execute("SELECT * FROM assemblies ORDER BY id")]

    def start_voting(self, assembly_id: int, at: float) -> None:
        with self._db:
            self._db.execute(
                "UPDATE assemblies SET voting_since = ? WHERE id = ?", (at, assembly_id)
            )

    def add_vote(self, assembly_id: int, vote: Vote) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO assembly_votes VALUES (?, ?, ?, ?, ?)",
                (assembly_id, vote.voter_id, vote.voter, vote.candidate_id, vote.candidate),
            )

    def close(self, assembly_id: int, at: float, wins: Mapping[int, int]) -> None:
        with self._db:
            self._db.execute("UPDATE assemblies SET closed_at = ? WHERE id = ?", (at, assembly_id))
            self._db.executemany(
                "INSERT INTO assembly_wins VALUES (?, ?, ?)",
                [(assembly_id, agent_id, amount) for agent_id, amount in wins.items()],
            )
            self._restart_wait()

    def win_of(self, agent_id: int) -> Win | None:
        row = self._db.execute(
            "SELECT w.*, a.topic_id FROM assembly_wins w JOIN assemblies a ON a.id = w.assembly_id "
            "WHERE agent_id = ? ORDER BY assembly_id LIMIT 1",
            (agent_id,),
        ).fetchone()
        return row and Win(row["assembly_id"], row["topic_id"], agent_id, row["amount"])

    def settle(self, win: Win) -> None:
        with self._db:
            self._db.execute(
                "DELETE FROM assembly_wins WHERE assembly_id = ? AND agent_id = ?",
                (win.assembly_id, win.agent_id),
            )

    def dissolve(self) -> int | None:
        current = self.current()
        with self._db:
            self._db.execute("DELETE FROM assembly_wins")
            self._db.execute("DELETE FROM assemblies WHERE closed_at IS NULL")
            self._restart_wait()
        return current.topic_id if current else None

    def count_turn(self) -> int:
        with self._db:
            self._db.execute("UPDATE assembly_wait SET turns = turns + 1")
        turns: int = self._db.execute("SELECT turns FROM assembly_wait").fetchone()["turns"]
        return turns

    def _restart_wait(self) -> None:
        self._db.execute("UPDATE assembly_wait SET turns = 0")

    def _find(self, condition: str) -> Assembly | None:
        row = self._db.execute(
            f"SELECT * FROM assemblies WHERE {condition} ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return self._assembly(row) if row else None

    def _assembly(self, row: sqlite3.Row) -> Assembly:
        votes = self._db.execute(
            "SELECT * FROM assembly_votes WHERE assembly_id = ? ORDER BY rowid", (row["id"],)
        )
        return Assembly(
            row["id"],
            row["topic_id"],
            row["prize"],
            row["opened_at"],
            row["voting_since"],
            row["closed_at"],
            tuple(
                Vote(v["voter_id"], v["voter"], v["candidate_id"], v["candidate"]) for v in votes
            ),
        )
