"""Phase 5 Classroom Intelligence & Teacher Decision-Support integration tests.

Verifies:
- All 7 mandatory realistic end-to-end scenarios (distributive error + follow-through,
  alternative valid method, correct answer with invalid reasoning, unclear handwriting/OCR,
  partially completed solution, ambiguous question / missing rubric, teacher override preserving
  original AI assessment).
- All 15 categories from the synthetic validation fixture dataset.
- Anti-generic pedagogical feedback rules & PII-free versioned prompts.
"""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time

from app.document_processing.models import DocumentFormat
from app.domain import (
    Assignment,
    AssignmentQuestion,
    AssignmentStatus,
    QuestionMarkAdjustment,
    SubmissionDocumentMetadata,
    TeacherReviewDecision,
)
from app.evaluation.classroom_intelligence import (
    EvaluationDecisionState,
    FairMarkingClassification,
    analyze_classroom_intelligence,
)
from app.evaluation.models import CriterionType, MarkingRubric, RubricCriterion
from app.evaluation.pipeline import evaluate_submission
from app.evaluation.prompts import (
    PROMPT_REGISTRY_VERSION,
    build_anonymised_reasoning_prompt,
)
from app.evaluation.workbench_evidence import SubmissionAnalysisEvidence
from app.math_engine.models import MathSolution, MathStep
from app.persistence.database import DatabaseManager
from app.persistence.repositories import (
    AssignmentRepository,
    StudentResultRepository,
    SubmissionRepository,
    TeacherReviewRepository,
)

_FIXTURES_PATH = (
    Path(__file__).resolve().parent.parent / "datasets" / "classroom_validation_fixtures.json"
)

_FORBIDDEN_GENERIC_PHRASES = (
    "try harder",
    "study more",
    "good job",
    "incorrect answer.",
)


def _run_case(case: dict):
    rubric = None
    if case.get("rubric") is not None:
        r_cfg = case["rubric"]
        rubric = MarkingRubric(
            question_id=r_cfg["question_id"],
            max_marks=r_cfg["max_marks"],
            criteria=[
                RubricCriterion(
                    criterion_id=c["criterion_id"],
                    description=c["description"],
                    criterion_type=CriterionType(c["criterion_type"]),
                    expected_math=c.get("expected_math"),
                    marks=c["marks"],
                )
                for c in r_cfg["criteria"]
            ],
        )

    steps = case.get("student_steps") or []
    solution = (
        MathSolution(
            steps=[MathStep(index=i, text=t) for i, t in enumerate(steps, start=1)]
        )
        if steps
        else None
    )

    pipeline_res = None
    if rubric is not None and solution is not None and case.get("ocr_status") == "completed":
        pipeline_res = evaluate_submission(
            solution,
            rubric,
            submission_id=case["case_id"],
        )

    return analyze_classroom_intelligence(
        question_prompt=case.get("question_prompt"),
        rubric=rubric,
        solution=solution,
        pipeline_result=pipeline_res,
        ocr_status=case.get("ocr_status", "completed"),
        ocr_warnings=case.get("ocr_warnings", []),
        extracted_text="\n".join(steps),
    )


