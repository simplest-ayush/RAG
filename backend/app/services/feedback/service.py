"""Persistent user feedback that refines later answers in the same session.

Feedback is subjective. It reaches the prompt as presentation preferences and as notes on
remembered answers. It never changes PDFs, embeddings, retrieval scores or citations.
"""

from datetime import datetime, timezone

from app.core.database import Database
from app.core.errors import NotFoundError
from app.models.domain import FeedbackItem


class FeedbackService:
    def __init__(self, database: Database, max_active: int = 5):
        self._db = database
        self._max_active = max_active

    def submit(self, session_id: str, answer_id: str, helpful: bool, comment: str) -> FeedbackItem:
        """Record a rating, or replace the previous rating of the same answer."""
        now = datetime.now(timezone.utc).isoformat()
        comment = " ".join(comment.split())
        with self._db.connect() as conn:
            known = conn.execute(
                "SELECT 1 FROM answers WHERE answer_id = ? AND session_id = ?",
                (answer_id, session_id),
            ).fetchone()
            if not known:
                raise NotFoundError("That answer does not exist in this conversation.")
            conn.execute(
                "INSERT INTO feedback (answer_id, session_id, helpful, comment, updated_at)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT(answer_id) DO UPDATE SET"
                " helpful = excluded.helpful, comment = excluded.comment, active = 1,"
                " updated_at = excluded.updated_at",
                (answer_id, session_id, int(helpful), comment, now),
            )
        return FeedbackItem(answer_id, helpful, comment, now)

    def active(self, session_id: str) -> list[FeedbackItem]:
        """The latest feedback that should influence this session, oldest first."""
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT answer_id, helpful, comment, updated_at FROM feedback"
                " WHERE session_id = ? AND active = 1 ORDER BY updated_at DESC LIMIT ?",
                (session_id, self._max_active),
            ).fetchall()
        return [
            FeedbackItem(r["answer_id"], bool(r["helpful"]), r["comment"], r["updated_at"])
            for r in reversed(rows)
        ]

    def totals(self) -> dict:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total, COALESCE(SUM(helpful), 0) AS helpful FROM feedback"
            ).fetchone()
        return {"total": row["total"], "helpful": row["helpful"]}
