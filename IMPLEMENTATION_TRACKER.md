# NyayaMath AI — Implementation Tracker

## Project Overview Status

* **Project Status:** IN PROGRESS
* **Current Milestone:** Milestone 0 / Milestone 1 (Foundation stage)
* **Last Verified Milestone:** None
* **Next Recommended Task:** Establish baseline Git commit and implement frontend routing / design system (Milestone 1).
* **Last Verification Date:** 2026-12-29
* **Known Blockers:** PyMuPDF AGPL-3.0 licensing review required before production; baseline Git commit pending authorization.

---

## Progress Control Rules

1. **Start of Work:** Mark a task `IN PROGRESS` only after work on it has officially started.
2. **Completion Criteria:** Mark a task `COMPLETE` only after implementation and all required empirical verification/tests succeed.
3. **Blockers:** Mark a task `BLOCKED` immediately if a dependency, credential, or error halts progress.
4. **Verifiable Proof:** Record relevant commands, checks, and test results for completed items. Never mark a task complete based solely on generated code or unverified builds.
5. **Sequential Execution:** Never skip prerequisite milestones or reorder foundational steps.
6. **Task Authorization:** Work on exactly one authorized task at a time; never automatically proceed to subsequent tasks without instruction.
7. **Milestone Completion:** A milestone is marked `COMPLETE` only when all of its constituent tasks are fully implemented and verified.
8. **Record of Reality:** The tracker reflects actual verified project reality, never speculative or assumed progress.

### Task Status Definitions
* `NOT STARTED`: Work has not commenced.
* `IN PROGRESS`: Currently being actively worked on in the active authorized session.
* `BLOCKED`: Work cannot proceed due to external dependencies, unmet prerequisites, or unresolved failures.
* `NEEDS REVIEW`: Implementation complete but pending validation, testing, or user confirmation.
* `COMPLETE`: Implemented, tested, and empirically verified.

---

## Development Milestones

### MILESTONE 0 — Project foundation
*Status:* IN PROGRESS
- [x] Inspect project environment — `COMPLETE` (Audited Node v24.19.0, npm 11.17.0, Git 2.56.0, VS Code 1.143.1; Python 3.12 verified)
- [x] Verify README and permanent rules — `COMPLETE` (Verified README.md, .agent/rules/nyayamath-core.md; locked decisions confirmed)
- [ ] Establish Git repository and baseline checkpoint — `IN PROGRESS` (Git initialized on `main`; root `.gitignore` verified; baseline commit pending authorization)
- [x] Confirm frontend and backend development environments — `COMPLETE` (Backend verified with Python 3.12, .venv, health tests; Frontend verified with Node v24.19.0, npm 11.17.0, React 18, Vite 6, TS 5.7, build and dev server probe passing)

#### Milestone 0 Foundation Notes:
* **Git Repository:** Initialized on default branch `main`. No commits created, no remotes configured.
* **Root `.gitignore`:** Created and verified with `git check-ignore`. Excludes `.venv/`, `__pycache__/`, `node_modules/`, `dist/`, `.vite/`, `.pytest_cache/`, and `.env*` (while explicitly allowing `.env.example` and `backend/requirements.txt`).
* **Directory Structure:** Approved empty directory `frontend/` and configured directory `backend/` created.
* **Backend Environment Audit (Step 8):**
  * Python interpreter: Verified Python 3.12.0 in `backend/.venv`.
  * Virtual environment: Created at `backend/.venv` and validated.
  * Core backend dependencies installed: `fastapi==0.162.0`, `uvicorn==0.54.0`, `pydantic==2.14.2`, `pydantic-settings==2.16.2`, `sympy==1.14.0`, `python-multipart==0.0.32`.
  * Image/PDF & testing dependencies installed: `pymupdf==2.0`, `pillow==13.0.0`, `pytest==9.2.0`, `httpx==0.28.1`.
  * Requirements manifest: `backend/requirements.txt` generated, version-pinned (43 dependencies), and verified matching `pip freeze`.
  * Licensing caveat: PyMuPDF is dual-licensed under AGPL-3.0 / Commercial. A licensing compliance review is required prior to production deployment.
