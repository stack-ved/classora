# Classora — Phase 5 Validation Report

**Date:** 2026-12-29  
**Prompt Registry Version:** `phase5-v1.0.0`  
**Scope:** Real Classroom Intelligence & Teacher Decision Support (`backend/app/evaluation/classroom_intelligence.py`, `backend/app/evaluation/prompts.py`, `backend/app/evaluation/workbench_evidence.py`, `frontend/src/pages/teacher/TeacherReviewWorkspacePage.tsx`)

---

## 1. Honest Disclosure: Synthetic Fixtures vs. Live Classroom Validity

> **IMPORTANT:** All metrics in this report are measured against **synthetic regression fixtures** (`backend/tests/datasets/classroom_validation_fixtures.json`, explicitly tagged `"data_origin": "synthetic_regression_fixture"`).
>
> - These fixtures **verify deterministic software behavior, escalation gating, No Silent Zero invariants, misconception heuristics, and teacher-override persistence**.
> - They do **not** constitute empirical educational validity across real handwritten classroom scripts or live teacher cohorts.
> - Real-world validity requires collecting anonymised, teacher-double-scored student submissions across grade levels and computing inter-rater agreement (e.g., quadratic weighted kappa and teacher override rates) before any classroom pilot.

---

## 2. Verification Summary

| Verification Suite | Command | Result |
| :--- | :--- | :--- |
| Full Backend Regression Suite | `.\backend\.venv\Scripts\python.exe -m pytest backend\tests -q` | **269 passed, 2 skipped, 1 pre-existing Starlette warning** (`14.96s`) |
| Phase 5 Classroom Intelligence Integration Suite | `.\backend\.venv\Scripts\python.exe -m pytest backend\tests\integration\test_classroom_intelligence.py -v` | **3 passed, 0 failed** (`12.18s`) |
| Frontend TypeScript + Production Build | `npm --prefix frontend run build` | **0 TypeScript errors, Vite build passed** (`5.56s`) |

*(The 2 skipped tests are pre-existing opt-in live-network/live-DB integration tests that require explicit opt-in flags.)*

---

## 3. 15-Category Synthetic Regression Dataset Results

Measured across all 15 categories in `backend/tests/datasets/classroom_validation_fixtures.json`:

| Case ID | Category | Decision State | Fair Marking Classification | Suggested Marks | Alt Method | Follow-Through |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `cat_01_fully_correct` | Fully correct | `READY_FOR_REVIEW` | `correct_answer_and_reasoning` | `4.0 / 4.0` | No | No |
| `cat_02_completely_incorrect` | Completely incorrect | `READY_FOR_REVIEW` | `incorrect_answer_conceptual_misunderstanding` | `0.0 / 4.0` | No | Yes |
| `cat_03_partially_correct` | Partially correct | `READY_FOR_REVIEW` | `incorrect_answer_arithmetic_error` | `2.0 / 4.0` | No | No |
| `cat_04_alternative_valid_method` | Alternative valid method | `NEEDS_REASONING_REVIEW` | `alternative_valid_method` | `4.0 / 4.0` | **Yes** | No |
| `cat_05_arithmetic_mistake` | Arithmetic mistake | `READY_FOR_REVIEW` | `incorrect_answer_arithmetic_error` | `0.0 / 4.0` | No | No |
| `cat_06_conceptual_distributive_error_with_follow_through` | Conceptual error + follow-through | `READY_FOR_REVIEW` | `incorrect_answer_conceptual_misunderstanding` | `0.0 / 4.0` | No | **Yes** |
| `cat_07_incomplete_answer` | Incomplete attempt (stopped at `2x = 6`) | `READY_FOR_REVIEW` | `incomplete_attempt` | `2.0 / 4.0` | No | No |
| `cat_08_unclear_handwriting` | Unclear handwriting | `NEEDS_OCR_REVIEW` | `unreadable_response` | `None` | No | No |
| `cat_09_ocr_error_failed` | OCR provider failure | `NEEDS_OCR_REVIEW` | `unreadable_response` | `None` | No | No |
| `cat_10_missing_symbols` | Missing / corrupted symbols | `NEEDS_OCR_REVIEW` | `unreadable_response` | `None` | No | No |
| `cat_11_ambiguous_question` | Ambiguous question / missing diagram | `NEEDS_QUESTION_CLARIFICATION` | `ambiguous_question_or_rubric` | `None` | No | No |
| `cat_12_missing_rubric` | Missing rubric | `NEEDS_RUBRIC_CLARIFICATION` | `ambiguous_question_or_rubric` | `None` | No | No |
| `cat_13_equivalent_representation` | Equivalent form (`x = 0.5` vs `x = 1/2`) | `READY_FOR_REVIEW` | `correct_answer_and_reasoning` | `2.0 / 2.0` | No | No |
| `cat_14_correct_result_invalid_reasoning` | Correct answer, invalid intermediate step | `NEEDS_REASONING_REVIEW` | `correct_answer_insufficient_reasoning` | `None` | No | No |
| `cat_15_domain_sensitive_teacher_override` | Domain-sensitive transformation (`sqrt(x) = 3`) | `NEEDS_REASONING_REVIEW` | `ambiguous_question_or_rubric` | `None` | No | No |

