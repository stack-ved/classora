"""Tests for permanent student identity, classroom management, invitations, and rosters."""

from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.domain import ClassroomStatus, DomainRuleViolationError
from app.main import create_app
from app.persistence import (
    ClassroomRepository,
    DatabaseManager,
    RecordNotFoundError,
    StudentProfileRepository,
)


def _dev_headers(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_app(tmp_path: Path):
    return create_app(
        Settings(
            ENVIRONMENT="development",
            ENABLE_DEV_IDENTITY_HEADERS=True,
            SQLITE_DB_PATH=str(tmp_path / "classrooms.sqlite3"),
            DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
        )
    )


# ---------------------------------------------------------------------------
# 1. Permanent Student ID Generation, Uniqueness & Persistence
# ---------------------------------------------------------------------------


def test_permanent_student_identity_uniqueness_and_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "identity.sqlite3"
    db1 = DatabaseManager(db_file)
    db1.initialize_schema()

    profile_repo = StudentProfileRepository(db1)
    p1 = profile_repo.get_or_create_profile("student_1", display_name="Aarav")
    p1_again = profile_repo.get_or_create_profile("student_1", display_name="Different Name")
    p2 = profile_repo.get_or_create_profile("student_2", display_name="Diya")

    assert re.fullmatch(r"^NYM-\d{4}-\d{6}$", p1.student_code)
    assert re.fullmatch(r"^NYM-\d{4}-\d{6}$", p2.student_code)
    assert p1.student_code != p2.student_code
    # Duplicate profile prevented; ID and original profile remain unchanged
    assert p1_again == p1

    # Persists across a fresh DatabaseManager connection
    db2 = DatabaseManager(db_file)
    repo2 = StudentProfileRepository(db2)
    assert repo2.get_by_actor_id("student_1") == p1
    assert repo2.get_by_student_code(p2.student_code) == p2


# ---------------------------------------------------------------------------
# 2. Classroom Repository & Enrollment Rules
# ---------------------------------------------------------------------------


def test_classroom_repository_enrollment_invariants(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "cls_repo.sqlite3")
    db.initialize_schema()
    repo = ClassroomRepository(db)

    c1 = repo.create_classroom(
        teacher_id="teacher_1",
        teacher_name="Ms. Sharma",
        name="Algebra 9A",
        subject="Mathematics",
        grade_level="Grade 9",
    )
    c2 = repo.create_classroom(
        teacher_id="teacher_1",
        teacher_name="Ms. Sharma",
        name="Algebra 9B",
        subject="Mathematics",
        grade_level="Grade 9",
    )
    assert c1.invitation_code != c2.invitation_code
    assert c1.classroom_id not in c1.invitation_code

    # Student joins two classrooms and retains the EXACT same permanent NYM ID
    _, prof1, mem1 = repo.enroll_student(
        c1.invitation_code,
        student_actor_id="student_1",
        student_display_name="Aarav",
    )
    _, prof2, _ = repo.enroll_student(
        c2.invitation_code,
        student_actor_id="student_1",
        student_display_name="Aarav",
    )
    assert prof1.student_code == prof2.student_code
    assert mem1.student_code == prof1.student_code

    # Duplicate enrollment in same classroom rejected
    with pytest.raises(DomainRuleViolationError) as exc_dup:
        repo.enroll_student(c1.invitation_code, student_actor_id="student_1")
    assert exc_dup.value.code == "already_enrolled"

    # Invalid invitation code rejected
    with pytest.raises(RecordNotFoundError):
        repo.enroll_student("ZZZZ-ZZZZ-ZZZZ", student_actor_id="student_2")

    # Deactivated classroom rejects new enrollment
    repo.set_status(c1.classroom_id, teacher_id="teacher_1", status=ClassroomStatus.INACTIVE)
    with pytest.raises(DomainRuleViolationError) as exc_inact:
        repo.enroll_student(c1.invitation_code, student_actor_id="student_2")
    assert exc_inact.value.code == "classroom_inactive"


# ---------------------------------------------------------------------------
# 3. End-to-End API, Authorization Matrix & Roster Search
# ---------------------------------------------------------------------------


def test_classroom_api_authorization_enrollment_and_roster_search(tmp_path: Path) -> None:
    client = TestClient(_make_app(tmp_path))

    t1 = _dev_headers("teacher_1", "teacher")
    t2 = _dev_headers("teacher_2", "teacher")
    s1 = _dev_headers("student_1", "student")
    s2 = _dev_headers("student_2", "student")

    # Student cannot create classroom (403)
    assert (
        client.post(
            "/api/v1/classrooms",
            json={"name": "Nope", "subject": "Math", "grade_level": "Grade 8"},
            headers=s1,
        ).status_code
        == 403
    )

    # Teacher 1 creates classroom
    r_create = client.post(
        "/api/v1/classrooms",
        json={
            "name": "Grade 10 Quadratics",
            "subject": "Mathematics",
            "grade_level": "Grade 10",
            "description": "Morning batch",
            "teacher_name": "Ms. Sharma",
        },
        headers=t1,
    )
    assert r_create.status_code == 201
    cls_data = r_create.json()
    cls_id = cls_data["classroom_id"]
    invite_code = cls_data["invitation_code"]
    assert cls_data["invitation_path"] == f"/join-class/{invite_code}"

    # Teacher 2 cannot view, edit, deactivate, regenerate code, or view roster (403)
    assert client.get(f"/api/v1/classrooms/{cls_id}", headers=t2).status_code == 403
    assert (
        client.patch(f"/api/v1/classrooms/{cls_id}", json={"name": "Hacked"}, headers=t2).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/classrooms/{cls_id}/status",
            json={"status": "inactive"},
            headers=t2,
        ).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/classrooms/{cls_id}/regenerate-code", headers=t2).status_code == 403
    )
    assert client.get(f"/api/v1/classrooms/{cls_id}/members", headers=t2).status_code == 403

    # Safe invitation preview exposes classroom info and ZERO student PII
    r_prev = client.get(f"/api/v1/classrooms/invitations/{invite_code}")
    assert r_prev.status_code == 200
    assert r_prev.json()["classroom_name"] == "Grade 10 Quadratics"
    assert "members" not in r_prev.json()
    assert "students" not in r_prev.json()

    # Teacher cannot enroll as a student (403)
    assert (
        client.post(f"/api/v1/classrooms/invitations/{invite_code}/join", headers=t1).status_code
        == 403
    )

    # Student 1 joins classroom and receives permanent NYM ID
    r_join = client.post(
        f"/api/v1/classrooms/invitations/{invite_code}/join",
        json={"display_name": "Aarav Verma"},
        headers=s1,
    )
    assert r_join.status_code == 201
    s1_code = r_join.json()["student_profile"]["student_code"]
    assert re.fullmatch(r"^NYM-\d{4}-\d{6}$", s1_code)

    # Duplicate join rejected (409)
    assert (
        client.post(
            f"/api/v1/classrooms/invitations/{invite_code}/join",
            headers=s1,
        ).status_code
        == 409
    )

    # Student 1 sees joined classroom; Student 2 does NOT and cannot access its details (403)
    r_s1_cls = client.get("/api/v1/students/me/classrooms", headers=s1)
    assert r_s1_cls.status_code == 200
    assert r_s1_cls.json()["total"] == 1
    assert r_s1_cls.json()["student_profile"]["student_code"] == s1_code

    r_s2_cls = client.get("/api/v1/students/me/classrooms", headers=s2)
    assert r_s2_cls.status_code == 200
    assert r_s2_cls.json()["total"] == 0
    assert client.get(f"/api/v1/students/me/classrooms/{cls_id}", headers=s2).status_code == 403

    # Teacher 1 searches roster by name and by permanent NYM student ID
    r_by_name = client.get(
        f"/api/v1/classrooms/{cls_id}/members",
        params={"q": "aarav"},
        headers=t1,
    )
    assert r_by_name.status_code == 200
    assert r_by_name.json()["total"] == 1

    r_by_code = client.get(
        f"/api/v1/classrooms/{cls_id}/members",
        params={"q": s1_code},
        headers=t1,
    )
    assert r_by_code.status_code == 200
    assert r_by_code.json()["items"][0]["student_code"] == s1_code

    # Teacher 1 updates classroom and regenerates invitation code
    r_upd = client.patch(
        f"/api/v1/classrooms/{cls_id}",
        json={"name": "Grade 10 Quadratics Honors"},
        headers=t1,
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["name"] == "Grade 10 Quadratics Honors"

    r_regen = client.post(f"/api/v1/classrooms/{cls_id}/regenerate-code", headers=t1)
    assert r_regen.status_code == 200
    new_code = r_regen.json()["invitation_code"]
    assert new_code != invite_code
    # Old code no longer works
    assert client.get(f"/api/v1/classrooms/invitations/{invite_code}").status_code == 404