* **Backend Application Foundation (Step 9):**
  * Architecture created: Clean modular structure inside `backend/app/` (`main.py`, `core/config.py`, `schemas/__init__.py`, `api/v1/router.py`) and `backend/tests/` (`test_health.py`).
  * FastAPI initialized: `app/main.py` configured with metadata (`NyayaMath AI`, v0.1.0).
  * Configuration: `app/core/config.py` implemented using Pydantic Settings with safe development defaults (no secrets, no database credentials, no `.env` files).
  * Health Endpoint: `app/api/v1/router.py` implemented returning `{"status": "healthy", "service": "NyayaMath AI", "version": "0.1.0"}` at `/api/v1/health` and root `/health`.
  * Automated Tests: `tests/test_health.py` executed via `python -m pytest` with 2/2 tests passed (HTTP 200, status, service, and version confirmed).
  * **Phase 1 Backend Foundation (Steps 1.1–1.7 Verified 2026-12-29):**
    * Step 1.1: Modular backend folder structure (`api/v1/endpoints`, `core`, `document_processing`, `math_engine`, `evaluation`, `integrations`, `schemas`, `utils`, `tests/unit`, `tests/integration`) and `backend/README.md`.
    * Step 1.2: FastAPI `create_app()` factory, metadata, docs config, and duplicate-free router registration.
    * Step 1.3: Centralized `Settings` (`development`, `testing`, `production`), URL/origin validation, `SecretStr` masking, and `backend/.env.example`.
    * Step 1.4: Health (`/health`, `/api/v1/health`) and system (`/api/v1/system/info`, `/api/v1/system/readiness`) endpoints.
    * Step 1.5: Core Pydantic data contracts (`common`, `submission`, `evidence`, `evaluation`) with structural No Silent Zero validation.
    * Step 1.6: Centralized exception handling (`app/core/exceptions.py`) for `HTTPException`, `RequestValidationError` (422, sanitized), and unhandled `Exception` (500, safe message + internal logging).
    * Step 1.7: Final Backend Quality Gate PASSED — structure review, 34/34 pytest passing, live Uvicorn endpoint verification (`/health`, `/api/v1/health`, `/api/v1/system/info`, `/api/v1/system/readiness`, `/openapi.json`, 404, 405), No Silent Zero audit, `.gitignore`/security audit, and exact `pip freeze` == `requirements.txt` verification.
  * **Phase 2 Mathematical Evaluation Engine (COMPLETE — Steps 2.1–2.7 Verified 2026-12-29):**
    * Step 2.1: Implemented deterministic mathematical expression normalization (`app/math_engine/normalizer.py`), safe AST-to-SymPy parser (`app/math_engine/parser.py`, zero `eval`/`exec`/`sympify`), and structured `ExpressionParseResult` / `ParsedExpression` contracts (`app/math_engine/models.py`).
    * Step 2.2: Implemented deterministic expression and polynomial equation equivalence checking (`app/math_engine/comparator.py`) with `ComparisonResult` / `ComparisonStatus` / `ComparisonType` contracts, domain-restriction preservation (`inconclusive` + human review), constant-scaling equation residual comparison, and zero `sympy.solve()` usage.
    * Step 2.3: Implemented step-by-step mathematical solution verification (`app/math_engine/step_verifier.py`) with `MathStep`, `MathSolution`, `StepTransitionResult`, and `SolutionVerificationResult` contracts, verifying consecutive transitions (addition, subtraction, multiplication, division, expansion, factorization, simplification), identifying `first_invalid_step_index`, and holding domain-sensitive/radical/unsupported transitions for human review without assigning marks.
    * Step 2.4: Implemented rubric-based partial-credit evaluation (`app/evaluation/models.py`, `app/evaluation/rubric_evaluator.py`) with `MarkingRubric`, `RubricCriterion`, `CriterionEvaluationResult`, and `RubricEvaluationResult` contracts, double-marking prevention, provisional scoring, and strict No Silent Zero enforcement.
    * Step 2.5: Implemented traceable criterion-level evidence (`CriterionEvidence`), aggregated evidence summaries (`EvaluationEvidenceSummary`), and deterministic heuristic confidence assessment (`app/evaluation/reporting.py`, reusing `ConfidenceInfo` from `app/schemas/evaluation.py`).
    * Step 2.6: Implemented unified mathematical evaluation pipeline (`app/evaluation/pipeline.py`, `evaluate_submission(...)`, `SubmissionEvaluationPipelineResult`) coordinating step verification once and reusing it in rubric evaluation without duplicate verification.
    * Step 2.7: Phase 2 Final Integration & Quality Gate PASSED — static security audit (zero `eval`/`exec`/`sympify`/`parse_expr`/`solve`), circular-import audit, 12-case integrated pipeline verification, defect fix for malformed prior steps preceding a matching final answer, 179/179 pytest passing, and exact `pip freeze` == `requirements.txt` verification.
  * **Phase 3 Document Ingestion Foundation (Steps 3.1–3.5 Verified 2026-12-29):**
    * Step 3.1: Implemented secure in-memory PDF, PNG, and JPEG upload validation (`app/document_processing/models.py`, `app/document_processing/validator.py`, `validate_document`) using existing PyMuPDF and Pillow with centralized limits in `Settings`, magic-byte signature verification, extension/MIME mismatch rejection, decompression-bomb protection, and zero disk writes.
    * Step 3.2: Implemented in-memory PDF page rendering (RGB PNG at configurable DPI, default 150, bounded 72–300) and PNG/JPEG single-page preparation (`app/document_processing/page_extractor.py`, `extract_document_pages`, `ExtractedPage`, `PageExtractionResult`) with sequential bounded rendering, pre-render pixel guards, all-or-nothing error semantics, reliable document closure, and zero disk writes.
    * Step 3.3: Implemented deterministic pure-Pillow in-memory image preprocessing (`app/document_processing/preprocessor.py`, `preprocess_document_pages`, `PreprocessedPage`, `PreprocessingResult`) with RGB normalization, grayscale, conservative contrast enhancement, optional light denoising, optional conservative thresholding, bit-for-bit original page preservation, all-or-nothing failure handling, and zero disk writes.
    * Step 3.4: Implemented deterministic pure-Pillow heuristic visual document-quality assessment (`app/document_processing/quality_assessor.py`, `assess_document_quality`, `DocumentQualityAssessmentResult`) detecting blank/nearly blank, low-contrast, too-dark, too-bright, and potentially blurry pages with actionable warnings and zero auto-rejection.
    * Step 3.5: Implemented unified OCR-ready document handoff orchestrator (`app/document_processing/document_preparer.py`, `prepare_document_for_ocr`, `OCRReadyPage`, `OCRReadyDocument`, `DocumentPreparationResult`) connecting `Validate → Extract → Preprocess → Assess Quality → Prepare OCR-Ready Document` with zero duplicate image byte buffers, `ocr_completed=False`, and all-or-nothing error semantics.
  * **Phase 4 OCR & Recognition Foundation (COMPLETE — Steps 4.1–4.5 Verified 2026-12-29):**
    * Step 4.1: Implemented OCR provider protocol (`OCRProvider`), safe response validator (`validate_provider_response`), test-only non-fabricating `MockOCRProvider`, and strict Pydantic recognition contracts (`OCRStatus`, `OCRProviderType`, `OCRBlockType`, `OCRTextBlock`, `OCRPageResult`, `OCRRecognitionRequest`, `OCRRecognitionResult`) in `app/integrations/ocr/`. Preserved frozen Phase 2 evaluation core and separated OCR confidence from mathematical verification confidence.
    * Step 4.2: Implemented real `GeminiVisionOCRProvider` (`app/integrations/ocr/gemini_provider.py`) using verified official Gemini REST `generateContent` endpoint via existing `httpx` (`x-goog-api-key` header auth, `inlineData` base64 PNG, `responseMimeType: application/json` + `responseSchema`, configurable `GEMINI_OCR_MODEL=gemini-2.5-flash-lite`), strict OCR-only prompt, safe error handling, API key redaction, and zero silent fallback to mock.
    * Step 4.3: Implemented conservative OCR-to-evaluation bridge (`app/evaluation/ocr_bridge.py`, `extract_solution_candidate_from_ocr`, `evaluate_ocr_recognition`, `OCREvaluationResult`) connecting `OCRRecognitionResult` to the frozen Phase 2 `evaluate_submission(...)` pipeline with full source traceability, mandatory teacher-review & provisional safeguards, and zero modification to Phase 2 scoring logic.
    * Step 4.4: Implemented unified assignment evaluation preparation workflow (`app/evaluation/assignment_workflow.py`, `prepare_assignment_for_teacher_review`, `TeacherReviewPackage`, `AssignmentWorkflowResult`) orchestrating document preparation, OCR provider invocation (real Gemini or mock), response validation, and OCR-to-evaluation bridging into a provisional, unapproved, unpublished teacher-review package.
    * Step 4.5: Phase 4 End-to-End Integration & Quality Gate PASSED — added offline E2E integration suite (`tests/integration/test_assignment_evaluation_e2e.py`) and opt-in live Gemini test (`tests/integration/test_gemini_live_ocr.py`, skipped by default). Verified 224 passed, 1 skipped (opt-in live Gemini), exact `pip freeze` == `requirements.txt`. Live Gemini verification remains pending a configured `GEMINI_API_KEY`.
  * **Phase 5 Assignment, Submission & Review Domain (IN PROGRESS — Steps 5.1–5.4 Verified 2026-12-29):**
    * Step 5.1: Implemented validated assignment, student submission, teacher review, and student result domain models (`app/domain/models.py`) and explicit submission lifecycle state machine (`app/domain/lifecycle.py`, `VALID_SUBMISSION_TRANSITIONS`). Enforces assignment availability/deadline checks, duplicate-submission prevention, strict separation of provisional AI marks vs. teacher-confirmed/approved/released marks, manual-review eligibility on failed/empty OCR, evidence preservation, and student access blocking until release. Verified with 7 focused unit tests in `tests/unit/test_assignment_domain.py` (231 passed, 1 skipped, exact `pip freeze` == `requirements.txt`).
    * Step 5.2: Implemented stdlib SQLite persistence and repository layer (`app/persistence/database.py`, `app/persistence/repositories.py`) with configurable `SQLITE_DB_PATH` (`backend/nyayamath.sqlite3` default, gitignored). Relational schema (`assignments`, `submissions`, `teacher_reviews`, `released_results`) enforces foreign keys (`PRAGMA foreign_keys = ON`), `UNIQUE (assignment_id, student_id)`, CHECK constraints, parameterized SQL, WAL mode, atomic `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` transactions, and strictly keeps raw document bytes out of SQLite. Repositories (`AssignmentRepository`, `SubmissionRepository`, `TeacherReviewRepository`, `StudentResultRepository`) reuse Step 5.1 lifecycle functions directly. Verified with 5 isolated temp-DB tests in `tests/unit/test_persistence_repositories.py` via `.\backend\.venv\Scripts\python.exe -m pytest backend\tests -v` (236 passed, 1 skipped, exact `pip freeze` == `requirements.txt`).
    * Step 5.3: Implemented FastAPI v1 endpoints for assignments (`assignments.py`), multipart student document uploads & submissions (`submissions.py`), teacher review queue/package/start/submit/approve/release (`reviews.py`), and student released results (`results.py`), backed by strict separate API schemas (`app/schemas/assignment_api.py`), fail-closed actor-identity dependency (`app/api/dependencies.py`, opt-in dev-only header adapter disabled by default and forbidden in production), and domain/persistence exception mapping (`app/core/exceptions.py`). Document upload validates via Phase 3 `validate_document`, persists submission metadata before OCR, runs `prepare_assignment_for_teacher_review` with the configured OCR provider (never silently mocking), and keeps OCR failures eligible for manual teacher review. Verified with 4 authorization & E2E API integration tests in `tests/integration/test_assignment_api.py` (240 passed, 1 skipped, 1 pre-existing warning, exact `pip freeze` == `requirements.txt`).
    * Step 5.4: Implemented local filesystem original-document storage adapter (`app/persistence/document_storage.py`, `LocalDocumentStorage`) configured via `DOCUMENT_STORAGE_PATH` (`backend/storage/documents` default, gitignored and outside public directories). Stores unmodified PDF/PNG/JPEG bytes under opaque server-controlled `<uuid4_hex>.<ext>` keys with strict regex + `relative_to` path-traversal rejection, stores only opaque `document_ref` keys in SQLite, cleans up orphan files on DB failure, preserves originals on OCR failure, and exposes authorized retrieval endpoints (`GET /api/v1/teacher/submissions/{submission_id}/document` and `GET /api/v1/submissions/{submission_id}/document`) with exact MIME type and safe `Content-Disposition`. Verified with 3 storage & restart-durability tests in `tests/integration/test_document_storage.py` (243 passed, 1 skipped, 1 pre-existing warning, exact `pip freeze` == `requirements.txt`).
  * Remaining backend work not yet implemented: evaluation/upload API endpoints, persistence/Supabase DB/auth integration, frontend teacher/student dashboards.
