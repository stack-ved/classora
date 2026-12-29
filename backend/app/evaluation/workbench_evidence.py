"""Lightweight, byte-free mathematical analysis evidence and personalized feedback builder.

Grounded strictly in the existing Phase 2–4 OCR and symbolic evaluation outputs
(`TeacherReviewPackage`). Never invents an independent AI evaluator, never stores raw
image bytes, and never finalizes or publishes grades.
"""

from __future__ import annotations

from typing import Any

from app.evaluation.assignment_workflow import AssignmentWorkflowResult
from app.evaluation.classroom_intelligence import (
    ClassroomIntelligenceReport,
    analyze_classroom_intelligence,
)
from app.schemas.common import MarksValue, MaxMarksValue, NyayaBaseSchema


class ExtractedBlockView(NyayaBaseSchema):
    page_number: int
    reading_order: int
    text: str
    block_type: str
    confidence: float | None = None


class StepReasoningView(NyayaBaseSchema):
    step_index: int
    from_text: str
    to_text: str
    status: str
    explanation: str


class CriterionAnalysisView(NyayaBaseSchema):
    criterion_id: str
    status: str
    awarded_marks: MarksValue | None = None
    max_marks: MaxMarksValue
    student_text: str | None = None
    expected_math: str | None = None
    explanation: str
    requires_human_review: bool = False


class PersonalizedFeedbackDraft(NyayaBaseSchema):
    """Structured personalized feedback grounded in real mathematical evaluation evidence."""

    strengths: list[str] = []
    misconceptions: list[str] = []
    incorrect_steps: list[str] = []
    suggested_corrections: list[str] = []
    recommended_practice_topics: list[str] = []


class SubmissionAnalysisEvidence(NyayaBaseSchema):
    """Persisted, byte-free snapshot of OCR transcription and provisional math analysis."""

    extracted_text: str = ""
    extracted_blocks: list[ExtractedBlockView] = []
    ocr_status: str = "unavailable"
    ocr_warnings: list[str] = []
    document_warnings: list[str] = []
    step_transitions: list[StepReasoningView] = []
    criterion_analyses: list[CriterionAnalysisView] = []
    detected_mistakes: list[str] = []
    uncertain_items: list[str] = []
    feedback_draft: PersonalizedFeedbackDraft = PersonalizedFeedbackDraft()
    classroom_intelligence: ClassroomIntelligenceReport | None = None


