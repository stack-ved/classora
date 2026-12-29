# Classora Phase 5 — Deterministic Decision & Escalation Rules

## 1. Explicit Evaluation Decision States (`EvaluationDecisionState`)

Mapped cleanly onto the existing submission lifecycle without creating duplicate database columns:

| Decision State | Trigger Condition | Marks Behavior |
| :--- | :--- | :--- |
| `NEEDS_OCR_REVIEW` | OCR status is `failed`/`empty`/`partial`, or OCR uncertainty warnings exist, or unreadable symbols (`?`, `[illegible]`) detected. | `suggested_marks = None` (OCR uncertainty is NEVER treated as a student math error). |
| `NEEDS_QUESTION_CLARIFICATION` | Question prompt is missing/ambiguous, or student response does not match the target question. | `suggested_marks = None`; teacher clarification required. |
| `NEEDS_RUBRIC_CLARIFICATION` | No marking rubric is attached or rubric is invalid/ambiguous. | `suggested_marks = None` (Classora NEVER invents a marking scheme). |
| `NEEDS_REASONING_REVIEW` | Domain-sensitive/inconclusive step transition, unverified alternative method, or conflict between final answer and reasoning. | Provisional partial credit shown only for verified criteria; teacher review mandatory. |
| `NEEDS_MANUAL_EVALUATION` | Essential diagram/non-algebraic notation unsupported by deterministic engine, or insufficient evidence. | `suggested_marks = None`; full manual teacher evaluation required. |
| `READY_FOR_REVIEW` | OCR clear, rubric present, deterministic verification completed without unresolved uncertainty. | Provisional suggested marks & evidence ready for teacher inspection & approval. |
| `TEACHER_APPROVED` | Teacher explicitly clicked **Approve Review** (`teacher_reviews.is_approved = true`). | Teacher-confirmed marks locked for publication. |
| `TEACHER_REJECTED` | Teacher reopened/rejected review (`reopen_review`), clearing prior approval for revision. | Returns to `review_in_progress`. |
| `PUBLISHED` | Teacher explicitly published & released result (`submissions.status = 'released'`). | Student-visible immutable snapshot in `released_results`. |

---

## 2. Nine-Category Fair Marking Classification (`FairMarkingClassification`)

1. `correct_answer_and_reasoning` — All steps valid AND final answer equivalent to expected answer.
2. `correct_answer_insufficient_reasoning` — Final answer matches expected answer, but intermediate reasoning is missing, skipped, or contains an invalid transition (Scenario 3: do NOT automatically award full reasoning marks).
3. `incorrect_answer_correct_intermediate_work` — Final answer is wrong, but student completed verified intermediate rubric steps or valid follow-through algebra.
4. `incorrect_answer_conceptual_misunderstanding` — Error matches a specific conceptual pattern (e.g., distributive property failure `2(x + 3) = 14 → 2x + 3 = 14`, sign/transposition rule error) with exact step evidence.
5. `incorrect_answer_arithmetic_error` — Method/structure is algebraically valid, but a numeric arithmetic slip occurred in the final calculation.
6. `alternative_valid_method` — All consecutive transitions are verified algebraically equivalent by SymPy and reach the correct final answer via a valid path differing from an intermediate textbook step (e.g., `2(x + 3) = 14 → x + 3 = 7 → x = 4` instead of expanding `2x + 6 = 14`). **Never penalized.**
7. `incomplete_attempt` — Valid initial/intermediate steps present, but student stopped before reaching the final answer (eligible for rubric-based partial credit only where rubric criteria are satisfied).
8. `unreadable_response` — OCR failed, empty, or contains unreadable markers → escalated to `NEEDS_OCR_REVIEW`.
9. `ambiguous_question_or_rubric` — Missing/ambiguous question or rubric → escalated to `NEEDS_QUESTION_CLARIFICATION` or `NEEDS_RUBRIC_CLARIFICATION`.

---

## 3. Follow-Through Consistency (Error Carried Forward)

When step $k$ is `invalid` (e.g., `2(x + 3) = 14 → 2x + 3 = 14`), Classora inspects subsequent transitions $(k+1, k+2, \dots)$ using SymPy:
- If `2x + 3 = 14 → 2x = 11` and `2x = 11 → x = 5.5` are **both deterministically valid**, Classora explicitly reports:
  - `follow_through_valid = True`
  - Credits the student's valid downstream equation-solving procedure in `correct_elements` and `pedagogical_feedback.what_understood_correctly`, while isolating the single upstream distributive-property error!

---

## 4. Misconception Evidence & Epistemic Humility Rules

- Every `SuspectedMisconception` MUST include: `misconception_code`, `label`, `evidence_status` (`"suspected"` or `"confirmed_step_error"` — never `"confirmed_persistent_misconception"` from a single submission), `cited_evidence` (exact student steps), `explanation`, `teaching_intervention`, and `follow_up_activity`.
- If OCR is uncertain or the response is ambiguous, **zero** misconceptions are asserted (escalate to `NEEDS_OCR_REVIEW` instead).
- Anti-generic feedback rule: Feedback must never consist of vague phrases (`"Good job"`, `"Try harder"`, `"Study more"`, `"Incorrect answer"`). Every feedback plan ties directly to the student's actual steps.