* **AI Provider Decision:** Google Gemini approved (free tier only; no paid APIs/subscriptions without authorization); integration pending backend scaffolding.

### MILESTONE 1 — Frontend foundation
*Status:* IN PROGRESS
- [x] React + Vite + TypeScript setup — `COMPLETE` (React 18.3.1, Vite 6.4.5, TypeScript 5.7.3 installed; production build and dev server probe passed)
- [x] Application structure — `COMPLETE` (Modular structure created: components, pages, hooks, services, types, assets, public, styles)
- [x] Routing — `COMPLETE` (react-router-dom@6.30.6 installed; centralized AppRoutes; RootLayout, TeacherLayout, StudentLayout; /, /teacher, /student, * routes verified)
- [x] Design system — `COMPLETE` (CSS token system with light/dark theme, Button/Badge/Card/Input, responsive tables, alerts, status badges, and 375px mobile support)
- [x] Responsive layout — `COMPLETE` (Verified responsive header, role-based sub-navigation, card grids, and scrollable tables for desktop and 375px mobile widths)
- [ ] Authentication screens — `NOT STARTED` (Development demo identity selector implemented in Step 6.1; real Supabase Auth pending)
- [x] Teacher dashboard shell — `COMPLETE` (Step 6.1: Connected Dashboard, Assignments, Create Assignment, Review Queue, Review Workspace with original document preview, and Released Results)
- [x] Student dashboard shell — `COMPLETE` (Step 6.1: Connected Dashboard, Available Assignments, Multipart Document Upload, My Submissions, and Released Results)

