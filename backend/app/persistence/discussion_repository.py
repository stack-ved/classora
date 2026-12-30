"""Persistence repository for the Student Discussion Platform & Teacher/Admin Moderation.

Privacy & Safety guarantees:
- Never exposes private student emails or phone numbers in discussion payloads.
- Enforces discussion suspension permissions (`discussion_user_permissions`).
- Teachers and administrators can pin helpful explanations, hide inappropriate posts/replies,
  and review/resolve content reports.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.persistence.database import (
    DatabaseManager,
    RecordNotFoundError,
    parse_db_bool,
)

DISCUSSION_CATEGORIES = (
    "Mathematics",
    "Science",
    "English",
    "Computer Science",
    "General Questions",
    "Assignment Discussion",
)


class DiscussionRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def is_user_suspended(self, user_id: str) -> bool:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT is_suspended FROM discussion_user_permissions WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return bool(row is not None and parse_db_bool(row["is_suspended"]))

    def set_user_suspension(
        self,
        *,
        user_id: str,
        is_suspended: bool,
        reason: str,
        admin_user_id: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT user_id FROM discussion_user_permissions WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO discussion_user_permissions (
                        user_id, is_suspended, reason, updated_by_admin_id, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (user_id, 1 if is_suspended else 0, reason.strip(), admin_user_id, ts),
                )
            else:
                conn.execute(
                    """
                    UPDATE discussion_user_permissions
                    SET is_suspended = ?, reason = ?, updated_by_admin_id = ?, updated_at = ?
                    WHERE user_id = ?
                    """,
                    (1 if is_suspended else 0, reason.strip(), admin_user_id, ts, user_id),
                )
            row = conn.execute(
                "SELECT * FROM discussion_user_permissions WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        out = dict(row)
        out["is_suspended"] = parse_db_bool(out["is_suspended"])
        return out

    def create_post(
        self,
        *,
        author_user_id: str,
        author_display_name: str,
        author_role: str,
        category: str,
        title: str,
        content: str,
        classroom_id: str | None = None,
        assignment_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if self.is_user_suspended(author_user_id):
            raise PermissionError("Your discussion posting access has been suspended by an administrator.")
        if category not in DISCUSSION_CATEGORIES:
            raise ValueError(f"Unsupported discussion category: {category}")

        ts = (now or datetime.now(timezone.utc)).isoformat()
        post_id = f"post_{uuid4().hex[:12]}"
        safe_name = (author_display_name or "Classora Member").strip()[:80] or "Classora Member"

        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO discussion_posts (
                    post_id, author_user_id, author_display_name, author_role,
                    classroom_id, assignment_id, category, title, content,
                    is_pinned, is_hidden, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
                """,
                (
                    post_id,
                    author_user_id,
                    safe_name,
                    author_role,
                    classroom_id,
                    assignment_id,
                    category,
                    title.strip(),
                    content.strip(),
                    ts,
                    ts,
                ),
            )
            row = conn.execute(
                "SELECT * FROM discussion_posts WHERE post_id = ?",
                (post_id,),
            ).fetchone()
        return self._format_post(dict(row), reply_count=0, reaction_count=0, user_reacted=False)

    def list_posts(
        self,
        *,
        viewer_user_id: str,
        include_hidden: bool = False,
        category: str | None = None,
        classroom_id: str | None = None,
        assignment_id: str | None = None,
        search_query: str | None = None,
        sort_by: str = "recent",
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if not include_hidden:
            clauses.append("p.is_hidden = 0")
        if category and category in DISCUSSION_CATEGORIES:
            clauses.append("p.category = ?")
            params.append(category)
        if classroom_id:
            clauses.append("p.classroom_id = ?")
            params.append(classroom_id)
        if assignment_id:
            clauses.append("p.assignment_id = ?")
            params.append(assignment_id)
        if search_query and search_query.strip():
            like = f"%{search_query.strip().lower()}%"
            clauses.append("(LOWER(p.title) LIKE ? OR LOWER(p.content) LIKE ?)")
            params.extend([like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order_sql = (
            "ORDER BY p.is_pinned DESC, (reaction_count + reply_count) DESC, p.created_at DESC"
            if sort_by == "popular"
            else "ORDER BY p.is_pinned DESC, p.created_at DESC"
        )

        with self._db.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    p.*,
                    (SELECT COUNT(*) FROM discussion_replies r WHERE r.post_id = p.post_id AND r.is_hidden = 0) AS reply_count,
                    (SELECT COUNT(*) FROM discussion_reactions rx WHERE rx.post_id = p.post_id) AS reaction_count,
                    (SELECT COUNT(*) FROM discussion_reactions rx WHERE rx.post_id = p.post_id AND rx.user_id = ?) AS viewer_reacted
                FROM discussion_posts p
                {where_sql}
                {order_sql}
                LIMIT 100
                """,
                [viewer_user_id, *params],
            ).fetchall()

        return [
            self._format_post(
                dict(r),
                reply_count=int(r["reply_count"]),
                reaction_count=int(r["reaction_count"]),
                user_reacted=int(r["viewer_reacted"]) > 0,
            )
            for r in rows
        ]

    def get_post_detail(
        self,
        post_id: str,
        *,
        viewer_user_id: str,
        include_hidden: bool = False,
    ) -> dict[str, Any]:
        with self._db.read_connection() as conn:
            row = conn.execute(
                """
                SELECT
                    p.*,
                    (SELECT COUNT(*) FROM discussion_replies r WHERE r.post_id = p.post_id AND r.is_hidden = 0) AS reply_count,
                    (SELECT COUNT(*) FROM discussion_reactions rx WHERE rx.post_id = p.post_id) AS reaction_count,
                    (SELECT COUNT(*) FROM discussion_reactions rx WHERE rx.post_id = p.post_id AND rx.user_id = ?) AS viewer_reacted
                FROM discussion_posts p
                WHERE p.post_id = ?
                """,
                (viewer_user_id, post_id),
            ).fetchone()
            if row is None or (parse_db_bool(row["is_hidden"]) and not include_hidden):
                raise RecordNotFoundError("Discussion post not found.")

            reply_filter = "" if include_hidden else "AND is_hidden = 0"
            replies = conn.execute(
                f"""
                SELECT * FROM discussion_replies
                WHERE post_id = ? {reply_filter}
                ORDER BY is_pinned DESC, created_at ASC
                """,
                (post_id,),
            ).fetchall()

        post_data = self._format_post(
            dict(row),
            reply_count=int(row["reply_count"]),
            reaction_count=int(row["reaction_count"]),
            user_reacted=int(row["viewer_reacted"]) > 0,
        )
        post_data["replies"] = [
            {
                "reply_id": r["reply_id"],
                "post_id": r["post_id"],
                "author_display_name": r["author_display_name"],
                "author_role": r["author_role"],
                "content": r["content"],
                "is_pinned": parse_db_bool(r["is_pinned"]),
                "is_hidden": parse_db_bool(r["is_hidden"]),
                "created_at": r["created_at"],
            }
            for r in replies
        ]
        return post_data

    def add_reply(
        self,
        *,
        post_id: str,
        author_user_id: str,
        author_display_name: str,
        author_role: str,
        content: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if self.is_user_suspended(author_user_id):
            raise PermissionError("Your discussion posting access has been suspended by an administrator.")

        ts = (now or datetime.now(timezone.utc)).isoformat()
        reply_id = f"rep_{uuid4().hex[:12]}"
        safe_name = (author_display_name or "Classora Member").strip()[:80] or "Classora Member"

        with self._db.transaction() as conn:
            post = conn.execute(
                "SELECT post_id, is_hidden FROM discussion_posts WHERE post_id = ?",
                (post_id,),
            ).fetchone()
            if post is None or parse_db_bool(post["is_hidden"]):
                raise RecordNotFoundError("Discussion post not found.")

            conn.execute(
                """
                INSERT INTO discussion_replies (
                    reply_id, post_id, author_user_id, author_display_name,
                    author_role, content, is_pinned, is_hidden, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?)
                """,
                (reply_id, post_id, author_user_id, safe_name, author_role, content.strip(), ts),
            )
            conn.execute(
                "UPDATE discussion_posts SET updated_at = ? WHERE post_id = ?",
                (ts, post_id),
            )
            row = conn.execute(
                "SELECT * FROM discussion_replies WHERE reply_id = ?",
                (reply_id,),
            ).fetchone()

        return {
            "reply_id": row["reply_id"],
            "post_id": row["post_id"],
            "author_display_name": row["author_display_name"],
            "author_role": row["author_role"],
            "content": row["content"],
            "is_pinned": parse_db_bool(row["is_pinned"]),
            "is_hidden": parse_db_bool(row["is_hidden"]),
            "created_at": row["created_at"],
        }

    def toggle_reaction(
        self,
        *,
        post_id: str,
        user_id: str,
        reaction_type: str = "helpful",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            post = conn.execute(
                "SELECT post_id FROM discussion_posts WHERE post_id = ? AND is_hidden = 0",
                (post_id,),
            ).fetchone()
            if post is None:
                raise RecordNotFoundError("Discussion post not found.")

            existing = conn.execute(
                """
                SELECT reaction_id FROM discussion_reactions
                WHERE post_id = ? AND user_id = ? AND reaction_type = ?
                """,
                (post_id, user_id, reaction_type),
            ).fetchone()
            if existing is not None:
                conn.execute(
                    "DELETE FROM discussion_reactions WHERE reaction_id = ?",
                    (existing["reaction_id"],),
                )
                reacted = False
            else:
                conn.execute(
                    """
                    INSERT INTO discussion_reactions (reaction_id, post_id, user_id, reaction_type, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (f"rx_{uuid4().hex[:12]}", post_id, user_id, reaction_type, ts),
                )
                reacted = True

            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM discussion_reactions WHERE post_id = ?",
                (post_id,),
            ).fetchone()
        return {"post_id": post_id, "reacted": reacted, "reaction_count": int(cnt["c"])}

    def moderate_post(
        self,
        *,
        post_id: str,
        moderator_user_id: str,
        is_pinned: bool | None = None,
        is_hidden: bool | None = None,
        hidden_reason: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM discussion_posts WHERE post_id = ?",
                (post_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError("Discussion post not found.")

            next_pinned = (1 if is_pinned else 0) if is_pinned is not None else int(row["is_pinned"])
            next_hidden = (1 if is_hidden else 0) if is_hidden is not None else int(row["is_hidden"])
            next_hidden_by = moderator_user_id if next_hidden == 1 else None
            next_reason = (hidden_reason or "").strip() if next_hidden == 1 else None

            conn.execute(
                """
                UPDATE discussion_posts
                SET is_pinned = ?, is_hidden = ?, hidden_by_user_id = ?, hidden_reason = ?, updated_at = ?
                WHERE post_id = ?
                """,
                (next_pinned, next_hidden, next_hidden_by, next_reason, ts, post_id),
            )
            updated = conn.execute(
                "SELECT * FROM discussion_posts WHERE post_id = ?",
                (post_id,),
            ).fetchone()
        return self._format_post(dict(updated), reply_count=0, reaction_count=0, user_reacted=False)

    def moderate_reply(
        self,
        *,
        reply_id: str,
        is_pinned: bool | None = None,
        is_hidden: bool | None = None,
    ) -> dict[str, Any]:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM discussion_replies WHERE reply_id = ?",
                (reply_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError("Discussion reply not found.")
            next_pinned = (1 if is_pinned else 0) if is_pinned is not None else int(row["is_pinned"])
            next_hidden = (1 if is_hidden else 0) if is_hidden is not None else int(row["is_hidden"])
            conn.execute(
                "UPDATE discussion_replies SET is_pinned = ?, is_hidden = ? WHERE reply_id = ?",
                (next_pinned, next_hidden, reply_id),
            )
            updated = conn.execute(
                "SELECT * FROM discussion_replies WHERE reply_id = ?",
                (reply_id,),
            ).fetchone()
        return {
            "reply_id": updated["reply_id"],
            "post_id": updated["post_id"],
            "author_display_name": updated["author_display_name"],
            "author_role": updated["author_role"],
            "content": updated["content"],
            "is_pinned": parse_db_bool(updated["is_pinned"]),
            "is_hidden": parse_db_bool(updated["is_hidden"]),
            "created_at": updated["created_at"],
        }

    def create_report(
        self,
        *,
        post_id: str,
        reply_id: str | None,
        reported_by_user_id: str,
        reason: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ts = (now or datetime.now(timezone.utc)).isoformat()
        report_id = f"drep_{uuid4().hex[:12]}"
        with self._db.transaction() as conn:
            post = conn.execute(
                "SELECT post_id FROM discussion_posts WHERE post_id = ?",
                (post_id,),
            ).fetchone()
            if post is None:
                raise RecordNotFoundError("Discussion post not found.")
            conn.execute(
                """
                INSERT INTO discussion_reports (
                    report_id, post_id, reply_id, reported_by_user_id,
                    reason, status, resolution_note, created_at
                )
                VALUES (?, ?, ?, ?, ?, 'open', '', ?)
                """,
                (report_id, post_id, reply_id, reported_by_user_id, reason.strip(), ts),
            )
            row = conn.execute(
                "SELECT * FROM discussion_reports WHERE report_id = ?",
                (report_id,),
            ).fetchone()
        return dict(row)

    def list_reports(self, status_filter: str | None = None) -> list[dict[str, Any]]:
        with self._db.read_connection() as conn:
            if status_filter in ("open", "resolved", "dismissed"):
                rows = conn.execute(
                    """
                    SELECT r.*, p.title AS post_title, p.category AS post_category,
                           p.author_display_name AS post_author, p.is_hidden AS post_is_hidden
                    FROM discussion_reports r
                    JOIN discussion_posts p ON p.post_id = r.post_id
                    WHERE r.status = ?
                    ORDER BY r.created_at DESC
                    """,
                    (status_filter,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT r.*, p.title AS post_title, p.category AS post_category,
                           p.author_display_name AS post_author, p.is_hidden AS post_is_hidden
                    FROM discussion_reports r
                    JOIN discussion_posts p ON p.post_id = r.post_id
                    ORDER BY r.created_at DESC
                    """
                ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["post_is_hidden"] = parse_db_bool(item["post_is_hidden"])
            out.append(item)
        return out

    def resolve_report(
        self,
        *,
        report_id: str,
        reviewer_user_id: str,
        status_value: str,
        resolution_note: str = "",
        hide_post: bool = False,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if status_value not in ("resolved", "dismissed"):
            raise ValueError("Report status must be 'resolved' or 'dismissed'.")
        ts = (now or datetime.now(timezone.utc)).isoformat()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM discussion_reports WHERE report_id = ?",
                (report_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError("Discussion report not found.")
            conn.execute(
                """
                UPDATE discussion_reports
                SET status = ?, reviewed_by_user_id = ?, resolution_note = ?, reviewed_at = ?
                WHERE report_id = ?
                """,
                (status_value, reviewer_user_id, resolution_note.strip(), ts, report_id),
            )
            if hide_post:
                conn.execute(
                    """
                    UPDATE discussion_posts
                    SET is_hidden = 1, hidden_by_user_id = ?, hidden_reason = ?, updated_at = ?
                    WHERE post_id = ?
                    """,
                    (reviewer_user_id, resolution_note.strip() or "Hidden after report review", ts, row["post_id"]),
                )
            updated = conn.execute(
                "SELECT * FROM discussion_reports WHERE report_id = ?",
                (report_id,),
            ).fetchone()
        return dict(updated)

    @staticmethod
    def _format_post(
        row: dict[str, Any],
        *,
        reply_count: int,
        reaction_count: int,
        user_reacted: bool,
    ) -> dict[str, Any]:
        # Intentionally omit private author_user_id / email / phone from public post cards
        return {
            "post_id": row["post_id"],
            "author_display_name": row["author_display_name"],
            "author_role": row["author_role"],
            "classroom_id": row["classroom_id"],
            "assignment_id": row["assignment_id"],
            "category": row["category"],
            "title": row["title"],
            "content": row["content"],
            "is_pinned": parse_db_bool(row["is_pinned"]),
            "is_hidden": parse_db_bool(row["is_hidden"]),
            "hidden_reason": row.get("hidden_reason"),
            "reply_count": reply_count,
            "reaction_count": reaction_count,
            "user_reacted": user_reacted,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