def test_all_15_classroom_validation_fixtures_and_metrics() -> None:
    dataset = json.loads(_FIXTURES_PATH.read_text(encoding="utf-8"))
    assert dataset["data_origin"] == "synthetic_regression_fixture"
    cases = dataset["cases"]
    assert len(cases) == 15

    t0 = time.perf_counter()
    mark_errors: list[float] = []
    escalation_matches = 0
    generic_feedback_violations = 0
    ocr_false_negatives = 0

    for case in cases:
        report = _run_case(case)
        assert report.is_provisional is True
        assert report.requires_teacher_review is True
        assert report.prompt_version == PROMPT_REGISTRY_VERSION

        # Verify expected decision state
        assert report.decision_state.value == case["expected_decision_state"], (
            f"{case['case_id']}: expected {case['expected_decision_state']}, got {report.decision_state.value}"
        )
        escalation_matches += 1

        # Verify expected fair marking classification when specified
        if "expected_classification" in case:
            assert report.marking_classification.value == case["expected_classification"], (
                f"{case['case_id']}: expected {case['expected_classification']}, got {report.marking_classification.value}"
            )

        # Verify expected suggested marks & MAE
        exp_marks = case.get("expected_suggested_marks")
        if exp_marks is None:
            assert report.suggested_marks is None, f"{case['case_id']}: expected None marks"
        else:
            assert report.suggested_marks is not None
            mark_errors.append(abs(report.suggested_marks - exp_marks))
            assert report.suggested_marks == exp_marks

        # Verify follow-through detection (Scenario 1)
        if case.get("expected_follow_through_valid"):
            assert report.follow_through_valid is True

        # Verify misconception detection precision
        if "expected_misconception_code" in case:
            codes = [m.misconception_code for m in report.suspected_misconceptions]
            assert case["expected_misconception_code"] in codes
            assert all(m.cited_evidence for m in report.suspected_misconceptions)

        # OCR uncertainty must NEVER assert student misconceptions or assign zero marks
        if case.get("ocr_status") in ("partial", "failed", "empty"):
            if report.suspected_misconceptions or report.suggested_marks == 0.0:
                ocr_false_negatives += 1
            assert report.suspected_misconceptions == []
            assert report.suggested_marks is None

        # Verify zero generic platitudes in pedagogical feedback
        fb_blob = " ".join(
            [
                *report.pedagogical_feedback.what_understood_correctly,
                *report.pedagogical_feedback.what_needs_improvement,
                report.pedagogical_feedback.why_error_occurred or "",
                report.pedagogical_feedback.how_to_correct or "",
                report.pedagogical_feedback.next_learning_activity,
            ]
        ).lower()
        for phrase in _FORBIDDEN_GENERIC_PHRASES:
            if phrase in fb_blob:
                generic_feedback_violations += 1

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert escalation_matches == 15
    assert ocr_false_negatives == 0
    assert generic_feedback_violations == 0
    assert sum(mark_errors) / len(mark_errors) == 0.0
    assert elapsed_ms < 5000.0