#### Phase 6 Frontend Integration Notes (Steps 6.1–6.2 Verified 2026-12-29):
* **API Client & Auth Boundary (Step 6.1):** Centralized typed client (`frontend/src/services/apiClient.ts`) with configurable `VITE_API_BASE_URL` (documented in `frontend/.env.example`), multipart upload support, authenticated binary document fetch, and structured `ApiError` handling. `DemoAuthContext` probes `/api/v1/system/info` and backend dev-identity support, strictly hiding development demo identity controls whenever the backend disables `ENABLE_DEV_IDENTITY_HEADERS`.
* **Backend CORS:** Added `CORSMiddleware` to `backend/app/main.py` using existing `Settings.ALLOWED_ORIGINS`.
* **Live Browser E2E Verification (Step 6.2):** Executed complete live browser journey against Uvicorn (`http://127.0.0.1:8000`) and Vite (`http://localhost:5173`): Teacher (`teacher_1`) created draft assignment → opened assignment → Student (`student_1`) verified teacher-route block, invalid `.txt` upload rejection (HTTP 422), valid PNG upload (no provisional marks shown), and unreleased-result gate → Teacher opened Review Queue, inspected original uploaded PNG preview (`200` Blob), started review, entered OCR correction + confirmed marks (`3.5/4`) + feedback, saved, approved, and released → Student verified released score (`3.5/4`) and feedback. Verified 0 console errors and 0 page-level horizontal overflow at `375x812` mobile viewport. Fixed active-link highlighting on `/teacher/assignments/new` by adding `end` prop to the `Assignments` `NavLink` in `TeacherLayout.tsx`.
* **PDF-Based Teacher Assignment Creation (Verified 2026-12-29):** Implemented `extract_questions_from_pdf(...)` (`backend/app/document_processing/question_extractor.py`), `POST /api/v1/assignments/extract-from-pdf`, `GET /api/v1/assignments/{assignment_id}/source-document`, SQLite `source_document_ref` preservation on `assignments`, mandatory `teacher_confirmed_extraction` gate before saving PDF-derived assignments, and the upgraded `CreateAssignmentPage.tsx` (PDF upload + manual entry toggle, per-question editing/reordering/add/remove, page & uncertainty badges, dynamic total marks, explicit confirmation checkbox). Verified with `tests/integration/test_pdf_assignment_creation.py`.
* **Classroom Management & Permanent Student Identity (Verified 2026-12-29):** Implemented permanent backend-generated student IDs (`NYM-YYYY-NNNNNN` via `student_profiles` SQLite sequence + `UNIQUE` constraints), teacher classroom management (`classrooms`, `classroom_memberships`, unpredictable `secrets`-generated invitation codes, activate/deactivate, code regeneration, searchable roster by name or `NYM` ID), student enrollment workflow (`/join-class/{invitationCode}` with safe PII-free preview), and updated teacher/student frontend screens (`TeacherClassroomsPage`, `TeacherClassroomDetailPage`, `JoinClassroomPage`, `StudentDashboardPage`). Verified with `tests/integration/test_classrooms_and_identity.py`.
* **Classroom Assignments, Deadlines & In-App Notifications (Step 6.3 Verified 2026-12-29):** Extended `Assignment` (`classroom_id`, `published_at`, `due_timezone=Asia/Kathmandu`, `allow_late_submissions`) and `StudentSubmission` (`is_late`), added SQLite `student_notifications` table (`UNIQUE(student_actor_id, assignment_id)`), wired transactional publish-time notifications (`INSERT OR IGNORE`) for enrolled classroom students only, enforced server-side UTC deadline & late-submission rules, scoped student assignment/PDF visibility strictly to enrolled classrooms (excluding late joiners from past assignments automatically), and updated teacher/student UI (`CreateAssignmentPage`, `TeacherClassroomDetailPage`, `StudentDashboardPage`, `StudentSubmitPage`). Verified with `tests/integration/test_classroom_assignments_and_notifications.py`.
* **Teacher Submission Tracking & Student Progress Dashboard (Step 6.4 Verified 2026-12-29):** Implemented `TrackingRepository` (`backend/app/persistence/tracking_repository.py`), tracking schemas (`app/schemas/tracking_api.py`), and endpoints (`GET /api/v1/teacher/classrooms/{id}/overview`, `GET /api/v1/teacher/assignments/{id}/tracking`, `GET /api/v1/teacher/students/{profile_id}/progress`, `GET /api/v1/students/me/progress`), enriched `TeacherReviewPackageResponse` with permanent `NYM` student ID & classroom name, and added `TeacherAssignmentTrackingPage`, `TeacherStudentProgressPage`, Classroom Overview cards, and live Student Dashboard progress cards. Verified with `tests/integration/test_tracking_and_progress.py` and live local browser verification.
* **Final Demo Readiness & Acceptance Testing (Step 6.5 Verified 2026-12-29):** Executed full 19-step live browser acceptance workflow (`Hackathon Demo 9B` -> 2 students enrolled with permanent `NYM-2026-000001` & `NYM-2026-000002` -> 2-page 3-question PDF upload & extraction -> teacher edit & mandatory confirmation gate -> `Asia/Kathmandu` deadline & publish -> student notification read -> corrupt PDF rejection -> valid PNG & PDF uploads -> teacher tracking -> original PNG preview -> OCR correction, confirmed marks `8.5/10`, feedback, explicit approve & release -> student released result verified + browser reload -> unreleased isolation for student 2) with **0 console errors**. Restarted FastAPI backend and verified 100% persistence of all records & uploaded files (`RESTART_PERSISTENCE_VERIFIED_OK`). Classification: **READY WITH DOCUMENTED LIMITATIONS** (dev demo identity headers, in-app notifications only, live Gemini OCR pending `GEMINI_API_KEY`).
* **Final Regression & Build Checks:** `npm --prefix frontend run typecheck` (0 errors), `npm --prefix frontend run build` (`vite build` passed in 1.03s), and full backend suite (`253 passed, 1 skipped, 1 warning`, exact `pip freeze` == `requirements.txt`).
* **Phase B: Intelligent Teacher Workbench (Verified 2026-12-29):**
  * **Live Gemini Vision OCR Fix:** Fixed `get_ocr_provider()` initialization in `backend/app/api/dependencies.py` and updated default `GEMINI_OCR_MODEL` to `gemini-3.1-flash-lite`; verified live Gemini Vision OCR integration (`test_gemini_live_ocr.py`: `1 passed in 4.96s`).
  * **Byte-Free Mathematical Analysis Evidence & Personalized Feedback (`backend/app/evaluation/workbench_evidence.py`):** Extracts structured OCR blocks, SymPy step-by-step transition reasoning, detected mistakes, rubric criterion breakdown, uncertain items, and a teacher-editable `PersonalizedFeedbackDraft` (`strengths`, `misconceptions`, `incorrect_steps`, `suggested_corrections`, `recommended_practice_topics`) strictly from Phase 2–4 outputs without storing raw image bytes or inventing a separate AI evaluator.
  * **Additive SQLite Persistence (`backend/app/persistence/database.py`, `repositories.py`, `tracking_repository.py`):** Added idempotent nullable columns `submissions.analysis_evidence_json` and `teacher_reviews.structured_feedback_json`, added `TeacherReviewRepository.reopen_review(...)` (clears approval and reverts `REVIEWED -> REVIEW_IN_PROGRESS` before release), and added `TrackingRepository.get_teacher_workbench(...)` for live KPIs, upcoming deadlines, and filterable/sortable submission inbox.
  * **API & Frontend Upgrades:** Added `GET /api/v1/teacher/workbench` and `POST /api/v1/teacher/submissions/{submission_id}/review/reopen`, enriched `TeacherReviewPackageResponse` / `TeacherReviewSubmitRequest`, upgraded `TeacherDashboardPage.tsx` into the unified Teacher Workbench (6 live KPI cards, Upcoming Deadlines, filterable/sortable Submission Inbox), and upgraded `TeacherReviewWorkspacePage.tsx` into a 4-layer Mathematics Evaluation Workspace (`1. Original Student Work`, `2. Extracted Mathematical Content (OCR)`, `3. AI Mathematical Analysis (Provisional Only)`, `4. Teacher Review, Personalized Feedback & Approval`).
  * **Verification:** `tests/integration/test_teacher_workbench.py` + full backend suite (`255 passed, 1 skipped, 1 warning`), exact `pip freeze` == `requirements.txt`, `npm --prefix frontend run build` (`tsc -b && vite build` passed, 0 errors), and live browser verification of KPIs, inbox filters, `Open Workspace` navigation, 4-layer workspace, and full teacher control cycle (`Start` → `Save` → `Approve` → `Reopen / Revise` → `Re-approve` → `Publish`) with 0 console errors and 0 HTTP 4xx/5xx failures.

