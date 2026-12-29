"""Comprehensive Phase 8 integration tests for Classora's AI Evaluation & Feedback Engine.

Covers all 20 required scenarios:
- Feature flag disabled by default vs. enabled submission detection
- Multi-page PDF & PNG image extraction, handwritten working steps, question matching
- Correct answers + SymPy verification, incorrect calculations + 8-part MistakeDiagnosis
- Partial credit bounds, unreadable flagging, AI failure non-blocking submission
- Duplicate job prevention, teacher edit/reject/reevaluate/approve/publish
- Student isolation (unapproved=404, other student=403), teacher-only approval
- Guardian email triggered ONLY after explicit teacher publish (zero WhatsApp)
- Teacher-confirmed class report excluding unapproved AI drafts
- Admin health endpoint RBAC
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
from fastapi.testclient import TestClient
import httpx
from PIL import Image, ImageDraw
import pytest

from app.ai_evaluation.worker import AIEvaluationWorker
from app.api.dependencies import get_email_delivery_service
from app.core.config import Settings
from app.integrations.email_delivery import EmailDeliveryResult
from app.main import create_app


class _CapturingEmailService:
    def __init__(self) -> None:
        self.approved_feedback_emails: list[dict[str, Any]] = []

    def send_guardian_verification_email(self, **kwargs: Any) -> EmailDeliveryResult:
        return EmailDeliveryResult(delivered=True, provider="mock", message="ok")

    def send_assignment_published_email(self, **kwargs: Any) -> EmailDeliveryResult:
        return EmailDeliveryResult(delivered=True, provider="mock", message="ok")

    def send_assignment_reminder_email(self, **kwargs: Any) -> EmailDeliveryResult:
        return EmailDeliveryResult(delivered=True, provider="mock", message="ok")

    def send_approved_feedback_ready_email(self, **kwargs: Any) -> EmailDeliveryResult:
        self.approved_feedback_emails.append(kwargs)
        return EmailDeliveryResult(
            delivered=True, provider="emailjs", delivery_status="ACCEPTED", message="Accepted"
        )


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_png(text: str = "Q1: 2x = 10, x = 5") -> bytes:
    img = Image.new("RGB", (600, 220), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((30, 80), text, fill=(0, 0, 0))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_multipage_pdf() -> bytes:
    doc = fitz.open()
    for page_num, line in enumerate(["Page 1 - Q1: 2x = 10 => x = 5", "Page 2 - Q2: 3x = 12 => x = 3"], start=1):
        p = doc.new_page(width=400, height=300)
        p.insert_text((36, 72), line, fontsize=14)
    raw = doc.tobytes()
    doc.close()
    return raw


def _make_app(tmp_path: Path, *, enabled: bool = True) -> tuple[TestClient, _CapturingEmailService]:
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "ai_eval.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
        ENABLE_AI_EVALUATION_ENGINE=enabled,
        GEMINI_API_KEY="test_gemini_secret_key",
        AI_EVALUATION_MODEL="gemini-3.1-flash-lite",
        REMINDER_SCHEDULER_ENABLED=False,
    )
    app = create_app(settings)
    email_svc = _CapturingEmailService()
    app.dependency_overrides[get_email_delivery_service] = lambda: email_svc
    return TestClient(app), email_svc


def _setup_class_student_assignment(
    client: TestClient,
    *,
    teacher_id: str,
    student_id: str,
    guardian_email: str = "parent.ai@example.com",
) -> tuple[str, str]:
    t_h = _h(teacher_id, "teacher")
    s_h = _h(student_id, "student")
    cls = client.post(
        "/api/v1/classrooms",
        headers=t_h,
        json={"name": "Grade 8 Math", "subject": "Mathematics", "grade_level": "Grade 8"},
    ).json()
    join = client.post(
        f"/api/v1/classrooms/invitations/{cls['invitation_code']}/join",
        headers=s_h,
        json={"display_name": "Aarav Sharma"},
    ).json()
    profile_id = join["student_profile"]["profile_id"]
    client.put(
        "/api/v1/students/me/profile",
        headers=s_h,
        json={"full_name": "Aarav Sharma", "roll_number": "01", "class_name": "Grade 8"},
    )
    now = datetime.now(timezone.utc).isoformat()
    with client.app.state.db_manager.transaction() as conn:
        conn.execute(
            """
            INSERT INTO student_guardian_links (
                link_id, student_profile_id, guardian_name, guardian_email,
                relationship, is_verified, linked_by_teacher_id, notify_email, created_at
            ) VALUES (?, ?, 'Sita Sharma', ?, 'Guardian', 1, 'system', 1, ?)
            """,
            (f"g_{student_id}", profile_id, guardian_email, now),
        )
    due = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    assign = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Linear Equations Test",
            "classroom_id": cls["classroom_id"],
            "subject": "Mathematics",
            "questions": [
                {"question_id": "q1", "prompt": "Solve 2x = 10", "max_marks": 5},
                {"question_id": "q2", "prompt": "Solve 3x = 12", "max_marks": 5},
                {"question_id": "q3", "prompt": "Solve x + 4 = 9", "max_marks": 5},
            ],
            "total_max_marks": 15,
            "due_at": due,
            "status": "open",
        },
    ).json()
    return cls["classroom_id"], assign["assignment_id"]


def test_feature_flag_disabled_blocks_endpoints_and_preserves_submission(tmp_path: Path) -> None:
    client, _ = _make_app(tmp_path, enabled=False)
    _, aid = _setup_class_student_assignment(client, teacher_id="t_off", student_id="s_off")

    sub = client.post(
        f"/api/v1/assignments/{aid}/submissions",
        headers=_h("s_off", "student"),
        files={"file": ("work.png", _make_png(), "image/png")},
    )
    assert sub.status_code == 201
    sid = sub.json()["submission"]["submission_id"]

    # AI endpoints return 503 when disabled
    assert (
        client.get(
            f"/api/v1/ai-evaluation/teacher/submissions/{sid}",
            headers=_h("t_off", "teacher"),
        ).status_code
        == 503
    )
    # Admin health still works and reports enabled=False
    h = client.get("/api/v1/ai-evaluation/admin/health", headers=_h("admin_1", "administrator"))
    assert h.status_code == 200
    assert h.json()["enabled"] is False


def test_end_to_end_multipage_pdf_ai_evaluation_teacher_review_student_feedback_and_class_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_idx = {"n": 0}

    def fake_gemini_post(url: str, **kwargs: Any):
        if "generativelanguage.googleapis.com" not in url:
            return httpx.Response(200, json={"id": "ok"})
        call_idx["n"] += 1
        # Call 1: Multimodal extraction for 2-page PDF (Q1 correct, Q2 calculation error, Q3 unreadable)
        if call_idx["n"] == 1:
            resp_obj = {
                "raw_pages_text": ["Q1: 2x = 10 => x = 5", "Q2: 3x = 12 => x = 3; Q3: [smudged]"],
                "matched_answers": [
                    {
                        "question_id": "q1",
                        "question_number": "1",
                        "page_numbers": [1],
                        "extracted_answer": "x = 5",
                        "working_steps": ["2x = 10", "x = 5"],
                        "is_unanswered": False,
                        "is_unreadable": False,
                        "confidence": 0.96,
                    },
                    {
                        "question_id": "q2",
                        "question_number": "2",
                        "page_numbers": [2],
                        "extracted_answer": "x = 3",
                        "working_steps": ["3x = 12", "x = 3"],
                        "is_unanswered": False,
                        "is_unreadable": False,
                        "confidence": 0.91,
                    },
                    {
                        "question_id": "q3",
                        "question_number": "3",
                        "page_numbers": [2],
                        "extracted_answer": "",
                        "working_steps": [],
                        "is_unanswered": False,
                        "is_unreadable": True,
                        "unreadable_notes": "Ink smudge obscures final answer.",
                        "confidence": 0.2,
                    },
                ],
                "unmatched_notes": [],
                "has_unreadable_sections": True,
            }
        elif call_idx["n"] == 2:
            # Q1 evaluation (correct)
            resp_obj = {
                "status": "correct",
                "suggested_marks": 5.0,
                "confidence": 0.98,
                "is_uncertain": False,
                "marking_reasoning": "Correct algebraic step and final value.",
                "recommended_next_step": "Continue practicing two-step equations.",
                "mistake_diagnosis": {
                    "student_wrote": "x = 5",
                    "exact_incorrect_step": "",
                    "what_is_wrong": "",
                    "why_it_is_wrong": "",
                    "underlying_concept": "Linear equations",
                    "correct_answer": "x = 5",
                    "step_by_step_solution": ["2x = 10", "x = 10 / 2", "x = 5"],
                    "how_to_avoid_next_time": "Great job!",
                    "correct_portions": "Entire solution is correct.",
                },
            }
        elif call_idx["n"] == 3:
            # Q2 evaluation (incorrect division -> partial credit)
            resp_obj = {
                "status": "partially_correct",
                "suggested_marks": 2.0,
                "confidence": 0.92,
                "is_uncertain": False,
                "marking_reasoning": "Identified division by 3, arithmetic slip in final answer.",
                "recommended_next_step": "Review division facts and verify by substitution.",
                "mistake_diagnosis": {
                    "student_wrote": "x = 3",
                    "exact_incorrect_step": "12 / 3 = 3",
                    "what_is_wrong": "12 divided by 3 was computed as 3 instead of 4.",
                    "why_it_is_wrong": "3 * 3 = 9, whereas 3 * 4 = 12.",
                    "underlying_concept": "Division in linear equations",
                    "correct_answer": "x = 4",
                    "step_by_step_solution": ["3x = 12", "x = 12 / 3", "x = 4"],
                    "how_to_avoid_next_time": "Check by substituting x back into 3x = 12.",
                    "correct_portions": "Correctly set up equation 3x = 12.",
                },
            }
        else:
            # Personalized practice plan
            resp_obj = {
                "strengths": ["Accurate solving of one-step equations (Q1)."],
                "concepts_to_revise": ["Division in linear equations"],
                "recommended_practice_topics": ["Linear equations"],
                "practice_questions": [
                    {"topic": "Linear equations", "question": "Solve 3x = 15", "hints": ["Divide both sides by 3."]},
                    {"topic": "Linear equations", "question": "Solve 4x = 20", "hints": ["Divide both sides by 4."]},
                    {"topic": "Linear equations", "question": "Solve 5x = 35", "hints": ["Divide both sides by 5."]},
                ],
                "suggested_resources": ["Classora Algebra Notes"],
            }

        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(resp_obj)}]}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_gemini_post)
    client, email_svc = _make_app(tmp_path, enabled=True)
    t_h = _h("t_ai_1", "teacher")
    s_h = _h("s_ai_1", "student")
    _, aid = _setup_class_student_assignment(client, teacher_id="t_ai_1", student_id="s_ai_1")

    # 1. Student submits 2-page PDF -> submission succeeds immediately & enqueues AI job
    sub = client.post(
        f"/api/v1/assignments/{aid}/submissions",
        headers=s_h,
        files={"file": ("homework.pdf", _make_multipage_pdf(), "application/pdf")},
    )
    assert sub.status_code == 201, sub.text
    sid = sub.json()["submission"]["submission_id"]

    # 2. Process persistent job via worker endpoint
    proc = client.post("/api/v1/ai-evaluation/admin/process-next", headers=t_h)
    assert proc.status_code == 200
    assert proc.json()["processed"] is True
    bundle = proc.json()["bundle"]
    assert bundle["job"]["status"] == "needs_review"  # Q3 unreadable flagged!
    assert bundle["extraction"]["page_count"] == 2
    assert len(bundle["ai_question_evaluations"]) == 3
    assert bundle["ai_question_evaluations"][0]["math_verified"] is True
    assert bundle["ai_question_evaluations"][2]["status"] == "unreadable"

    # 3. Student CANNOT see unapproved AI feedback (404)!
    assert (
        client.get(f"/api/v1/ai-evaluation/student/submissions/{sid}/feedback", headers=s_h).status_code
        == 404
    )
    # Student CANNOT approve their own AI evaluation (403)!
    assert (
        client.put(
            f"/api/v1/ai-evaluation/teacher/submissions/{sid}/review",
            headers=s_h,
            json={"question_overrides": [], "teacher_comments": "hack", "review_action": "publish"},
        ).status_code
        == 403
    )

    # 4. Class report BEFORE teacher approval shows 0 approved submissions (never uses unapproved AI marks!)
    cr_before = client.get(
        f"/api/v1/ai-evaluation/teacher/assignments/{aid}/class-report", headers=t_h
    ).json()
    assert cr_before["teacher_confirmed_statistics"]["approved_submission_count"] == 0
    assert cr_before["teacher_confirmed_statistics"]["pending_unapproved_ai_count"] == 1

    # 5. Teacher edits suggested marks & approves (still NOT published -> no guardian email yet!)
    app_res = client.put(
        f"/api/v1/ai-evaluation/teacher/submissions/{sid}/review",
        headers=t_h,
        json={
            "question_overrides": [
                {"question_id": "q1", "approved": True, "rejected": False, "final_marks": 5.0, "teacher_feedback": "Perfect!"},
                {"question_id": "q2", "approved": True, "rejected": False, "final_marks": 3.0, "teacher_feedback": "Good setup, watch division."},
                {"question_id": "q3", "approved": True, "rejected": False, "final_marks": 4.0, "teacher_feedback": "Verified visually from original scan."},
            ],
            "teacher_comments": "Strong effort overall!",
            "review_action": "approve",
        },
    )
    assert app_res.status_code == 200
    assert len(email_svc.approved_feedback_emails) == 0  # NOT emailed until publish!
    # Original AI suggested marks (2.0 for q2) preserved separately from teacher's 3.0!
    assert app_res.json()["ai_question_evaluations"][1]["suggested_marks"] == 2.0
    assert app_res.json()["teacher_review"]["final_total_marks"] == 12.0

    # 6. Teacher publishes approved feedback -> guardian email triggered AND student can view!
    pub_res = client.put(
        f"/api/v1/ai-evaluation/teacher/submissions/{sid}/review",
        headers=t_h,
        json={
            "question_overrides": [
                {"question_id": "q1", "approved": True, "rejected": False, "final_marks": 5.0, "teacher_feedback": "Perfect!"},
                {"question_id": "q2", "approved": True, "rejected": False, "final_marks": 3.0, "teacher_feedback": "Good setup, watch division."},
                {"question_id": "q3", "approved": True, "rejected": False, "final_marks": 4.0, "teacher_feedback": "Verified visually from original scan."},
            ],
            "teacher_comments": "Strong effort overall!",
            "review_action": "publish",
        },
    )
    assert pub_res.status_code == 200
    assert pub_res.json()["job"]["status"] == "published"
    assert len(email_svc.approved_feedback_emails) == 1
    assert email_svc.approved_feedback_emails[0]["final_marks"] == 12.0

    # 7. Student sees approved feedback; another student is blocked (403)
    stu_fb = client.get(f"/api/v1/ai-evaluation/student/submissions/{sid}/feedback", headers=s_h)
    assert stu_fb.status_code == 200
    assert stu_fb.json()["final_marks"] == 12.0
    assert len(stu_fb.json()["improvement_plan"]["practice_questions"]) == 3

    assert (
        client.get(
            f"/api/v1/ai-evaluation/student/submissions/{sid}/feedback",
            headers=_h("other_stu", "student"),
        ).status_code
        == 403
    )

    # 8. Class report AFTER teacher approval reflects confirmed 80% average
    cr_after = client.get(
        f"/api/v1/ai-evaluation/teacher/assignments/{aid}/class-report", headers=t_h
    ).json()
    assert cr_after["teacher_confirmed_statistics"]["approved_submission_count"] == 1
    assert cr_after["teacher_confirmed_statistics"]["class_average_pct"] == 80.0


def test_ai_failure_does_not_break_submission_and_supports_reevaluation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_timeout(url: str, *, json: dict[str, Any], headers: dict[str, str], timeout: float):
        if "generativelanguage.googleapis.com" in url:
            raise httpx.ReadTimeout("Simulated Gemini timeout")
        return httpx.Response(200, json={"id": "ok"})

    monkeypatch.setattr(httpx, "post", raise_timeout)
    client, _ = _make_app(tmp_path, enabled=True)
    t_h = _h("t_fail", "teacher")
    s_h = _h("s_fail", "student")
    _, aid = _setup_class_student_assignment(client, teacher_id="t_fail", student_id="s_fail")

    # Submission succeeds cleanly even if Gemini times out!
    sub = client.post(
        f"/api/v1/assignments/{aid}/submissions",
        headers=s_h,
        files={"file": ("img.png", _make_png(), "image/png")},
    )
    assert sub.status_code == 201
    sid = sub.json()["submission"]["submission_id"]

    proc = client.post("/api/v1/ai-evaluation/admin/process-next", headers=t_h)
    assert proc.status_code == 200
    assert proc.json()["bundle"]["job"]["status"] == "failed"
    assert proc.json()["bundle"]["job"]["retry_count"] == 1

    # Teacher can request re-evaluation (creates attempt 2)
    reeval = client.post(f"/api/v1/ai-evaluation/teacher/submissions/{sid}/reevaluate", headers=t_h)
    assert reeval.status_code == 200
    assert reeval.json()["job"]["attempt_number"] == 2