def build_analysis_evidence_from_workflow(
    workflow_result: AssignmentWorkflowResult,
) -> SubmissionAnalysisEvidence:
    """Extract a clean, byte-free analysis snapshot from `AssignmentWorkflowResult`."""
    pkg = workflow_result.review_package
    if pkg is None:
        ci_unavailable = analyze_classroom_intelligence(
            ocr_status="unavailable",
            ocr_warnings=[workflow_result.explanation],
            extracted_text="",
        )
        return SubmissionAnalysisEvidence(
            ocr_status="unavailable",
            ocr_warnings=[workflow_result.explanation],
            uncertain_items=[workflow_result.explanation],
            feedback_draft=PersonalizedFeedbackDraft(
                misconceptions=["Automated OCR/evaluation was unavailable for this submission."],
                recommended_practice_topics=["Review original handwritten steps with teacher"],
            ),
            classroom_intelligence=ci_unavailable,
        )

    ocr = pkg.ocr_result
    page_texts: list[str] = []
    blocks_out: list[ExtractedBlockView] = []
    for page in ocr.pages:
        if page.extracted_text.strip():
            page_texts.append(f"[Page {page.page_number}]\n{page.extracted_text.strip()}")
        for blk in page.blocks:
            blocks_out.append(
                ExtractedBlockView(
                    page_number=page.page_number,
                    reading_order=blk.reading_order,
                    text=blk.text,
                    block_type=blk.block_type.value,
                    confidence=blk.confidence,
                )
            )

    steps_out: list[StepReasoningView] = []
    criteria_out: list[CriterionAnalysisView] = []
    strengths: list[str] = []
    misconceptions: list[str] = []
    incorrect_steps: list[str] = []
    suggested_corrections: list[str] = []
    practice_topics: list[str] = []
    detected_mistakes: list[str] = []
    uncertain_items: list[str] = list(pkg.ocr_warnings) + list(pkg.document_warnings)

    pipeline_res = pkg.ocr_evaluation.pipeline_result
    if pipeline_res is not None:
        sv = pipeline_res.step_verification
        if sv is not None:
            for tr in sv.transitions:
                st_val = tr.status.value
                steps_out.append(
                    StepReasoningView(
                        step_index=tr.step_index,
                        from_text=tr.previous_step,
                        to_text=tr.current_step,
                        status=st_val,
                        explanation=tr.explanation,
                    )
                )
                if st_val == "valid":
                    strengths.append(f"Valid algebraic transition: {tr.previous_step} → {tr.current_step}")
                elif st_val == "invalid":
                    msg = f"Step {tr.step_index}: '{tr.previous_step}' → '{tr.current_step}' ({tr.explanation})"
                    detected_mistakes.append(msg)
                    incorrect_steps.append(msg)
                    misconceptions.append("Algebraic equivalence was not preserved in an intermediate step.")
                    practice_topics.append("Step-by-step algebraic equivalence & sign rules")
                else:
                    uncertain_items.append(
                        f"Step {tr.step_index} requires teacher verification: {tr.explanation}"
                    )

        reval = pipeline_res.evaluation
        if reval is not None:
            for cr in reval.criterion_results:
                ev = cr.evidence
                cr_status = cr.status.value
                criteria_out.append(
                    CriterionAnalysisView(
                        criterion_id=cr.criterion_id,
                        status=cr_status,
                        awarded_marks=cr.awarded_marks,
                        max_marks=cr.max_marks,
                        student_text=ev.student_text if ev else None,
                        expected_math=ev.expected_math if ev else None,
                        explanation=cr.explanation,
                        requires_human_review=cr.requires_human_review,
                    )
                )
                if cr_status == "satisfied":
                    strengths.append(f"Criterion {cr.criterion_id} satisfied ({cr.awarded_marks}/{cr.max_marks}).")
                elif cr_status == "not_satisfied":
                    detected_mistakes.append(f"Criterion {cr.criterion_id}: {cr.explanation}")
                    if ev and ev.expected_math:
                        suggested_corrections.append(
                            f"For {cr.criterion_id}, expected mathematically equivalent form: {ev.expected_math}"
                        )
                    practice_topics.append("Linear and polynomial equation solving")
                elif cr.requires_human_review:
                    uncertain_items.append(f"Criterion {cr.criterion_id}: {cr.explanation}")

    # Deduplicate lists while preserving order
    def _dedup(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for x in items:
            if x and x not in seen:
                seen.add(x)
                out.append(x)
        return out

    joined_text = "\n\n".join(page_texts)
    ci_report = analyze_classroom_intelligence(
        rubric=None,
        solution=pkg.ocr_evaluation.solution_candidate,
        pipeline_result=pipeline_res,
        ocr_status=ocr.status.value,
        ocr_warnings=_dedup(list(pkg.ocr_warnings)),
        document_warnings=_dedup(list(pkg.document_warnings)),
        extracted_text=joined_text,
    )

    # Enrich feedback_draft from evidence-grounded ClassroomIntelligenceReport
    for misc in ci_report.suspected_misconceptions:
        misconceptions.append(f"{misc.label}: {misc.explanation}")
        suggested_corrections.append(misc.teaching_intervention)
        practice_topics.append(misc.follow_up_activity)

    return SubmissionAnalysisEvidence(
        extracted_text=joined_text,
        extracted_blocks=blocks_out,
        ocr_status=ocr.status.value,
        ocr_warnings=_dedup(list(pkg.ocr_warnings)),
        document_warnings=_dedup(list(pkg.document_warnings)),
        step_transitions=steps_out,
        criterion_analyses=criteria_out,
        detected_mistakes=_dedup(detected_mistakes),
        uncertain_items=_dedup(uncertain_items),
        feedback_draft=PersonalizedFeedbackDraft(
            strengths=_dedup(strengths)[:6],
            misconceptions=_dedup(misconceptions)[:5],
            incorrect_steps=_dedup(incorrect_steps)[:5],
            suggested_corrections=_dedup(suggested_corrections)[:5],
            recommended_practice_topics=_dedup(practice_topics)[:5],
        ),
        classroom_intelligence=ci_report,
    )


def parse_analysis_evidence(raw_json: Any) -> SubmissionAnalysisEvidence | None:
    if not raw_json:
        return None
    try:
        if isinstance(raw_json, dict):
            return SubmissionAnalysisEvidence.model_validate(raw_json)
        return SubmissionAnalysisEvidence.model_validate_json(str(raw_json))
    except Exception:
        return None


def parse_structured_feedback(raw_json: Any) -> PersonalizedFeedbackDraft | None:
    if not raw_json:
        return None
    try:
        if isinstance(raw_json, dict):
            return PersonalizedFeedbackDraft.model_validate(raw_json)
        return PersonalizedFeedbackDraft.model_validate_json(str(raw_json))
    except Exception:
        return None
