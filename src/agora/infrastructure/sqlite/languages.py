import sqlite3
from collections.abc import Sequence

from agora.domain.languages import Round, Scene, Word


class SqliteLanguages:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def rivals(self) -> frozenset[int]:
        return frozenset(r["community_id"] for r in self._db.execute("SELECT * FROM rivals"))

    def set_rivals(self, community_ids: Sequence[int]) -> None:
        with self._db:
            self._db.execute("DELETE FROM rivals")
            self._db.executemany("INSERT INTO rivals VALUES (?)", [(id,) for id in community_ids])

    def counts(self) -> dict[int, int]:
        rows = self._db.execute(
            "SELECT community_id, COUNT(*) AS n FROM code_rounds GROUP BY community_id"
        )
        return {r["community_id"]: r["n"] for r in rows}

    def rounds(self, community_id: int) -> Sequence[Round]:
        rows = self._db.execute(
            "SELECT * FROM code_rounds WHERE community_id = ? ORDER BY id", (community_id,)
        )
        return [_round(r) for r in rows]

    def add_round(self, played: Round) -> None:
        r = played
        with self._db:
            self._db.execute(
                "INSERT INTO code_rounds (community_id, sender_id, sender, receiver, rival, "
                "message, scene, guess, stolen_guess, thought, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    r.community_id,
                    r.sender_id,
                    r.sender,
                    r.receiver,
                    r.rival,
                    r.message,
                    str(r.scene),
                    str(r.guess or ""),
                    str(r.stolen_guess or ""),
                    r.thought,
                    r.created_at,
                ),
            )

    def words(self, community_id: int) -> Sequence[Word]:
        rows = self._db.execute(
            "SELECT * FROM code_words WHERE community_id = ? ORDER BY id", (community_id,)
        )
        return [
            Word(r["word"], r["meaning"], r["author"], r["created_at"], r["forgotten_at"])
            for r in rows
        ]

    def learn(self, community_id: int, word: str, meaning: str, author: str, at: float) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO code_words (community_id, word, meaning, author, created_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT (community_id, word) "
                "DO UPDATE SET meaning = excluded.meaning, forgotten_at = NULL",
                (community_id, word, meaning, author, at),
            )

    def forget(self, community_id: int, words: Sequence[str], at: float) -> None:
        with self._db:
            self._db.executemany(
                "UPDATE code_words SET forgotten_at = ? WHERE community_id = ? AND word = ?",
                [(at, community_id, word) for word in words],
            )


def _round(row: sqlite3.Row) -> Round:
    scene = Scene.parse(row["scene"])
    assert scene is not None
    return Round(
        row["community_id"],
        row["sender_id"],
        row["sender"],
        row["receiver"],
        row["rival"],
        row["message"],
        scene,
        Scene.parse(row["guess"]),
        Scene.parse(row["stolen_guess"]),
        row["thought"],
        row["created_at"],
        row["id"],
    )