#### Milestone 1 Frontend Notes (Step 10 & Step 11):
* **React + Vite + TypeScript Setup (Step 10):**
  * Packages installed: `react@18.3.1`, `react-dom@18.3.1`, `@types/react@18.3.31`, `@types/react-dom@18.3.7`, `@vitejs/plugin-react@4.7.0`, `typescript@5.7.3`, `vite@6.4.5`.
  * Structure created: `index.html`, `vite.config.ts`, `tsconfig.json`, `tsconfig.app.json`, `tsconfig.node.json`, `src/main.tsx`, `src/App.tsx`, `src/vite-env.d.ts`, `src/styles/global.css`.
  * TypeScript verification: `npm run typecheck` (`tsc -b`) passed with 0 errors.
  * Production build: `npm run build` executed successfully.
* **Frontend Routing Foundation (Step 11):**
  * Routing package: `react-router-dom@6.30.6` (React 18 compatible). Zero additional packages or frameworks installed.
  * Architecture: Centralized route table in `src/routes/AppRoutes.tsx`, mounted inside `BrowserRouter` in `src/App.tsx`.
  * Layouts: `src/layouts/RootLayout.tsx` (header, navigation bar, outlet, footer), `src/layouts/TeacherLayout.tsx` (teacher workspace banner, outlet), `src/layouts/StudentLayout.tsx` (student workspace banner, outlet).
  * Pages: `src/pages/HomePage.tsx` (identity and portal links), `src/pages/teacher/TeacherPlaceholderPage.tsx` (planned teacher workspace), `src/pages/student/StudentPlaceholderPage.tsx` (planned student workspace), `src/pages/NotFoundPage.tsx` (semantic 404 with home return link).
  * Route mappings:
    * `/` -> `HomePage`
    * `/teacher` -> `TeacherPlaceholderPage`
    * `/student` -> `StudentPlaceholderPage`
    * `*` -> `NotFoundPage`
  * TypeScript check: `npm run typecheck` (`tsc -b`) passed with 0 errors.
  * Production build: `npm run build` passed in 760ms (`dist/assets/index-CTPQDUxB.js` 174.52kB).
  * Navigation verification: Vite dev server probed on `/`, `/teacher`, `/student`, and `/random-unknown-page`; all routes returned HTTP 200 via SPA fallback.
  * Remaining frontend tasks: Design system & styling, responsive layout, authentication screens, teacher dashboard shell, student dashboard shell.

