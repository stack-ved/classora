"""Integration & unit tests for question-level AI evaluation, OCR correction,
rubric handling, and SymPy uncertainty semantics.

Acceptance criteria covered:
1. 5-question submission where 4 are readable and 1 is unreadable evaluates the
   4 readable questions normally while flagging only the 5th for teacher review.
2. Teacher can edit OCR-extracted question/answer/steps and trigger immediate
   re-evaluation on a new attempt while preserving attempt #1 immutably.
3. Rubric handling uses explicit teacher rubric when present, question marks &
   instructions when sufficient, and requests teacher input without inventing a
   marking scheme when criteria are missing.
4. Mathematical uncertainty (SymPy inconclusive/unsupported) is NEVER treated
   as proof of an incorrect answer, and SymPy Checked is distinct from Answer Correct.
5. Unpublished feedback remains inaccessible (404) to students.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import httpx
from PIL import Image, ImageDraw
import pytest

from app.ai_evaluation.math_evaluator import (
    MathematicsAIEvaluator,
    _cross_verify_math_deterministically,
)
from app.ai_evaluation.models import (
    DocumentExtractionOutput,
    ExtractedAnswerItem,
    QuestionEvalStatus,
    RubricSource,
)
from app.core.config import Settings
from app.domain.models import Assignment, AssignmentQuestion, AssignmentStatus
from app.evaluation.models import MarkingRubric, RubricCriterion
from app.main import create_app


def _h(actor_id: str, role: str) -> dict[str, str]:
    return {"X-Dev-Actor-Id": actor_id, "X-Dev-Actor-Role": role}


def _make_png(text: str = "Q1..Q5") -> bytes:
    img = Image.new("RGB", (600, 240), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((24, 80), text, fill=(0, 0, 0))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_app(tmp_path: Path) -> TestClient:
    settings = Settings(
        ENVIRONMENT="development",
        ENABLE_DEV_IDENTITY_HEADERS=True,
        SQLITE_DB_PATH=str(tmp_path / "ai_uncertainty.db"),
        DOCUMENT_STORAGE_PATH=str(tmp_path / "docs"),
        ENABLE_AI_EVALUATION_ENGINE=True,
        GEMINI_API_KEY="test_gemini_secret_key",
        AI_EVALUATION_MODEL="gemini-3.1-flash-lite",
        REMINDER_SCHEDULER_ENABLED=False,
    )
    return TestClient(create_app(settings))


def test_five_questions_four_readable_one_uncertain_and_teacher_ocr_correction_reevaluation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Acceptance test: 4 readable questions evaluate normally; only Q5 is flagged;
    teacher corrects Q5 OCR text and re-evaluates while preserving attempt #1."""

    def fake_gemini_post(url: str, *, json: dict[str, Any], **kwargs: Any):
        if "generativelanguage.googleapis.com" not in url:
            return httpx.Response(200, json={"id": "ok"})

        parts = json["contents"][0]["parts"]
        prompt_text = parts[0]["text"]

        # 1) Document extraction call (has inlineData image part)
        if len(parts) > 1:
            resp_obj = {
                "raw_pages_text": [
                    "Q1: x=5 | Q2: x=4 | Q3: x=6 | Q4: x=9 | Q5: [blurry smudge]"
                ],
                "matched_answers": [
                    {
                        "question_id": "q1",
                        "question_number": "1",
                        "page_numbers": [1],
                        "extracted_answer": "x = 5",
                        "working_steps": ["2x = 10", "x = 5"],
                        "is_unanswered": False,
                        "is_unreadable": False,
                        "confidence": 0.97,
                    },
                    {
                        "question_id": "q2",
                        "question_number": "2",
                        "page_numbers": [1],
                        "extracted_answer": "x = 4",
                        "working_steps": ["3x = 12", "x = 4"],
                        "is_unanswered": False,
                        "is_unreadable": False,
                        "confidence": 0.95,
                    },
                    {
                        "question_id": "q3",
                        "question_number": "3",
                        "page_numbers": [1],
                        "extracted_answer": "x = 6",
                        "working_steps": ["x + 2 = 8", "x = 6"],
                        "is_unanswered": False,
                        "is_unreadable": False,
                        "confidence": 0.94,
                    },
                    {
                        "question_id": "q4",
                        "question_number": "4",
                        "page_numbers": [1],
                        "extracted_answer": "x = 9",
                        "working_steps": ["2x = 20", "x = 20 / 2", "x = 9"],
                        "is_unanswered": False,
                        "is_unreadable": False,
                        "confidence": 0.92,
                    },
                    {
                        "question_id": "q5",
                        "question_number": "5",
                        "page_numbers": [1],
                        "extracted_answer": "",
                        "working_steps": [],
                        "is_unanswered": False,
                        "is_unreadable": True,
                        "unreadable_notes": "Bottom corner is folded and blurred.",
                        "confidence": 0.18,
                    },
                ],
                "unmatched_notes": [],
                "has_unreadable_sections": True,
            }
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": __import__("json").dumps(resp_obj)}]}}]},
            )

        # 2) Personalized feedback plan call
        if "Generate a supportive, educational improvement plan" in prompt_text:
            resp_obj = {
                "strengths": ["Accurate equation solving on readable questions."],
                "concepts_to_revise": ["Division check"],
                "recommended_practice_topics": ["Linear equations"],
                "practice_questions": [
                    {"topic": "Linear equations", "question": "Solve 2x = 14", "hints": ["Divide by 2"]},
                    {"topic": "Linear equations", "question": "Solve 3x = 18", "hints": ["Divide by 3"]},
                    {"topic": "Linear equations", "question": "Solve x + 5 = 12", "hints": ["Subtract 5"]},
                ],
                "suggested_resources": ["Classora Algebra Guide"],
            }
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": __import__("json").dumps(resp_obj)}]}}]},
            )

        # 3) Single-question evaluation calls
        if "Question 4" in prompt_text:
            resp_obj = {
                "status": "partially_correct",
                "suggested_marks": 2.0,
                "confidence": 0.93,
                "is_uncertain": False,
                "marking_reasoning": "Correct setup 20/2, arithmetic error in final value (9 instead of 10).",
                "recommended_next_step": "Double-check division.",
                "mistake_diagnosis": {
                    "student_wrote": "x = 9",
                    "exact_incorrect_step": "20 / 2 = 9",
                    "what_is_wrong": "20 divided by 2 is 10, not 9.",
                    "why_it_is_wrong": "2 * 10 = 20.",
                    "underlying_concept": "Division",
                    "correct_answer": "x = 10",
                    "step_by_step_solution": ["2x = 20", "x = 20 / 2", "x = 10"],
                    "how_to_avoid_next_time": "Verify by multiplying back.",
                    "correct_portions": "Correctly isolated x = 20 / 2.",
                },
            }
        else:
            expected_map = {
                "Question 1": "x = 5",
                "Question 2": "x = 4",
                "Question 3": "x = 6",
                "Question 5": "x = 7",
            }
            expected = next((v for k, v in expected_map.items() if k in prompt_text), "x = 5")
            resp_obj = {
                "status": "correct",
                "suggested_marks": 4.0,
                "confidence": 0.97,
                "is_uncertain": False,
                "marking_reasoning": "Accurate algebraic solution.",
                "recommended_next_step": "Keep up the strong work.",
                "mistake_diagnosis": {
                    "student_wrote": expected,
                    "exact_incorrect_step": "",
                    "what_is_wrong": "",
                    "why_it_is_wrong": "",
                    "underlying_concept": "Linear equations",
                    "correct_answer": expected,
                    "step_by_step_solution": [expected],
                    "how_to_avoid_next_time": "Well done!",
                    "correct_portions": "Full solution correct.",
                },
            }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": __import__("json").dumps(resp_obj)}]}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_gemini_post)
    client = _make_app(tmp_path)
    t_h = _h("t_5q", "teacher")
    s_h = _h("s_5q", "student")

    cls = client.post(
        "/api/v1/classrooms",
        headers=t_h,
        json={"name": "Grade 8 Math", "subject": "Mathematics", "grade_level": "Grade 8"},
    ).json()
    client.post(
        f"/api/v1/classrooms/invitations/{cls['invitation_code']}/join",
        headers=s_h,
        json={"display_name": "Bina Karki"},
    )
    client.put(
        "/api/v1/students/me/profile",
        headers=s_h,
        json={"full_name": "Bina Karki", "roll_number": "05", "class_name": "Grade 8"},
    )
    due = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    assign = client.post(
        "/api/v1/assignments",
        headers=t_h,
        json={
            "title": "Five Question Algebra Check",
            "classroom_id": cls["classroom_id"],
            "subject": "Mathematics",
            "questions": [
                {"question_id": "q1", "prompt": "Solve 2x = 10", "max_marks": 4},
                {"question_id": "q2", "prompt": "Solve 3x = 12", "max_marks": 4},
                {"question_id": "q3", "prompt": "Solve x + 2 = 8", "max_marks": 4},
                {"question_id": "q4", "prompt": "Solve 2x = 20", "max_marks": 4},
                {"question_id": "q5", "prompt": "Solve x + 3 = 10", "max_marks": 4},
            ],
            "total_max_marks": 20,
            "due_at": due,
            "status": "open",
        },
    ).json()
    aid = assign["assignment_id"]

    sub = client.post(
        f"/api/v1/assignments/{aid}/submissions",
        headers=s_h,
        files={"file": ("five_q.png", _make_png(), "image/png")},
    )
    assert sub.status_code == 201
    sid = sub.json()["submission"]["submission_id"]

    # Process attempt #1
    proc = client.post("/api/v1/ai-evaluation/admin/process-next", headers=t_h)
    assert proc.status_code == 200
    bundle1 = proc.json()["bundle"]
    q_by_id = {q["question_id"]: q for q in bundle1["ai_question_evaluations"]}
    assert len(q_by_id) == 5

    # Q1, Q2, Q3 evaluated normally as correct; Q4 evaluated as partially_correct (SymPy checked != Answer Correct!)
    for qid in ("q1", "q2", "q3"):
        assert q_by_id[qid]["status"] == "correct"
        assert q_by_id[qid]["evaluation_state"] == "evaluated"
        assert q_by_id[qid]["is_uncertain"] is False
        assert q_by_id[qid]["sympy_checked"] is True
        assert q_by_id[qid]["answer_correct"] is True
        assert q_by_id[qid]["suggested_marks"] == 4.0

    assert q_by_id["q4"]["status"] == "partially_correct"
    assert q_by_id["q4"]["evaluation_state"] == "partially_evaluated"
    assert q_by_id["q4"]["is_uncertain"] is False
    assert q_by_id["q4"]["sympy_checked"] is True
    assert q_by_id["q4"]["answer_correct"] is None  # partially_correct is distinct from SymPy checked!
    assert q_by_id["q4"]["suggested_marks"] == 2.0

    # ONLY Q5 is flagged for review
    assert q_by_id["q5"]["status"] == "unreadable"
    assert q_by_id["q5"]["evaluation_state"] == "requires_review"
    assert q_by_id["q5"]["is_uncertain"] is True
    assert "folded and blurred" in q_by_id["q5"]["uncertainty_reason"]
    assert q_by_id["q5"]["ocr_confidence"] == pytest.approx(0.18)

    # Teacher corrects OCR for Q5 and re-evaluates immediately
    reeval = client.post(
        f"/api/v1/ai-evaluation/teacher/submissions/{sid}/reevaluate",
        headers=t_h,
        json={
            "ocr_corrections": [
                {
                    "question_id": "q5",
                    "corrected_question_text": "Solve x + 3 = 10",
                    "corrected_student_answer": "x = 7",
                    "corrected_working_steps": ["x + 3 = 10", "x = 10 - 3", "x = 7"],
                }
            ],
            "process_immediately": True,
        },
    )
    assert reeval.status_code == 200
    body2 = reeval.json()
    assert body2["processed"] is True
    bundle2 = body2["bundle"]
    assert bundle2["job"]["attempt_number"] == 2

    q2_by_id = {q["question_id"]: q for q in bundle2["ai_question_evaluations"]}
    assert q2_by_id["q5"]["status"] == "correct"
    assert q2_by_id["q5"]["evaluation_state"] == "evaluated"
    assert q2_by_id["q5"]["is_uncertain"] is False
    assert q2_by_id["q5"]["sympy_checked"] is True
    assert q2_by_id["q5"]["answer_correct"] is True
    assert q2_by_id["q5"]["teacher_corrected_ocr"] is True
    assert q2_by_id["q5"]["suggested_marks"] == 4.0

    # Attempt #1's immutable AI question evaluations are preserved in DB & audit log records OCR correction
    with client.app.state.db_manager.read_connection() as conn:
        jobs = conn.execute(
            "SELECT job_id, attempt_number FROM ai_evaluation_jobs WHERE submission_id = ? ORDER BY attempt_number",
            (sid,),
        ).fetchall()
        assert len(jobs) == 2
        attempt1_q5 = conn.execute(
            "SELECT status, suggested_marks FROM ai_question_evaluations WHERE job_id = ? AND question_id = 'q5'",
            (jobs[0]["job_id"],),
        ).fetchone()
        assert attempt1_q5["status"] == "unreadable"
        assert attempt1_q5["suggested_marks"] == 0.0

        audits = conn.execute(
            "SELECT action FROM ai_evaluation_audit_logs WHERE submission_id = ?",
            (sid,),
        ).fetchall()
        assert any(a["action"] == "teacher_ocr_corrections_submitted" for a in audits)

    # Unpublished feedback remains completely hidden from student (404)
    assert (
        client.get(
            f"/api/v1/ai-evaluation/student/submissions/{sid}/feedback",
            headers=s_h,
        ).status_code
        == 404
    )


