# Classora Phase 5 — Classroom Intelligence & Teacher Decision-Support Research

> **Honest Scope Statement:** Consulting authoritative educational research informs Classora's design, decision rules, and teacher-review workflows. It does **not** constitute empirical scientific validation of Classora in real classrooms. Real-world classroom validity requires longitudinal teacher-labeled evaluation studies outside the scope of this prototype.

---

## 1. Authoritative Sources Consulted

| # | Source | Original URL | Core Pedagogical Focus |
| :--- | :--- | :--- | :--- |
| 1 | **OECD — *Unlocking High-Quality Teaching* (2025)** | https://www.oecd.org/en/publications/unlocking-high-quality-teaching_f5b82176-en.html | Five pedagogical goals & 20 observable practices, notably *Formative Assessment and Feedback* (diagnosing understanding, actionable feedback, real-time instructional adaptation). |
| 2 | **Education Endowment Foundation (EEF) — *Teacher Feedback to Improve Pupil Learning* (2021)** | https://educationendowmentfoundation.org.uk/education-evidence/guidance-reports/feedback | Six evidence-based recommendations: lay strong foundations, deliver feedback that moves learning forward (task/process/self-regulation), plan pupil response, keep written feedback purposeful and low-burden. |
| 3 | **Australian Education Research Organisation (AERO) — *Formative Assessment Practice Guide*** | https://www.edresearch.edu.au/guides-resources/practice-guides/formative-assessment | Understanding learning progressions, anticipating common misconceptions, checking understanding across all learners, closing the gap between current understanding and learning goals. |
| 4 | **UNESCO — *Guidance for Generative AI in Education and Research* (2023)** | https://www.unesco.org/en/articles/guidance-generative-ai-education-and-research | Human-centered "human-in-command" oversight, preserving teacher agency & accountability, mitigating AI hallucinations/bias, and refusing autonomous high-stakes grading. |
| 5 | **OECD — *Digital Education Outlook 2026: Exploring Effective Uses of Generative AI in Education*** | https://www.oecd.org/en/publications/oecd-digital-education-outlook-2026_062a7394-en.html | Distinguishing short-term task performance from actual cognitive learning; requiring deliberate pedagogical design and teacher autonomy when using AI in classrooms. |
| 6 | **National Academies — *How People Learn II: Learners, Contexts, and Cultures* (2018)** | https://nap.nationalacademies.org/catalog/24783/how-people-learn-ii-learners-contexts-and-cultures | Cognitive science of active mental effort, prior knowledge, misconception persistence, transfer of conceptual understanding, and the role of context/culture in learning. |

---

## 2. Translation of Research Principles into Classora Engineering

| Educational Principle | Research Grounding | Concrete Translation in Classora Phase 5 |
| :--- | :--- | :--- |
| **Formative & Diagnostic Assessment** | OECD (2025), AERO | Evaluation produces a structured `ClassroomIntelligenceReport` diagnosing *where* reasoning succeeded, *where* it broke down, and *whether subsequent steps followed validly* (error carried forward) rather than outputting only a binary score. |
| **Feedback That Moves Learning Forward** | EEF (2021), OECD (2025), AERO | `PedagogicalFeedbackPlan` structurally requires: (1) what the student understood correctly, (2) exact error location & evidence, (3) why the error likely occurred, (4) how to correct the approach, and (5) a concrete next learning activity. Generic platitudes ("Good job", "Try harder", "Incorrect answer") are explicitly disallowed by validation tests. |
| **Misconception Diagnosis with Epistemic Humility** | AERO, *How People Learn II* | `SuspectedMisconception` records distinguish `suspected` vs. `confirmed_step_error`, cite exact verbatim student steps, attach a recommended teaching intervention + follow-up practice problem, and **never claim a confirmed deep misconception from a single ambiguous or OCR-uncertain response**. |
| **Evidence-Based & Partial-Credit Marking** | AERO, EEF (2021) | Explicit 9-category `FairMarkingClassification` distinguishes valid alternative methods, arithmetic slips, conceptual misunderstandings, correct answers with invalid reasoning, incomplete attempts, unreadable OCR, and missing/ambiguous rubrics. **Marks are never invented** when no rubric exists. |
| **Human-in-Command Oversight** | UNESCO (2023), OECD Outlook (2026) | Explicit `EvaluationDecisionState` escalation rules route OCR uncertainty, missing rubrics, unverified alternative methods, and reasoning conflicts directly to the teacher. Original AI suggestions (`submissions.analysis_evidence_json`) are **immutable** and stored strictly separately from teacher overrides (`teacher_reviews`). |
| **Fairness & Consistency** | OECD (2025), UNESCO (2023) | Deterministic SymPy algebraic/step equivalence (`app/math_engine/`) serves as the source of mathematical truth so equivalent student answers (`1/2` vs `0.5`, `x + 3 = 7 → x = 4` vs `2x + 6 = 14 → x = 4`) are evaluated consistently without penalizing valid alternative methods. |

---

## 3. Implementation Decisions & Scope Boundaries

1. **Deterministic SymPy First, LLM Second:** SymPy verifies algebraic equivalence and step-to-step transitions deterministically. Gemini assists with OCR transcription and document understanding; it never overrides deterministic mathematical verification and its self-reported confidence is never used as proof of correctness.
2. **Zero Silent Zeros & No Invented Rubrics:** When a rubric is absent or ambiguous, the system escalates to `NEEDS_RUBRIC_CLARIFICATION` with `suggested_marks = None` rather than inventing a marking scheme.
3. **Privacy-Safe Prompts & Logs:** Student personal identifiers (names, emails, student codes) are never sent in OCR or reasoning prompts.
4. **Zero Destructive DB Migrations:** `ClassroomIntelligenceReport` nests cleanly inside the existing `submissions.analysis_evidence_json` JSON/JSONB column, keeping original AI analysis strictly separated from `teacher_reviews`.

---

## 4. Limitations & Unresolved Research Questions

- **Synthetic vs. Real Classroom Validation:** Automated fixtures in Phase 5 verify engineering correctness, escalation logic, and consistency, **not** empirical inter-rater reliability with human teachers across diverse schools.
- **Multi-Step Pedagogical Transfer:** Detecting whether a student truly holds a persistent conceptual misconception vs. a one-off careless slip requires multi-assignment longitudinal evidence across a semester.
- **Subject Expansion:** Current deterministic reasoning covers grades 8–10 algebra; geometry proofs, diagrams, calculus, and future Science/English subjects require dedicated domain verifiers and teacher calibration studies.