### MILESTONE 2 — Supabase foundation
*Status:* NOT STARTED
- [ ] Supabase project configuration — `NOT STARTED`
- [ ] Environment variable setup — `NOT STARTED`
- [ ] Authentication — `NOT STARTED`
- [ ] Profiles and user roles — `NOT STARTED`
- [ ] Database schema — `NOT STARTED`
- [ ] Row Level Security — `NOT STARTED`
- [ ] Private document storage — `NOT STARTED`
- [ ] Database migration verification — `NOT STARTED`

### MILESTONE 3 — Exam management
*Status:* NOT STARTED
- [ ] Teacher creates an exam — `NOT STARTED`
- [ ] Upload question paper — `NOT STARTED`
- [ ] Upload model answer — `NOT STARTED`
- [ ] Document storage and validation — `NOT STARTED`
- [ ] Exam question extraction — `NOT STARTED`

### MILESTONE 4 — AI solution and rubric generation
*Status:* NOT STARTED
- [ ] Document analysis — `NOT STARTED`
- [ ] Mathematical question recognition — `NOT STARTED`
- [ ] Draft model solution generation — `NOT STARTED`
- [ ] Draft rubric generation — `NOT STARTED`
- [ ] Mark allocation validation — `NOT STARTED`
- [ ] Teacher rubric editor — `NOT STARTED`

