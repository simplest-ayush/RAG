"""Session-scoped memory that keeps only the most recent interaction pairs."""

from datetime import datetime, timezone

from app.core.database import Database
from app.models.domain import Interaction


class ConversationMemory:
    def __init__(self, database: Database, max_interactions: int = 4):
        self._db = database
        self.max_interactions = max_interactions

    def add(self, session_id: str, answer_id: str, question: str, answer: str) -> Interaction:
        """Store an interaction and delete any that fall outside the window."""
        now = datetime.now(timezone.utc).isoformat()
        with self._db.connect() as conn:
            conn.execute(
                "INSERT INTO interactions (session_id, answer_id, question, answer, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (session_id, answer_id, question, answer, now),
            )
            conn.execute(
                "INSERT INTO answers (answer_id, session_id, question, created_at)"
                " VALUES (?, ?, ?, ?)",
                (answer_id, session_id, question, now),
            )
            conn.execute(
                "DELETE FROM interactions WHERE session_id = ? AND id NOT IN ("
                " SELECT id FROM interactions WHERE session_id = ? ORDER BY id DESC LIMIT ?)",
                (session_id, session_id, self.max_interactions),
            )
        return Interaction(answer_id, question, answer, now)

    def recent(self, session_id: str) -> list[Interaction]:
        """Interactions still in the window, oldest first."""
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT answer_id, question, answer, created_at FROM interactions"
                " WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, self.max_interactions),
            ).fetchall()
        return [Interaction(**dict(row)) for row in reversed(rows)]

    def clear(self, session_id: str) -> int:
        """Forget the session. Feedback rows stay on record but stop influencing answers."""
        with self._db.connect() as conn:
            removed = conn.execute(
                "DELETE FROM interactions WHERE session_id = ?", (session_id,)
            ).rowcount
            conn.execute("DELETE FROM answers WHERE session_id = ?", (session_id,))
            conn.execute("UPDATE feedback SET active = 0 WHERE session_id = ?", (session_id,))
        return removed