def test_scenario_7_teacher_override_preserves_original_ai_assessment_and_controls_publication(
    tmp_path: Path,
) -> None:
    """Scenario 7: Teacher overrides AI marks/feedback; original AI analysis remains intact."""
    db = DatabaseManager(tmp_path / "phase5_override.sqlite3")
    db.initialize_schema()

    assign_repo = AssignmentRepository(db)
    sub_repo = SubmissionRepository(db)
    review_repo = TeacherReviewRepository(db)
    student_repo = StudentResultRepository(db)

    now = datetime.now(timezone.utc)
    rubric = MarkingRubric(
        question_id="q1",
        max_marks=4.0,
        criteria=[
            RubricCriterion(
                criterion_id="c1",
                description="Expand to 2x + 6 = 14",
                criterion_type=CriterionType.INTERMEDIATE_STEP,
                expected_math="2x + 6 = 14",
                marks=2.0,
            ),
            RubricCriterion(
                criterion_id="c2",
                description="Final answer x = 4",
                criterion_type=CriterionType.FINAL_ANSWER,
                expected_math="x = 4",
                marks=2.0,
            ),
        ],
    )
    assign_repo.create(
        Assignment(
            assignment_id="assign_p5_01",
            teacher_id="teacher_1",
            title="Bracketed Equations",
            description="Solve showing steps.",
            questions=[
                AssignmentQuestion(
                    question_id="q1",
                    prompt="Solve 2(x + 3) = 14",
                    max_marks=4.0,
                    rubric=rubric,
                )
            ],
            total_max_marks=4.0,
            created_at=now,
            published_at=now,
            status=AssignmentStatus.OPEN,
        )
    )

    # Student commits distributive error but executes valid follow-through (Scenario 1)
    sol = MathSolution(
        steps=[
            MathStep(index=1, text="2*(x + 3) = 14"),
            MathStep(index=2, text="2x + 3 = 14"),
            MathStep(index=3, text="2x = 11"),
            MathStep(index=4, text="x = 5.5"),
        ]
    )
    pipe = evaluate_submission(sol, rubric, submission_id="sub_p5_01")
    ci = analyze_classroom_intelligence(
        question_prompt="Solve 2(x + 3) = 14",
        rubric=rubric,
        solution=sol,
        pipeline_result=pipe,
        ocr_status="completed",
        extracted_text="2(x + 3) = 14\n2x + 3 = 14\n2x = 11\nx = 5.5",
    )
    assert ci.suggested_marks == 0.0
    assert ci.follow_through_valid is True
    assert ci.suspected_misconceptions[0].misconception_code == "distributive_property_omission"

    sub_repo.create_submission(
        "assign_p5_01",
        submission_id="sub_p5_01",
        student_id="student_1",
        document_metadata=SubmissionDocumentMetadata(
            filename="distributive.png",
            source_format=DocumentFormat.PNG,
            mime_type="image/png",
            file_size_bytes=512,
            page_count=1,
        ),
        submitted_at=now + timedelta(minutes=1),
    )
    sub_repo.start_processing("sub_p5_01", updated_at=now + timedelta(minutes=2))
    # Persist original AI ClassroomIntelligenceReport in submissions.analysis_evidence_json
    orig_evidence = SubmissionAnalysisEvidence(
        extracted_text="2(x + 3) = 14\n2x + 3 = 14\n2x = 11\nx = 5.5",
        ocr_status="completed",
        classroom_intelligence=ci,
    )
    with db.transaction() as conn:
        conn.execute(
            "UPDATE submissions SET status = ?, analysis_evidence_json = ?, updated_at = ? WHERE submission_id = ?",
            (
                "ready_for_teacher_review",
                orig_evidence.model_dump_json(),
                (now + timedelta(minutes=3)).isoformat(),
                "sub_p5_01",
            ),
        )

    # Teacher overrides AI's 0/4 suggestion and awards 2.0/4.0 follow-through partial credit
    sub_repo.begin_teacher_review("sub_p5_01", teacher_id="teacher_1", started_at=now + timedelta(minutes=4))
    review_repo.save_review(
        "sub_p5_01",
        TeacherReviewDecision(
            review_id="rev_p5_01",
            submission_id="sub_p5_01",
            teacher_id="teacher_1",
            ocr_corrections=[],
            question_adjustments=[
                QuestionMarkAdjustment(
                    question_id="q1",
                    provisional_marks=0.0,
                    confirmed_marks=2.0,
                    max_marks=4.0,
                    adjustment_reason="Awarded 2 marks for valid error-carried-forward algebra.",
                )
            ],
            confirmed_total_marks=2.0,
            max_marks=4.0,
            teacher_feedback="You forgot to multiply 2 by 3, but your remaining steps were accurate.",
            reviewed_at=now + timedelta(minutes=5),
        ),
        updated_at=now + timedelta(minutes=5),
    )
    review_repo.approve_review("sub_p5_01", teacher_id="teacher_1", approved_at=now + timedelta(minutes=6))
    review_repo.release_result("sub_p5_01", teacher_id="teacher_1", released_at=now + timedelta(minutes=7))

    # 1. Original AI assessment is STILL preserved completely untouched!
    stored_ai = sub_repo.get_analysis_evidence("sub_p5_01")
    assert stored_ai is not None and stored_ai.classroom_intelligence is not None
    assert stored_ai.classroom_intelligence.suggested_marks == 0.0
    assert stored_ai.classroom_intelligence.follow_through_valid is True

    # 2. Student receives ONLY the teacher's approved 2.0/4.0 override and teacher feedback!
    released = student_repo.get_released_result("sub_p5_01", student_id="student_1")
    assert released.confirmed_total_marks == 2.0
    assert "forgot to multiply 2 by 3" in released.teacher_feedback


def test_versioned_reasoning_prompt_excludes_student_pii() -> None:
    prompt = build_anonymised_reasoning_prompt(
        question_prompt="Solve 2(x + 3) = 14",
        student_steps=["2(x + 3) = 14", "2x + 3 = 14", "2x = 11", "x = 5.5"],
        rubric_summary="c1: 2x + 6 = 14 (2 marks); c2: x = 4 (2 marks)",
        sympy_verification_summary="Step 2 invalid; Steps 3-4 valid follow-through.",
    )
    assert PROMPT_REGISTRY_VERSION in prompt
    assert "2x + 3 = 14" in prompt
    assert "NYM-" not in prompt