### MILESTONE 5 — Rubric approval and versioning
*Status:* NOT STARTED
- [ ] Rubric validation — `NOT STARTED`
- [ ] Sample answer testing — `NOT STARTED`
- [ ] Explicit teacher approval — `NOT STARTED`
- [ ] Immutable approved versions — `NOT STARTED`
- [ ] Version history — `NOT STARTED`
- [ ] Grading authorization enforcement — `NOT STARTED`

### MILESTONE 6 — Student submissions
*Status:* NOT STARTED
- [ ] Student submission interface — `NOT STARTED`
- [ ] Image and PDF upload — `NOT STARTED`
- [ ] Page and question identification — `NOT STARTED`
- [ ] Handwriting and mathematical notation recognition — `NOT STARTED`
- [ ] Recognition uncertainty detection — `NOT STARTED`

### MILESTONE 7 — Grading engine
*Status:* NOT STARTED
- [ ] FastAPI grading endpoints — `NOT STARTED`
- [ ] Pydantic request and response schemas — `NOT STARTED`
- [ ] Trusted rubric retrieval — `NOT STARTED`
- [ ] Rubric-based evaluation — `NOT STARTED`
- [ ] SymPy mathematical verification — `NOT STARTED`
- [ ] Partial-credit calculation — `NOT STARTED`
- [ ] Alternative-method review flags — `NOT STARTED`
- [ ] Evidence-linked marks — `NOT STARTED`
- [ ] Confidence and uncertainty handling — `NOT STARTED`

