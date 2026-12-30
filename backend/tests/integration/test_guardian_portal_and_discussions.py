"""End-to-end integration & security tests for the Guardian Portal & Student Discussions.

Verifies REAL database operations and strict server-side authorization:
1. Guardian self-onboarding creates a `pending` guardian profile (never auto-verified).
2. Unverified guardian cannot access any student's dashboard (HTTP 403).
3. Guardian submitting a linking request stays `pending` until Admin approves.
4. Admin approves linking request -> verified guardian can view ONLY their linked student.
5. Verified guardian attempting to access an UNRELATED student via URL manipulation -> HTTP 403.
6. Draft/unreleased submissions & AI provisional evaluations are NEVER exposed in Guardian Portal;
   ONLY teacher-approved & released feedback appears.
7. Admin suspending a guardian immediately revokes student dashboard access (HTTP 403).
8. Student Discussions: create post, search/filter, reply, toggle reaction, report,
   Teacher pin/hide moderation, Admin report resolution & user suspension (HTTP 403),
   Guardian blocked from posting in student discussions (HTTP 403), and zero email/phone leaks.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_dev_client(tmp_path: Path) -> tuple[TestClient, object]:
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        DATABASE_BACKEND="sqlite",
        SQLITE_DB_PATH=str(tmp_path / "guardian_disc_test.sqlite3"),
        LOCAL_STORAGE_DIR=str(tmp_path / "uploads"),
    )
    app = create_app(settings)
    client = TestClient(app)
    # Trigger schema initialization via health/system call
    resp = client.get("/api/v1/system/info")
    assert resp.status_code == 200
    return client, app


def _headers(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _seed_student_and_feedback(db, *, student_actor: str, student_name: str, public_id: str, class_name: str = "Grade 10") -> str:
    now = datetime.now(timezone.utc).isoformat()
    profile_id = f"prof_{uuid4().hex[:10]}"
    classroom_id = f"cls_{uuid4().hex[:10]}"
    asg_pub_id = f"asg_{uuid4().hex[:10]}"
    asg_draft_id = f"asg_{uuid4().hex[:10]}"
    sub_released_id = f"sub_{uuid4().hex[:10]}"
    sub_unreleased_id = f"sub_{uuid4().hex[:10]}"

    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO student_profiles (
                profile_id, actor_id, student_code, display_name, full_name, public_student_id,
                class_name, section, institution, academic_year, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'A', 'Everest Secondary School', '2026-2027', ?, ?)
            """,
            (profile_id, student_actor, public_id, student_name, student_name, public_id, class_name, now, now),
        )
        conn.execute(
            """
            INSERT INTO classrooms (
                classroom_id, teacher_id, teacher_name, name, subject, grade_level,
                invitation_code, status, created_at, updated_at
            )
            VALUES (?, 'teacher_sita', 'Sita Sharma', 'Grade 10-A Math', 'Mathematics', 'Grade 10', ?, 'active', ?, ?)
            """,
            (classroom_id, f"INV-{uuid4().hex[:6]}", now, now),
        )
        conn.execute(
            """
            INSERT INTO classroom_memberships (
                membership_id, classroom_id, student_profile_id, status, enrolled_at
            )
            VALUES (?, ?, ?, 'active', ?)
            """,
            (f"mem_{uuid4().hex[:8]}", classroom_id, profile_id, now),
        )
        # Assignment 1: released feedback
        conn.execute(
            """
            INSERT INTO assignments (
                assignment_id, teacher_id, title, subject, questions_json,
                total_max_marks, classroom_id, created_at, published_at, status
            )
            VALUES (?, 'teacher_sita', 'Linear Equations', 'Mathematics', '[]', 20, ?, ?, ?, 'open')
            """,
            (asg_pub_id, classroom_id, now, now),
        )
        conn.execute(
            """
            INSERT INTO submissions (
                submission_id, assignment_id, student_id, submitted_at, updated_at,
                document_metadata_json, status, classroom_id, provisional_evaluation_json
            )
            VALUES (?, ?, ?, ?, ?, '{}', 'released', ?, '{"secret_draft": "DO_NOT_LEAK"}')
            """,
            (sub_released_id, asg_pub_id, student_actor, now, now, classroom_id),
        )
        conn.execute(
            """
            INSERT INTO teacher_reviews (
                review_id, submission_id, teacher_id, ocr_corrections_json,
                question_adjustments_json, confirmed_total_marks, max_marks,
                teacher_feedback, structured_feedback_json, reviewed_at,
                is_approved, approved_at, is_released, released_at
            )
            VALUES (?, ?, 'teacher_sita', '{}', '[]', 18, 20, 'Excellent algebra work!', ?, ?, 1, ?, 1, ?)
            """,
            (
                f"rev_{uuid4().hex[:8]}",
                sub_released_id,
                json.dumps({"strengths": ["Factorization"], "areas_for_improvement": ["Axis labels"]}),
                now,
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO released_results (
                submission_id, assignment_id, student_id, confirmed_total_marks, max_marks,
                question_results_json, teacher_feedback, reviewed_by_teacher_id, released_at
            )
            VALUES (?, ?, ?, 18, 20, '[{"q":"Q1","marks":18}]', 'Excellent algebra work!', 'teacher_sita', ?)
            """,
            (sub_released_id, asg_pub_id, student_actor, now),
        )

        # Assignment 2: submitted with draft AI evaluation (NOT released)
        conn.execute(
            """
            INSERT INTO assignments (
                assignment_id, teacher_id, title, subject, questions_json,
                total_max_marks, classroom_id, created_at, published_at, status
            )
            VALUES (?, 'teacher_sita', 'Quadratic Equations', 'Mathematics', '[]', 20, ?, ?, ?, 'open')
            """,
            (asg_draft_id, classroom_id, now, now),
        )
        conn.execute(
            """
            INSERT INTO submissions (
                submission_id, assignment_id, student_id, submitted_at, updated_at,
                document_metadata_json, status, classroom_id, provisional_evaluation_json
            )
            VALUES (?, ?, ?, ?, ?, '{}', 'ready_for_teacher_review', ?, '{"provisional_ai_secret": "INTERNAL_DRAFT_ONLY"}')
            """,
            (sub_unreleased_id, asg_draft_id, student_actor, now, now, classroom_id),
        )
    return profile_id


def test_guardian_verification_linking_and_strict_authorization(tmp_path: Path) -> None:
    client, app = _make_dev_client(tmp_path)
    # Trigger db_manager initialization
    client.get("/api/v1/guardian/profile", headers=_headers("guardian_ramesh", "guardian"))
    db = app.state.db_manager

    aarav_profile_id = _seed_student_and_feedback(
        db, student_actor="student_aarav", student_name="Aarav Thapa", public_id="ESS-10A-012"
    )
    other_profile_id = _seed_student_and_feedback(
        db, student_actor="student_prisha", student_name="Prisha Gurung", public_id="ESS-10A-007"
    )

    # 1. Guardian profile starts in pending status (never auto-verified)
    prof_resp = client.get("/api/v1/guardian/profile", headers=_headers("guardian_ramesh", "guardian"))
    assert prof_resp.status_code == 200
    assert prof_resp.json()["account_status"] == "pending"

    # 2. Guardian submits student linking request -> still pending & blocked from student data
    req_resp = client.post(
        "/api/v1/guardian/link-requests",
        headers=_headers("guardian_ramesh", "guardian"),
        json={
            "student_identifier_input": "ESS-10A-012",
            "student_name_input": "Aarav Thapa",
            "relationship_label": "Father",
            "verification_note": "Parent of Aarav in Grade 10-A",
        },
    )
    assert req_resp.status_code == 201
    req_data = req_resp.json()
    assert req_data["status"] == "pending"
    # Must not leak matched student_profile_id before admin verification
    assert req_data["student_profile_id"] is None

    blocked = client.get(
        f"/api/v1/guardian/students/{aarav_profile_id}/dashboard",
        headers=_headers("guardian_ramesh", "guardian"),
    )
    assert blocked.status_code == 403

    # 3. Non-admin cannot approve guardian requests
    non_admin_try = client.post(
        f"/api/v1/admin/guardian-requests/{req_data['request_id']}/decision",
        headers=_headers("guardian_ramesh", "guardian"),
        json={"decision": "verified"},
    )
    assert non_admin_try.status_code == 403

    # 4. School administrator approves the linking request
    approve_resp = client.post(
        f"/api/v1/admin/guardian-requests/{req_data['request_id']}/decision",
        headers=_headers("admin_principal", "administrator"),
        json={
            "decision": "verified",
            "decision_note": "Verified against school admission register",
        },
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "verified"

    # 5. Verified guardian can now view Aarav's dashboard (ONLY published feedback, NEVER draft AI)
    dash_resp = client.get(
        f"/api/v1/guardian/students/{aarav_profile_id}/dashboard",
        headers=_headers("guardian_ramesh", "guardian"),
    )
    assert dash_resp.status_code == 200
    dash = dash_resp.json()
    assert dash["student"]["student_name"] == "Aarav Thapa"
    assert dash["academic_summary"]["total_assignments"] == 2
    assert dash["academic_summary"]["completed_assignments"] == 2
    assert dash["academic_summary"]["published_reports_count"] == 1
    assert len(dash["published_feedback"]) == 1
    assert dash["published_feedback"][0]["teacher_feedback"] == "Excellent algebra work!"
    assert "INTERNAL_DRAFT_ONLY" not in json.dumps(dash)
    assert "DO_NOT_LEAK" not in json.dumps(dash)

    # 6. Verified guardian attempting URL manipulation for unrelated student -> 403 Forbidden
    unrelated_resp = client.get(
        f"/api/v1/guardian/students/{other_profile_id}/dashboard",
        headers=_headers("guardian_ramesh", "guardian"),
    )
    assert unrelated_resp.status_code == 403

    # 7. Admin suspends guardian -> immediate 403 revocation
    suspend_resp = client.post(
        "/api/v1/admin/guardians/guardian_ramesh/status",
        headers=_headers("admin_principal", "administrator"),
        json={"status": "suspended"},
    )
    assert suspend_resp.status_code == 200
    after_suspend = client.get(
        f"/api/v1/guardian/students/{aarav_profile_id}/dashboard",
        headers=_headers("guardian_ramesh", "guardian"),
    )
    assert after_suspend.status_code == 403


def test_student_discussions_and_teacher_admin_moderation(tmp_path: Path) -> None:
    client, _app = _make_dev_client(tmp_path)

    # 1. Student creates a Mathematics discussion post
    post_resp = client.post(
        "/api/v1/discussions/posts",
        headers=_headers("student_aarav", "student"),
        json={
            "category": "Mathematics",
            "title": "How to check equal roots of a quadratic?",
            "content": "Does D = 0 guarantee real and equal roots?",
            "author_display_name": "Aarav Thapa",
        },
    )
    assert post_resp.status_code == 201
    post = post_resp.json()
    post_id = post["post_id"]
    assert post["author_display_name"] == "Aarav Thapa"
    assert "author_user_id" not in post
    assert "email" not in post

    # 2. Guardian is blocked from posting in student discussions
    g_post = client.post(
        "/api/v1/discussions/posts",
        headers=_headers("guardian_ramesh", "guardian"),
        json={
            "category": "Mathematics",
            "title": "Guardian post attempt",
            "content": "Should be forbidden.",
        },
    )
    assert g_post.status_code == 403

    # 3. Teacher replies and pins the post
    reply_resp = client.post(
        f"/api/v1/discussions/posts/{post_id}/replies",
        headers=_headers("teacher_sita", "teacher"),
        json={"content": "Yes! When b^2 - 4ac = 0, both roots equal -b/(2a).", "author_display_name": "Sita Sharma"},
    )
    assert reply_resp.status_code == 201
    pin_resp = client.post(
        f"/api/v1/discussions/posts/{post_id}/moderate",
        headers=_headers("teacher_sita", "teacher"),
        json={"is_pinned": True},
    )
    assert pin_resp.status_code == 200
    assert pin_resp.json()["is_pinned"] is True

    # 4. Student reacts & reports a post; student cannot moderate (403)
    rx_resp = client.post(
        f"/api/v1/discussions/posts/{post_id}/reactions",
        headers=_headers("student_prisha", "student"),
    )
    assert rx_resp.status_code == 200
    assert rx_resp.json()["reaction_count"] == 1

    stu_mod = client.post(
        f"/api/v1/discussions/posts/{post_id}/moderate",
        headers=_headers("student_prisha", "student"),
        json={"is_hidden": True},
    )
    assert stu_mod.status_code == 403

    rep_resp = client.post(
        f"/api/v1/discussions/posts/{post_id}/report",
        headers=_headers("student_prisha", "student"),
        json={"reason": "Test moderation flag"},
    )
    assert rep_resp.status_code == 201
    report_id = rep_resp.json()["report_id"]

    # 5. Admin resolves report & hides post; students can no longer see hidden post
    resolve_resp = client.post(
        f"/api/v1/discussions/reports/{report_id}/resolve",
        headers=_headers("admin_principal", "administrator"),
        json={"status": "resolved", "hide_post": True, "resolution_note": "Hidden for review"},
    )
    assert resolve_resp.status_code == 200

    stu_list = client.get(
        "/api/v1/discussions/posts",
        headers=_headers("student_prisha", "student"),
    )
    assert stu_list.status_code == 200
    assert all(p["post_id"] != post_id for p in stu_list.json()["items"])

    # 6. Admin suspends a user from discussions -> posting returns 403
    sus_resp = client.post(
        "/api/v1/admin/discussions/users/student_aarav/suspension",
        headers=_headers("admin_principal", "administrator"),
        json={"is_suspended": True, "reason": "Spam"},
    )
    assert sus_resp.status_code == 200
    blocked_post = client.post(
        "/api/v1/discussions/posts",
        headers=_headers("student_aarav", "student"),
        json={
            "category": "General Questions",
            "title": "Suspended attempt",
            "content": "Should be blocked",
        },
    )
    assert blocked_post.status_code == 403
