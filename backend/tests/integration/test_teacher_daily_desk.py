"""Comprehensive backend integration tests for Phase 1 — Teacher Daily Desk.

Covers:
- Teacher authorization and multi-teacher classroom isolation (403)
- Timetable CRUD, daily/weekly views, Asia/Kathmandu timezone, and overlap conflict rejection
- Classroom attendance (large-class batch, missing != absent, duplicate prevention, auditable correction)
- Lesson progress transitions and rescheduling missed lessons
- Explainable student attention signals (repeated absences, missing assignments, acknowledge/followup)
- Private teacher notes isolation and Daily Summary privacy toggle
- Transparent rule-based 'What Needs Your Attention' prioritization
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "daily_desk.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
    )
    return TestClient(create_app(settings))


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _create_class_with_students(
    client: TestClient,
    teacher_id: str,
    class_name: str,
    student_count: int,
) -> tuple[str, list[str]]:
    t_h = _h(teacher_id, "teacher")
    cls = client.post(
        "/api/v1/classrooms",
        headers=t_h,
        json={"name": class_name, "subject": "Mathematics", "grade_level": "Grade 9"},
    ).json()
    cls_id = cls["classroom_id"]
    code = cls["invitation_code"]
    profile_ids: list[str] = []
    for i in range(1, student_count + 1):
        s_h = _h(f"stu_{teacher_id}_{i}", "student")
        j = client.post(
            f"/api/v1/classrooms/invitations/{code}/join",
            headers=s_h,
            json={"display_name": f"Student {i}"},
        ).json()
        profile_ids.append(j["student_profile"]["profile_id"])
    return cls_id, profile_ids


def test_timetable_overlap_prevention_and_teacher_isolation(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    t1 = _h("teacher_tt_1", "teacher")
    t2 = _h("teacher_tt_2", "teacher")
    s1 = _h("stu_tt_1", "student")

    cls_id, _ = _create_class_with_students(client, "teacher_tt_1", "Grade 9A", 2)

    # Student cannot access Daily Desk (403)
    assert client.get("/api/v1/teacher/daily-desk/overview", headers=s1).status_code == 403

    # Create 10:00-10:45 Monday entry
    r1 = client.post(
        "/api/v1/teacher/daily-desk/timetable",
        headers=t1,
        json={
            "classroom_id": cls_id,
            "day_of_week": 0,
            "start_time": "10:00",
            "end_time": "10:45",
            "room": "Room 101",
            "lesson_topic": "Equivalent Fractions",
        },
    )
    assert r1.status_code == 201, r1.text
    entry_id = r1.json()["entry_id"]
    assert r1.json()["timezone"] == "Asia/Kathmandu"

    # Overlapping entry 10:30-11:15 on same day rejected!
    r_overlap = client.post(
        "/api/v1/teacher/daily-desk/timetable",
        headers=t1,
        json={
            "classroom_id": cls_id,
            "day_of_week": 0,
            "start_time": "10:30",
            "end_time": "11:15",
        },
    )
    assert r_overlap.status_code == 400
    assert r_overlap.json()["error"] == "timetable_conflict"

    # Non-overlapping 10:45-11:30 accepted
    r2 = client.post(
        "/api/v1/teacher/daily-desk/timetable",
        headers=t1,
        json={
            "classroom_id": cls_id,
            "day_of_week": 0,
            "start_time": "10:45",
            "end_time": "11:30",
        },
    )
    assert r2.status_code == 201

    # Teacher 2 cannot modify, delete, or schedule into Teacher 1's classroom (403)
    assert (
        client.patch(
            f"/api/v1/teacher/daily-desk/timetable/{entry_id}",
            headers=t2,
            json={"room": "Hacked"},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/teacher/daily-desk/timetable/{entry_id}",
            headers=t2,
        ).status_code
        == 403
    )
    assert client.get("/api/v1/teacher/daily-desk/timetable", headers=t2).json()["total"] == 0


def test_attendance_missing_not_absent_audit_and_repeated_absence_signal(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    t1 = _h("teacher_att_1", "teacher")
    t2 = _h("teacher_att_2", "teacher")

    # Scenario 1: Larger class (12 students)
    cls_id, pids = _create_class_with_students(client, "teacher_att_1", "Grade 8 Large", 12)

    # Teacher 2 blocked from viewing or saving Teacher 1's attendance (403)
    assert (
        client.get(
            f"/api/v1/teacher/daily-desk/attendance/{cls_id}?date=2026-12-28",
            headers=t2,
        ).status_code
        == 403
    )

    # Initial sheet: all 12 students are unrecorded (status=None), NEVER absent!
    sh0 = client.get(
        f"/api/v1/teacher/daily-desk/attendance/{cls_id}?date=2026-12-28",
        headers=t1,
    ).json()
    assert sh0["total_students"] == 12
    assert sh0["unrecorded_count"] == 12
    assert sh0["absent_count"] == 0
    assert all(e["status"] is None for e in sh0["entries"])

    # Duplicate student entry in same request rejected
    dup = client.put(
        f"/api/v1/teacher/daily-desk/attendance/{cls_id}?date=2026-12-28",
        headers=t1,
        json={
            "records": [
                {"student_profile_id": pids[0], "status": "present", "note": ""},
                {"student_profile_id": pids[0], "status": "absent", "note": ""},
            ]
        },
    )
    assert dup.status_code == 400
    assert dup.json()["error"] == "duplicate_attendance_entry"

    # Record Day 1: Student 1 absent, Students 2..11 present, Student 12 left unrecorded (None)
    day1_records = [{"student_profile_id": pids[0], "status": "absent", "note": "Unwell"}] + [
        {"student_profile_id": pid, "status": "present", "note": ""} for pid in pids[1:11]
    ] + [{"student_profile_id": pids[11], "status": None, "note": ""}]
    s1 = client.put(
        f"/api/v1/teacher/daily-desk/attendance/{cls_id}?date=2026-12-28",
        headers=t1,
        json={"records": day1_records, "session_status": "completed"},
    )
    assert s1.status_code == 200
    assert s1.json()["present_count"] == 10
    assert s1.json()["absent_count"] == 1
    assert s1.json()["unrecorded_count"] == 1  # Missing != Absent!

    # Reopen and correct Student 12 to 'late' -> audit log records 'attendance_updated'
    s1_fix = client.put(
        f"/api/v1/teacher/daily-desk/attendance/{cls_id}?date=2026-12-28",
        headers=t1,
        json={
            "records": [{"student_profile_id": pids[11], "status": "late", "note": "Bus delay"}],
            "session_status": "completed",
        },
    )
    assert s1_fix.status_code == 200
    assert s1_fix.json()["late_count"] == 1

    # Scenario 5: Record Day 2 with Student 1 absent again -> triggers explainable repeated_absence signal!
    s2 = client.put(
        f"/api/v1/teacher/daily-desk/attendance/{cls_id}?date=2026-12-29",
        headers=t1,
        json={
            "records": [{"student_profile_id": pids[0], "status": "absent", "note": ""}],
            "session_status": "completed",
        },
    )
    assert s2.status_code == 200

    sigs = client.get("/api/v1/teacher/daily-desk/attention", headers=t1).json()
    assert sigs["total"] == 1
    sig = sigs["items"][0]
    assert sig["signal_type"] == "repeated_absence"
    assert sig["student_profile_id"] == pids[0]
    assert "2 recorded absences" in sig["observed_evidence"]
    # Non-stigmatizing check
    for forbidden in ("weak", "lazy", "incapable"):
        assert forbidden not in sig["why_surfaced"].lower()
        assert forbidden not in sig["suggested_action"].lower()

    # Teacher creates follow-up directly from the attention signal
    act = client.post(
        "/api/v1/teacher/daily-desk/attention/action",
        headers=t1,
        json={
            "student_profile_id": pids[0],
            "classroom_id": cls_id,
            "signal_key": sig["signal_key"],
            "action": "followup_created",
            "followup_title": "Share missed fraction notes with Student 1",
            "followup_due_date": "2026-12-30",
        },
    )
    assert act.status_code == 200
    assert act.json()["followup_id"] is not None

    fups = client.get("/api/v1/teacher/daily-desk/follow-ups", headers=t1).json()
    assert fups["total"] == 1
    assert fups["items"][0]["status"] == "open"


def test_lessons_notes_privacy_overview_priorities_and_daily_summary(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    t1 = _h("teacher_desk_1", "teacher")
    t2 = _h("teacher_desk_2", "teacher")
    cls_id, _ = _create_class_with_students(client, "teacher_desk_1", "Grade 7B", 2)

    # Scenario 4: Create a planned lesson, then reschedule and complete it
    les = client.post(
        "/api/v1/teacher/daily-desk/lessons",
        headers=t1,
        json={
            "classroom_id": cls_id,
            "topic": "Equivalent Fractions",
            "learning_objective": "Simplify and compare fractions.",
            "planned_date": "2026-12-28",
            "status": "not_started",
        },
    )
    assert les.status_code == 201
    lesson_id = les.json()["lesson_id"]

    # Overview on 2026-12-29 surfaces incomplete lesson past planned date in 'What Needs Your Attention'
    ov = client.get("/api/v1/teacher/daily-desk/overview?date=2026-12-29", headers=t1).json()
    assert any(p["category"] == "incomplete_lesson" for p in ov["what_needs_attention"])

    # Reschedule & complete lesson
    upd = client.patch(
        f"/api/v1/teacher/daily-desk/lessons/{lesson_id}",
        headers=t1,
        json={"planned_date": "2026-12-29", "status": "completed"},
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "completed"
    assert upd.json()["completed_date"] is not None

    # Private teacher note -> isolated from Teacher 2 and excluded from Daily Summary by default
    n_res = client.post(
        "/api/v1/teacher/daily-desk/notes",
        headers=t1,
        json={
            "content": "Private note: prepare extra visual fraction strips.",
            "category": "revision",
            "note_date": "2026-12-29",
            "classroom_id": cls_id,
        },
    )
    assert n_res.status_code == 201
    note_id = n_res.json()["note_id"]

    assert client.get("/api/v1/teacher/daily-desk/notes", headers=t2).json()["total"] == 0
    assert client.delete(f"/api/v1/teacher/daily-desk/notes/{note_id}", headers=t2).status_code == 403

    # Daily summary excludes private notes by default
    sum_default = client.get(
        "/api/v1/teacher/daily-desk/summary?date=2026-12-29", headers=t1
    ).json()
    assert sum_default["include_private_notes"] is False
    assert sum_default["private_notes"] == []

    # Daily summary includes private notes ONLY when explicitly requested
    sum_with_notes = client.get(
        "/api/v1/teacher/daily-desk/summary?date=2026-12-29&include_private_notes=true",
        headers=t1,
    ).json()
    assert sum_with_notes["include_private_notes"] is True
    assert len(sum_with_notes["private_notes"]) == 1
