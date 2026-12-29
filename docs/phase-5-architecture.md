# Classora Phase 5 — Classroom Intelligence Architecture

## 1. End-to-End Teacher Decision-Support Pipeline

```text
STUDENT SUBMISSION (PDF / PNG / JPEG — unmodified bytes in LocalDocumentStorage)
  │
  ▼
1. DOCUMENT & OCR VALIDATION (Phase 3 + Phase 4 Gemini Vision OCR)
   - Validates file signature, size, page bounds, visual quality.
   - Separates OCR confidence & uncertainty warnings from mathematical errors.
  │
  ▼
2. QUESTION & ANSWER MATCHING (Phase 4 OCR Bridge + Assignment Questions)
   - Matches recognized steps to the target question; flags missing/mismatched content.
  │
  ▼
3. DETERMINISTIC SUBJECT REASONING (Frozen Phase 2 SymPy Math Engine)
   - Safe AST-to-SymPy parsing, expression/equation equivalence, consecutive step verification.
   - Recognizes equivalent non-textbook solution paths without penalizing valid alternative methods.
  │
  ▼
4. RUBRIC-BASED PARTIAL-CREDIT EVALUATION (Frozen Phase 2 Rubric Evaluator)
   - Evaluates against teacher's explicit rubric only (never invents marking schemes).
   - Enforces No Silent Zero (`awarded_marks = None` on unresolved/uncertain items).
  │
  ▼
5. CLASSROOM INTELLIGENCE LAYER (Phase 5 — `app/evaluation/classroom_intelligence.py`)
   - Fair 9-category marking classification (`FairMarkingClassification`).
   - Follow-through consistency analysis (error carried forward).
   - Evidence-cited misconception diagnosis (`SuspectedMisconception`).
   - Structured pedagogical feedback (`PedagogicalFeedbackPlan`).
   - Explicit decision/escalation state (`EvaluationDecisionState`).
  │
  ▼
6. IMMUTABLE STORAGE SEPARATION
   - Original AI assessment persisted in `submissions.analysis_evidence_json` (NEVER overwritten).
   - Teacher edits, overrides, approval, and publication persisted separately in `teacher_reviews`
     and `released_results` (protected by DB `CHECK` constraints).
  │
  ▼
7. TEACHER REVIEW → EXPLICIT TEACHER APPROVAL → STUDENT PUBLICATION
```

---

## 2. Module Map & Boundaries

| Module | Responsibility | Preserved / New |
| :--- | :--- | :--- |
| `backend/app/math_engine/*` | Safe AST-to-SymPy parsing, equivalence, step verification | **Frozen (Preserved)** |
| `backend/app/evaluation/rubric_evaluator.py`, `pipeline.py`, `reporting.py` | Deterministic rubric evaluation & evidence summary | **Frozen (Preserved)** |
| `backend/app/evaluation/prompts.py` | Versioned, testable prompt templates (`PROMPT_VERSION`) | **New (Phase 5)** |
| `backend/app/evaluation/classroom_intelligence.py` | Fair marking classification, follow-through check, misconception diagnosis, pedagogical feedback, escalation state machine | **New (Phase 5)** |
| `backend/app/evaluation/workbench_evidence.py` | Builds byte-free `SubmissionAnalysisEvidence` embedding `classroom_intelligence` | **Enhanced (Backwards-Compatible)** |
| `backend/app/persistence/repositories.py` | Preserves original `analysis_evidence_json` untouched when teacher saves/overrides `teacher_reviews` | **Preserved** |
| `frontend/src/pages/teacher/TeacherReviewWorkspacePage.tsx` | Inspectable Layer 3 Classroom Intelligence panel + Layer 4 Teacher Override / Approval / Publish | **Enhanced** |

---

## 3. Data Integrity & Security Invariants

1. **Original AI Assessment Immutability:** `TeacherReviewRepository.save_review(...)` writes exclusively to `teacher_reviews` (never modifying `submissions.analysis_evidence_json` or `submissions.provisional_evaluation_json`), guaranteeing complete auditability of AI suggestions vs. teacher overrides.
2. **Database-Enforced Teacher Authority:** Both SQLite and PostgreSQL 17 enforce `CHECK ((is_released = FALSE AND released_at IS NULL) OR (is_released = TRUE AND is_approved = TRUE AND released_at IS NOT NULL))`.
3. **Role & Ownership Isolation:** Existing Supabase ES256 JWKS verification + server-controlled `user_roles` + teacher ownership checks ensure students never access provisional analysis or other students' submissions.