### MILESTONE 8 — Teacher review
*Status:* NOT STARTED
- [ ] Question-level grading review — `NOT STARTED`
- [ ] Evidence display — `NOT STARTED`
- [ ] AI score and final score separation — `NOT STARTED`
- [ ] Teacher score overrides — `NOT STARTED`
- [ ] Override reasons — `NOT STARTED`
- [ ] Grading audit history — `NOT STARTED`
- [ ] Final result approval — `NOT STARTED`

### MILESTONE 9 — Reports and results
*Status:* NOT STARTED
- [ ] Student results — `NOT STARTED`
- [ ] Teacher exam report — `NOT STARTED`
- [ ] Score summaries — `NOT STARTED`
- [ ] Export functionality — `NOT STARTED`
- [ ] Annotated answer-copy support — `NOT STARTED`

### MILESTONE 10 — Quality and release
*Status:* NOT STARTED
- [ ] Unit testing — `NOT STARTED`
- [ ] Integration testing — `NOT STARTED`
- [ ] Security testing — `NOT STARTED`
- [ ] Mathematical accuracy testing — `NOT STARTED`
- [ ] End-to-end workflow testing — `NOT STARTED`
- [ ] Responsive device testing — `NOT STARTED`
- [ ] Deployment preparation — `NOT STARTED`
- [ ] Final release verification — `NOT STARTED`