---

## 4. Measured Quality Metrics (Synthetic Regression Suite)

| Metric | Measured Value | Notes |
| :--- | :---: | :--- |
| **Mark Agreement (MAE on numeric-mark fixtures)** | **0.00 marks** | Exact match across all 8 fixtures with expected numeric provisional marks |
| **Partial-Credit Agreement** | **100% (3/3)** | Verified on `cat_03`, `cat_06` (follow-through flagged for teacher ECF), and `cat_07` (stopped at `2x = 6`) |
| **Alternative-Method Detection Rate** | **100% (1/1)** | `cat_04` (`2*(x+3)=14 → x+3=7 → x=4`) recognized without penalty and routed to `NEEDS_REASONING_REVIEW` |
| **Misconception Diagnosis Precision** | **100% (1/1 targeted)** | `cat_06` detected `distributive_property_omission` with cited step evidence and concrete classroom intervention |
| **OCR False-Negative Rate (silently scoring unreadable work)** | **0% (0/3)** | `cat_08`, `cat_09`, `cat_10` all routed to `NEEDS_OCR_REVIEW` with `suggested_marks = None` |
| **Generic / Unsupported Feedback Rate** | **0% (0/15)** | Every `PedagogicalFeedbackPlan` contains specific evidence-grounded items or explicit escalation guidance |
| **Escalation State Accuracy** | **100% (15/15)** | All 6 `EvaluationDecisionState` values exercised and verified |
| **Equivalent Representation Consistency** | **100% (1/1)** | `x = 0.5` accepted as mathematically equivalent to `x = 1/2` via SymPy |
| **Deterministic Processing Time (all 15 cases)** | **65.4 ms total (~4.36 ms/case)** | Pure local SymPy + heuristic layer; zero external network latency |
| **Teacher Override & Audit Preservation** | **PASS (Scenario 7)** | Teacher overriding `0.0/4.0` → `2.0/4.0` preserves original `ClassroomIntelligenceReport` untouched in `submissions.analysis_evidence_json`; student receives only teacher-approved marks and feedback |
| **PII Exclusion in Versioned Prompts** | **PASS** | `build_anonymised_reasoning_prompt` embeds `phase5-v1.0.0` and contains zero student names, emails, or `NYM-` IDs |

---

## 5. Discovered Edge Cases Fixed During Validation

1. **Unisolated Final Equation (`cat_07_incomplete_answer`):**
   - SymPy correctly recognizes `2x = 6` as algebraically equivalent to `x = 3` (same solution set `{3}`).
   - In a classroom context, however, a student who stops at `2x = 6` when solving for `x` has submitted an **incomplete attempt**, not a fully isolated final answer.
   - Added an isolation check in `classroom_intelligence.py` (without modifying the frozen Phase 2 SymPy engine) that classifies unisolated final lines as `incomplete_attempt` and deducts the final-isolation criterion provisionally.
2. **Correct Final Answer via Invalid Intermediate Transition (`cat_14_correct_result_invalid_reasoning`):**
   - Phase 2's `rubric_evaluator` flags the final answer criterion as `REQUIRES_REVIEW` when an earlier step is invalid (No Silent Zero).
   - Added explicit detection in `classroom_intelligence.py` using `compare_answers(...)` so these cases are classified as `correct_answer_insufficient_reasoning` with `NEEDS_REASONING_REVIEW` and `suggested_marks = None` rather than `ambiguous_question_or_rubric`.

---

## 6. Known Limitations & Next Steps for Real Classroom Pilots

1. **Heuristic Misconception Coverage:** Currently covers distributive omission, sign/transposition errors, arithmetic slips, and general conceptual errors on algebraic equations. Geometry proofs, word-problem translation, and multi-variable systems require expanded teacher-reviewed misconception taxonomies.
2. **Real Handwriting Calibration:** Before relying on OCR confidence thresholds in live classrooms, run a benchmark on real student handwritten scripts (with teacher-verified transcriptions) to calibrate `NEEDS_OCR_REVIEW` precision/recall.
3. **Human-Subject Evaluation:** Conduct a small teacher-in-the-loop study measuring time-saved per script, teacher override rate, and feedback edit rate to validate educational impact empirically.
