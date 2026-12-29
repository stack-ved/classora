"""Stage 2 dual-backend & PostgreSQL integration tests for NyayaMath AI.

Covers:
1. Dual-backend configuration defaults, validation, and secret masking.
2. SQL placeholder translation (`?` -> `%s`), SQLSTATE error mapping, and FastAPI lifespan pooling.
3. Readiness endpoint reporting for both SQLite and PostgreSQL without leaking credentials.
4. Live hosted Supabase PostgreSQL tests (automatically executed when `DATABASE_URL` is configured):
   - Connectivity & pool stats
   - Transaction rollback atomicity
   - SQLSTATE 23505 / 23503 / 23514 constraint enforcement
   - Concurrent collision-free `NYM-YYYY-NNNNNN` student identity creation
   - End-to-end Classroom -> Assignment -> Notification -> Submission -> Review -> Release round-trip
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import psycopg
from pydantic import ValidationError
import pytest

from app.core.config import Settings
from app.domain import (
    Assignment,
    AssignmentQuestion,
    AssignmentStatus,
    Classroom,
    ClassroomStatus,
    SubmissionDocumentMetadata,
    TeacherReviewDecision,
    QuestionMarkAdjustment,
)
from app.main import create_app
from app.persistence.classroom_repositories import (
    ClassroomRepository,
    NotificationRepository,
    StudentProfileRepository,
)
from app.persistence.database import (
    DatabaseManager,
    DuplicateRecordError,
    IntegrityConstraintError,
    PersistenceError,
    _translate_qmark_to_pyformat,
)
from app.persistence.repositories import (
    AssignmentRepository,
    StudentResultRepository,
    SubmissionRepository,
    TeacherReviewRepository,
)
from app.persistence.tracking_repository import TrackingRepository


# ---------------------------------------------------------------------------
# 1. Offline Dual-Backend Config, SQL Translation, SQLSTATE Mapping & Lifespan
# ---------------------------------------------------------------------------


def test_dual_backend_settings_defaults_validation_and_secret_masking() -> None:
    # SQLite remains the default when DATABASE_URL is absent
    default_s = Settings(_env_file=None)
    assert default_s.resolved_database_backend == "sqlite"
    assert default_s.has_postgres_config is False

    # Explicit DATABASE_URL activates postgres under auto mode
    pg_url = "postgresql://user:super_secret_pw@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require"
    pg_s = Settings(_env_file=None, DATABASE_URL=pg_url)
    assert pg_s.resolved_database_backend == "postgres"
    assert pg_s.has_postgres_config is True
    assert "super_secret_pw" not in repr(pg_s)
    assert "super_secret_pw" not in str(pg_s.model_dump())

    # Explicit DATABASE_BACKEND="sqlite" keeps SQLite active even if DATABASE_URL is set
    forced_sqlite = Settings(_env_file=None, DATABASE_BACKEND="sqlite", DATABASE_URL=pg_url)
    assert forced_sqlite.resolved_database_backend == "sqlite"

    # Invalid URL or missing URL when postgres forced raises ValidationError
    with pytest.raises(ValidationError):
        Settings(_env_file=None, DATABASE_BACKEND="postgres")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, DATABASE_URL="mysql://user:pw@localhost/db")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, DB_POOL_MIN_SIZE=6, DB_POOL_MAX_SIZE=2)


def test_qmark_translation_and_postgres_sqlstate_mapping() -> None:
    sql = "SELECT * FROM classrooms WHERE name LIKE ? AND note != 'why?' AND status = ?"
    translated = _translate_qmark_to_pyformat(sql)
    assert translated == "SELECT * FROM classrooms WHERE name LIKE %s AND note != 'why?' AND status = %s"

    # Literal '%' outside quotes is escaped to '%%' for psycopg
    pct_sql = "SELECT * FROM t WHERE x LIKE '%abc%' AND y = ?"
    assert _translate_qmark_to_pyformat(pct_sql) == "SELECT * FROM t WHERE x LIKE '%abc%' AND y = %s"

    # SQLSTATE error mapping
    class _FakePgError(psycopg.Error):
        def __init__(self, sqlstate: str) -> None:
            super().__init__("internal driver detail with host=secret")
            self.sqlstate = sqlstate

    dup = DatabaseManager._map_postgres_error(_FakePgError("23505"), is_write=True)
    assert isinstance(dup, DuplicateRecordError)
    assert "secret" not in dup.message

    fk = DatabaseManager._map_postgres_error(_FakePgError("23503"), is_write=True)
    assert isinstance(fk, IntegrityConstraintError)

    chk = DatabaseManager._map_postgres_error(_FakePgError("23514"), is_write=True)
    assert isinstance(chk, IntegrityConstraintError)

    other = DatabaseManager._map_postgres_error(_FakePgError("08006"), is_write=True)
    assert isinstance(other, PersistenceError)
    assert "secret" not in other.message


def test_fastapi_lifespan_opens_and_closes_postgres_pool_and_readiness_hides_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    def _fake_open(self: DatabaseManager) -> None:
        events.append("open")

    def _fake_close(self: DatabaseManager) -> None:
        events.append("close")

    def _fake_health(self: DatabaseManager) -> dict:
        return {
            "backend": "postgres",
            "connected": True,
            "pool": {"min_size": 1, "max_size": 5, "pool_size": 1, "pool_available": 1},
        }

    monkeypatch.setattr(DatabaseManager, "open", _fake_open)
    monkeypatch.setattr(DatabaseManager, "close", _fake_close)
    monkeypatch.setattr(DatabaseManager, "check_health", _fake_health)

    pg_url = "postgresql://postgres.ref:top_secret_db_pw@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require"
    app = create_app(Settings(_env_file=None, ENVIRONMENT="development", DATABASE_URL=pg_url))

    with TestClient(app) as client:
        assert "open" in events
        r = client.get("/api/v1/system/readiness")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ready"
        assert body["checks"]["database"] == "ok"
        assert body["database"]["backend"] == "postgres"
        assert body["database"]["connected"] is True
        assert body["database"]["pool"]["max_size"] == 5
        assert "top_secret_db_pw" not in r.text
        assert "pooler.supabase.com" not in r.text

    assert "close" in events


# ---------------------------------------------------------------------------
# 2. Live Hosted Supabase PostgreSQL Integration Verification (When Configured)
# ---------------------------------------------------------------------------


def _resolve_live_postgres_url() -> str | None:
    env_url = os.environ.get("DATABASE_URL")
    if env_url and env_url.strip():
        return env_url.strip()
    s = Settings()
    if s.DATABASE_URL is not None:
        return s.DATABASE_URL.get_secret_value()
    return None


@pytest.mark.skipif(
    _resolve_live_postgres_url() is None,
    reason="DATABASE_URL not configured; skipping live Supabase PostgreSQL integration test.",
)
def test_live_supabase_postgres_full_persistence_concurrency_and_rollback() -> None:
    pg_url = _resolve_live_postgres_url()
    assert pg_url is not None

    db = DatabaseManager(
        database_url=pg_url,
        backend="postgres",
        pool_min_size=1,
        pool_max_size=5,
    )
    db.open()
    tag = uuid4().hex[:8]
    teacher_id = f"test_pg_teacher_{tag}"
    cls_id = f"cls_pg_{tag}"
    assign_id = f"assign_pg_{tag}"
    sub_id = f"sub_pg_{tag}"
    concurrent_actors = [f"test_pg_stu_{tag}_{i}" for i in range(5)]

    try:
        # 1. Health & Pool check
        health = db.check_health()
        assert health["backend"] == "postgres"
        assert health["connected"] is True
        assert health["pool"] is not None
        assert health["pool"]["max_size"] == 5

        # 2. Concurrent student identity generation (5 parallel threads -> 5 unique NYM codes)
        profile_repo = StudentProfileRepository(db)
        with ThreadPoolExecutor(max_workers=5) as ex:
            profiles = list(
                ex.map(
                    lambda aid: profile_repo.get_or_create_profile(aid, display_name=f"Student {aid}"),
                    concurrent_actors,
                )
            )
        codes = [p.student_code for p in profiles]
        assert len(set(codes)) == 5
        assert all(c.startswith("NYM-") for c in codes)

        # 3. Classroom, enrollment, case-insensitive search, and transaction rollback
        cls_repo = ClassroomRepository(db)
        now = datetime.now(timezone.utc)
        classroom = cls_repo.create_classroom(
            teacher_id=teacher_id,
            teacher_name="PG Test Teacher",
            name=f"PG Math Class {tag}",
            subject="Mathematics",
            grade_level="Grade 9",
            now=now,
        )
        cls_id = classroom.classroom_id

        # Enroll first student
        cls_repo.join_by_code(
            classroom.invitation_code,
            student_actor_id=concurrent_actors[0],
            student_name="Aarav PG",
            now=now,
        )
        roster = cls_repo.list_members(cls_id, teacher_id=teacher_id, search=codes[0].lower())
        assert len(roster) == 1
        assert roster[0].student_code == codes[0]

        # Rollback verification: intentional failure inside transaction leaves zero rows
        rollback_cls_id = f"cls_rollback_{tag}"
        with pytest.raises(RuntimeError):
            with db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO classrooms (
                        classroom_id, teacher_id, teacher_name, name, subject,
                        grade_level, description, invitation_code, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rollback_cls_id,
                        teacher_id,
                        "T",
                        "Rollback",
                        "Math",
                        "9",
                        "",
                        f"RB-{tag}",
                        "active",
                        now.isoformat(),
                        now.isoformat(),
                    ),
                )
                raise RuntimeError("Force rollback")
        assert cls_repo.get_by_id(rollback_cls_id) is None

        # 4. Assignment + Notification ON CONFLICT DO NOTHING + Submission + Review + Release
        assign_repo = AssignmentRepository(db)
        assignment = Assignment(
            assignment_id=assign_id,
            teacher_id=teacher_id,
            title=f"PG Algebra {tag}",
            description="Solve cleanly.",
            questions=[AssignmentQuestion(question_id="q1", prompt="Solve 2x = 6", max_marks=4.0)],
            total_max_marks=4.0,
            classroom_id=cls_id,
            created_at=now,
            published_at=now,
            due_at=now + timedelta(days=2),
            status=AssignmentStatus.OPEN,
        )
        assign_repo.create(assignment)

        # Duplicate assignment ID -> SQLSTATE 23505 -> DuplicateRecordError
        with pytest.raises(DuplicateRecordError):
            assign_repo.create(assignment)

        # Notification created and can be marked read
        notif_repo = NotificationRepository(db)
        notifs = notif_repo.list_for_student(concurrent_actors[0], unread_only=True)
        assert any(n.assignment_id == assign_id for n in notifs)
        target_notif = next(n for n in notifs if n.assignment_id == assign_id)
        read_n = notif_repo.mark_as_read(target_notif.notification_id, student_actor_id=concurrent_actors[0])
        assert read_n.is_read is True

        # Submission -> Review -> Approve -> Reopen -> Re-approve -> Release
        sub_repo = SubmissionRepository(db)
        sub_repo.create_submission(
            assign_id,
            submission_id=sub_id,
            student_id=concurrent_actors[0],
            document_metadata=SubmissionDocumentMetadata(
                original_filename="work.png",
                detected_format="png",
                file_size_bytes=1234,
                page_count=1,
            ),
            document_ref="a" * 32 + ".png",
            submitted_at=now + timedelta(minutes=1),
        )
        sub_repo.start_processing(sub_id, updated_at=now + timedelta(minutes=2))
        sub_repo.mark_evaluation_unavailable(
            sub_id,
            reason="Manual review for PG test",
            updated_at=now + timedelta(minutes=3),
        )

        review_repo = TeacherReviewRepository(db)
        review_repo.start_review(sub_id, teacher_id=teacher_id, started_at=now + timedelta(minutes=4))
        review_repo.save_review(
            sub_id,
            review=TeacherReviewDecision(
                review_id=f"rev_{tag}",
                submission_id=sub_id,
                teacher_id=teacher_id,
                ocr_corrections=[],
                question_adjustments=[
                    QuestionMarkAdjustment(question_id="q1", awarded_marks=4.0, max_marks=4.0)
                ],
                confirmed_total_marks=4.0,
                max_marks=4.0,
                teacher_feedback="Great work on PostgreSQL!",
                reviewed_at=now + timedelta(minutes=5),
            ),
        )
        review_repo.approve_review(sub_id, teacher_id=teacher_id, approved_at=now + timedelta(minutes=6))
        reopened = review_repo.reopen_review(sub_id, teacher_id=teacher_id, reopened_at=now + timedelta(minutes=7))
        assert reopened.teacher_review is not None and reopened.teacher_review.is_approved is False

        review_repo.save_review(
            sub_id,
            review=TeacherReviewDecision(
                review_id=f"rev_{tag}",
                submission_id=sub_id,
                teacher_id=teacher_id,
                ocr_corrections=[],
                question_adjustments=[
                    QuestionMarkAdjustment(question_id="q1", awarded_marks=4.0, max_marks=4.0)
                ],
                confirmed_total_marks=4.0,
                max_marks=4.0,
                teacher_feedback="Confirmed final work!",
                reviewed_at=now + timedelta(minutes=8),
            ),
        )
        review_repo.approve_review(sub_id, teacher_id=teacher_id, approved_at=now + timedelta(minutes=9))
        _, released = review_repo.release_result(sub_id, teacher_id=teacher_id, released_at=now + timedelta(minutes=10))
        assert released.confirmed_total_marks == 4.0

        # Tracking & Workbench query on PostgreSQL
        tracking_repo = TrackingRepository(db)
        wb = tracking_repo.get_teacher_workbench(teacher_id)
        assert wb["total_assignments"] == 1
        assert wb["recently_returned"] == 1

        # Student released result readable
        stu_res_repo = StudentResultRepository(db)
        fetched_res = stu_res_repo.get_released_result(sub_id, student_id=concurrent_actors[0])
        assert fetched_res.teacher_feedback == "Confirmed final work!"
    finally:
        # Clean up ONLY our synthetic test rows in reverse FK order
        try:
            with db.transaction() as conn:
                conn.execute("DELETE FROM released_results WHERE submission_id = ?", (sub_id,))
                conn.execute("DELETE FROM teacher_reviews WHERE submission_id = ?", (sub_id,))
                conn.execute("DELETE FROM submissions WHERE submission_id = ?", (sub_id,))
                conn.execute("DELETE FROM student_notifications WHERE assignment_id = ?", (assign_id,))
                conn.execute("DELETE FROM assignments WHERE assignment_id = ?", (assign_id,))
                conn.execute("DELETE FROM classroom_memberships WHERE classroom_id = ?", (cls_id,))
                conn.execute("DELETE FROM classrooms WHERE classroom_id = ?", (cls_id,))
                for aid in concurrent_actors:
                    conn.execute("DELETE FROM student_profiles WHERE actor_id = ?", (aid,))
        finally:
            db.close()
