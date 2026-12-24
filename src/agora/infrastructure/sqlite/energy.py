import sqlite3
from collections.abc import Sequence

from agora.domain.energy import EnergyChange, Gift


class SqliteEnergy:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def add_change(self, change: EnergyChange) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO energy_changes (agent_id, created_at, before, after) "
                "VALUES (?, ?, ?, ?)",
                (change.agent_id, change.at, change.before, change.after),
            )

    def changes(self) -> Sequence[EnergyChange]:
        rows = self._db.execute("SELECT * FROM energy_changes ORDER BY id")
        return [EnergyChange(r["agent_id"], r["created_at"], r["before"], r["after"]) for r in rows]

    def add_gift(self, gift: Gift) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO energy_gifts (giver_id, receiver_id, created_at, amount) "
                "VALUES (?, ?, ?, ?)",
                (gift.giver_id, gift.receiver_id, gift.at, gift.amount),
            )

    def gifts(self) -> Sequence[Gift]:
        rows = self._db.execute("SELECT * FROM energy_gifts ORDER BY id")
        return [Gift(r["giver_id"], r["receiver_id"], r["created_at"], r["amount"]) for r in rows]