def test_rubric_handling_and_sympy_uncertainty_never_marks_incorrect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify:
    - Existing teacher rubric is used when present (`teacher_rubric`).
    - Question marks + instructions are used when sufficient (`question_marks_and_instructions`).
    - Missing/insufficient criteria requests teacher input without inventing a marking scheme
      (`missing_criteria_needs_teacher_input`, 0 marks, needs_review).
    - SymPy INCONCLUSIVE/UNSUPPORTED never proves an answer is incorrect.
    """
    settings = Settings(
        ENVIRONMENT="development",
        GEMINI_API_KEY="test_key",
        AI_EVALUATION_MODEL="gemini-3.1-flash-lite",
    )
    evaluator = MathematicsAIEvaluator(settings)

    rubric_q1 = MarkingRubric(
        rubric_version_id="rub_q1_v1",
        question_id="q1",
        max_marks=5.0,
        criteria=[
            RubricCriterion(
                criterion_id="c1",
                description="Correct final value x = 5",
                expected_math="x = 5",
                marks=5.0,
            )
        ],
    )
    now = datetime.now(timezone.utc)
    assignment = Assignment(
        assignment_id="asgn_rubric_test",
        teacher_id="t_1",
        title="Rubric & Uncertainty Test",
        subject="Mathematics",
        questions=[
            AssignmentQuestion(
                question_id="q1",
                prompt="Solve 2x = 10",
                max_marks=5.0,
                rubric_version_id="rub_q1_v1",
                rubric=rubric_q1,
            ),
            AssignmentQuestion(
                question_id="q2",
                prompt="Evaluate integral of sin(x) dx",
                max_marks=5.0,
            ),
            AssignmentQuestion(
                question_id="q3",
                prompt="See teacher rubric pending",
                max_marks=5.0,
            ),
        ],
        total_max_marks=15.0,
        created_at=now,
        status=AssignmentStatus.OPEN,
    )

    extraction = DocumentExtractionOutput(
        page_count=1,
        detected_subject="Mathematics",
        raw_pages_text=["Q1: x=5; Q2: -cos(x) + C; Q3: My response"],
        matched_answers=[
            ExtractedAnswerItem(
                question_id="q1",
                question_number="1",
                extracted_answer="x = 5",
                working_steps=["2x = 10", "x = 5"],
                confidence=0.98,
            ),
            ExtractedAnswerItem(
                question_id="q2",
                question_number="2",
                extracted_answer="-cos(x) + C",
                working_steps=[],
                confidence=0.90,
            ),
            ExtractedAnswerItem(
                question_id="q3",
                question_number="3",
                extracted_answer="My custom response",
                working_steps=[],
                confidence=0.90,
            ),
        ],
    )

    gemini_calls: list[str] = []

    def fake_gemini_post(url: str, *, json: dict[str, Any], **kwargs: Any):
        prompt = json["contents"][0]["parts"][0]["text"]
        gemini_calls.append(prompt)
        if "Question 1" in prompt:
            resp_obj = {
                "status": "correct",
                "suggested_marks": 5.0,
                "confidence": 0.99,
                "is_uncertain": False,
                "marking_reasoning": "Matches teacher rubric.",
                "recommended_next_step": "Great.",
                "mistake_diagnosis": {
                    "student_wrote": "x = 5",
                    "exact_incorrect_step": "",
                    "what_is_wrong": "",
                    "why_it_is_wrong": "",
                    "underlying_concept": "Linear equations",
                    "correct_answer": "x = 5",
                    "step_by_step_solution": ["x = 5"],
                    "how_to_avoid_next_time": "Great.",
                    "correct_portions": "All.",
                },
            }
        else:
            # Simulate AI wrongly calling Q2 incorrect while SymPy cannot verify unsupported trig notation
            resp_obj = {
                "status": "incorrect",
                "suggested_marks": 0.0,
                "confidence": 0.55,
                "is_uncertain": False,
                "marking_reasoning": "Uncertain trig expression.",
                "recommended_next_step": "Check trig integral.",
                "mistake_diagnosis": {
                    "student_wrote": "-cos(x) + C",
                    "exact_incorrect_step": "-cos(x) + C",
                    "what_is_wrong": "Potential sign mismatch.",
                    "why_it_is_wrong": "Check derivative.",
                    "underlying_concept": "Integration",
                    "correct_answer": "-cos(x) + C",
                    "step_by_step_solution": ["-cos(x) + C"],
                    "how_to_avoid_next_time": "Differentiate to verify.",
                    "correct_portions": "",
                },
            }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": __import__("json").dumps(resp_obj)}]}}]},
        )

    monkeypatch.setattr(httpx, "post", fake_gemini_post)
    evals = evaluator.evaluate_extracted_answers(assignment=assignment, extraction=extraction)
    by_id = {e.question_id: e for e in evals}

    # Q1 used explicit teacher rubric
    assert by_id["q1"].rubric_source == RubricSource.TEACHER_RUBRIC
    assert by_id["q1"].status == QuestionEvalStatus.CORRECT
    assert by_id["q1"].math_verified is True

    # Q2 used question marks & instructions; SymPy UNSUPPORTED_NOTATION prevented treating uncertainty as INCORRECT
    assert by_id["q2"].rubric_source == RubricSource.QUESTION_MARKS_AND_INSTRUCTIONS
    assert by_id["q2"].math_verified is False
    assert by_id["q2"].is_uncertain is True
    assert by_id["q2"].status == QuestionEvalStatus.NEEDS_REVIEW  # Never left as INCORRECT!
    assert "not proof of an incorrect answer" in by_id["q2"].math_verification_notes.lower()

    # Q3 had missing marking criteria -> NEVER called Gemini to invent a marking scheme!
    assert len(gemini_calls) == 2
    assert by_id["q3"].rubric_source == RubricSource.MISSING_CRITERIA_NEEDS_TEACHER_INPUT
    assert by_id["q3"].status == QuestionEvalStatus.NEEDS_REVIEW
    assert by_id["q3"].is_uncertain is True
    assert by_id["q3"].suggested_marks == 0.0
    assert "not invent a marking scheme" in by_id["q3"].uncertainty_reason.lower()

    # Direct check of _cross_verify_math_deterministically for x = 4 vs x = 5:
    # math_verified=True (SymPy Checked) even when student answer is NOT equivalent!
    mv, notes, unc = _cross_verify_math_deterministically(
        student_answer="x = 4",
        working_steps=["2x = 10", "x = 10 / 2", "x = 4"],
        ai_correct_answer="x = 5",
        ai_status=QuestionEvalStatus.PARTIALLY_CORRECT,
    )
    assert mv is True
    assert unc is False
    assert "NOT mathematically equivalent" in notes
