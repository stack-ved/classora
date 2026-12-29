"""Phase 1 unit tests: Feature flag default, Pydantic contracts, subject registry, persistent repository."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError
import pytest

from app.ai_evaluation import (
    AIEvaluationJobStatus,
    AIEvaluationRepository,
    DocumentExtractionOutput,
    MistakeDiagnosis,
    PerformanceOverview,
    PersonalizedFeedbackOutput,
    QuestionEvalStatus,
    QuestionEvaluationOutput,
    SubjectRegistry,
    TeacherQuestionOverride,
)
from app.core.config import Settings
from app.domain import Assignment, AssignmentQuestion, AssignmentStatus, SubmissionDocumentMetadata
from app.persistence import AssignmentRepository, DatabaseManager, SubmissionRepository


def test_feature_flag_is_false_by_default() -> None:
    s = Settings(_env_file=None)
    assert s.ENABLE_AI_EVALUATION_ENGINE is False


def test_question_evaluation_rejects_marks_exceeding_max() -> None:
    with pytest.raises(ValidationError):
        QuestionEvaluationOutput(
            question_id="q1",
            question_number="1",
            question_text="Solve 2x = 6",
            status=QuestionEvalStatus.CORRECT,
            suggested_marks=6.0,
            max_marks=5.0,
        )


def test_subject_registry_normalization() -> None:
    reg = SubjectRegistry()
    assert reg.normalize_subject("Maths") == "mathematics"
    assert reg.normalize_subject("  Science ") == "science"


def test_persistent_job_queue_duplicate_prevention_crash_recovery_and_immutable_ai_separation(
    tmp_path: Path,
) -> None:
    db = DatabaseManager(tmp_path / "ai_p1.db")
    db.initialize_schema()

    now = datetime.now(timezone.utc)
    assign_repo = AssignmentRepository(db)
    assign_repo.create(
        Assignment(
            assignment_id="assign_p1",
            teacher_id="t_1",
            title="Algebra 1",
            questions=[AssignmentQuestion(question_id="q1", prompt="Solve 2x=10", max_marks=5)],
            total_max_marks=5,
            created_at=now,
            status=AssignmentStatus.OPEN,
        )
    )
    sub_repo = SubmissionRepository(db)
    sub_repo.create_submission(
        "assign_p1",
        submission_id="sub_p1",
        student_id="stu_1",
        document_metadata=SubmissionDocumentMetadata(
            filename="work.png",
            source_format="png",
            mime_type="image/png",
            file_size_bytes=128,
            page_count=1,
        ),
        submitted_at=now,
    )

    repo = AIEvaluationRepository(db)

    # 1. Enqueue job & verify duplicate prevention
    j1 = repo.enqueue_job(
        submission_id="sub_p1",
        assignment_id="assign_p1",
        student_actor_id="stu_1",
        student_profile_id=None,
        teacher_id="t_1",
        classroom_id=None,
        subject="Mathematics",
        model_name="gemini-3.1-flash-lite",
        actor_id="stu_1",
    )
    j_dup = repo.enqueue_job(
        submission_id="sub_p1",
        assignment_id="assign_p1",
        student_actor_id="stu_1",
        student_profile_id=None,
        teacher_id="t_1",
        classroom_id=None,
        subject="Mathematics",
        model_name="gemini-3.1-flash-lite",
        actor_id="stu_1",
    )
    assert j1["job_id"] == j_dup["job_id"]

    # 2. Claim job & simulate crash recovery
    claimed = repo.claim_next_due_job()
    assert claimed is not None and claimed["status"] == AIEvaluationJobStatus.PROCESSING.value
    assert repo.claim_next_due_job() is None  # already claimed

    recovered = repo.recover_stale_processing_jobs()
    assert recovered == 1
    reclaimed = repo.claim_next_due_job()
    assert reclaimed is not None and reclaimed["job_id"] == j1["job_id"]

    # 3. Save immutable AI results & verify teacher edits stay separate
    bundle = repo.save_ai_results(
        j1["job_id"],
        extraction=DocumentExtractionOutput(page_count=1, raw_pages_text=["2x = 10, x = 4"]),
        question_evaluations=[
            QuestionEvaluationOutput(
                question_id="q1",
                question_number="1",
                question_text="Solve 2x=10",
                student_answer_text="x = 4",
                status=QuestionEvalStatus.PARTIALLY_CORRECT,
                suggested_marks=2.0,
                max_marks=5.0,
                mistake_diagnosis=MistakeDiagnosis(
                    student_wrote="x = 4",
                    exact_incorrect_step="10 / 2 = 4",
                    what_is_wrong="Arithmetic division error.",
                    why_it_is_wrong="10 divided by 2 equals 5, not 4.",
                    underlying_concept="Basic division",
                    correct_answer="x = 5",
                    step_by_step_solution=["2x = 10", "x = 10 / 2", "x = 5"],
                    how_to_avoid_next_time="Check by substituting back: 2(5) = 10.",
                ),
            )
        ],
        feedback=PersonalizedFeedbackOutput(
            overview=PerformanceOverview(
                suggested_marks=2.0,
                total_possible_marks=5.0,
                percentage=40.0,
                correct_count=0,
                partially_correct_count=1,
                incorrect_count=0,
                unanswered_count=0,
                needs_review_count=0,
            ),
            conceptual_weaknesses=["Basic division"],
            strengths=["Correctly isolated the variable"],
        ),
    )
    assert bundle["job"]["status"] == AIEvaluationJobStatus.TEACHER_REVIEW.value

    reviewed = repo.save_teacher_review(
        submission_id="sub_p1",
        teacher_id="t_1",
        question_overrides=[
            TeacherQuestionOverride(
                question_id="q1", approved=True, final_marks=3.0, teacher_feedback="Good setup!"
            )
        ],
        teacher_comments="Nice effort.",
        review_action="approve",
    )
    # Original AI suggested marks (2.0) MUST remain untouched while teacher final marks = 3.0!
    assert reviewed["ai_question_evaluations"][0]["suggested_marks"] == 2.0
    assert reviewed["teacher_review"]["final_total_marks"] == 3.0
    assert reviewed["job"]["status"] == AIEvaluationJobStatus.APPROVED.value
