# NyayaMath AI — Backend

FastAPI backend for **NyayaMath AI**, an AI-assisted handwritten mathematics examination grading platform (Grades 8–10 algebra and equations) built around deterministic SymPy verification, evidence-linked marking, and teacher-approved rubrics.

> **Current Implementation Status (Phase 5 In Progress — Steps 5.1–5.4 Verified):**
> Phase 1 (Steps 1.1–1.7) backend foundation, Phase 2 (Steps 2.1–2.7) frozen mathematical evaluation core, Phase 3 (Steps 3.1–3.5) in-memory document ingestion pipeline, Phase 4 (Steps 4.1–4.5) OCR architecture & workflow, and Phase 5 Steps 5.1–5.4 (`app/domain/`, `app/persistence/` SQLite repositories + local original-document storage, and FastAPI v1 assignment/submission/review/result/document endpoints with fail-closed actor boundary) are complete and verified. Real authentication (Supabase Auth) and teacher/student frontend UI are **not yet implemented**.

---

## Directory Structure

```text
backend/
├── README.md                      # Backend architecture and usage guide
├── .env.example                   # Documented environment variable template (no real secrets)
├── requirements.txt               # Pinned Python dependencies (do not modify without approval)
├── .venv/                         # Local Python 3.12 virtual environment
├── app/
│   ├── __init__.py
│   ├── main.py                    # FastAPI app initialization and router mounting
│   ├── api/                       # HTTP transport layer (routes & request/response wiring)
│   │   ├── __init__.py
│   │   ├── dependencies.py        # Fail-closed actor identity boundary, DB & OCR dependencies
│   │   └── v1/
│   │       ├── __init__.py
│   │       ├── router.py          # Aggregates all v1 endpoint routers
│   │       └── endpoints/         # Domain-specific route modules
│   │           ├── __init__.py
│   │           ├── assignments.py # Assignment CRUD & availability status endpoints
│   │           ├── health.py      # Operational health check endpoint
│   │           ├── results.py     # Student released result endpoints
│   │           ├── reviews.py     # Teacher review queue, approval & release endpoints
│   │           ├── submissions.py # Multipart student upload & submission endpoints
│   │           └── system.py      # System info and readiness endpoints
│   ├── core/                      # Application configuration & cross-cutting settings
│   │   ├── __init__.py
│   │   ├── config.py              # Pydantic Settings configuration
│   │   └── exceptions.py          # Centralized HTTP, validation, and 500 exception handlers
│   ├── domain/                    # Assignment, submission, teacher review & lifecycle contracts (Step 5.1)
│   │   ├── __init__.py            # Public domain models, lifecycle transitions & guards
│   │   ├── models.py              # Assignment, StudentSubmission, TeacherReviewDecision, StudentReleasedResult
│   │   └── lifecycle.py           # Explicit submission state machine & teacher-authority transitions
│   ├── persistence/               # Local SQLite & document storage (Steps 5.2 & 5.4)
│   │   ├── __init__.py            # Public exports for DatabaseManager, LocalDocumentStorage & repositories
│   │   ├── database.py            # Connection/transaction manager, schema DDL & safe persistence errors
│   │   ├── document_storage.py    # Path-traversal-safe local filesystem storage for original PDFs/images
│   │   └── repositories.py        # Assignment, Submission, TeacherReview & StudentResult repositories
│   ├── document_processing/       # Complete in-memory document ingestion pipeline (PyMuPDF & Pillow)
│   │   ├── __init__.py            # Public exports for full ingestion & OCR-ready handoff
│   │   ├── document_preparer.py   # Unified orchestrator (`prepare_document_for_ocr`)
│   │   ├── models.py              # Validation, extraction, preprocessing, quality & OCR-ready contracts
│   │   ├── page_extractor.py      # In-memory PDF page rendering (RGB PNG) & image preparation
│   │   ├── preprocessor.py        # Deterministic Pillow preprocessing preserving original pages
│   │   ├── quality_assessor.py    # Heuristic Pillow-only visual document-quality assessment
│   │   └── validator.py           # In-memory magic-byte, structural, and resource-limit validation
│   ├── math_engine/               # Deterministic symbolic math engine via SymPy
│   │   ├── __init__.py            # Public exports for parsing, normalization, and comparison
│   │   ├── models.py              # ParseStatus, ExpressionParseResult, ComparisonResult
│   │   ├── normalizer.py          # Deterministic expression string normalization
│   │   ├── parser.py              # Safe AST-to-SymPy expression parser (no eval/sympify)
│   │   ├── comparator.py          # Expression & polynomial equation equivalence checking
│   │   └── step_verifier.py       # Step-by-step mathematical transition verification
│   ├── evaluation/                # Rubric-governed grading, reporting, pipeline, OCR bridge & workflow
│   │   ├── __init__.py            # Public exports for evaluation, OCR bridge, and assignment workflow
│   │   ├── assignment_workflow.py # Unified teacher-review preparation (`prepare_assignment_for_teacher_review`)
│   │   ├── models.py              # MarkingRubric, CriterionEvidence, RubricEvaluationResult, PipelineResult
│   │   ├── ocr_bridge.py          # Conservative OCR-to-evaluation bridge (`evaluate_ocr_recognition`)
│   │   ├── pipeline.py            # Unified evaluation entry point (`evaluate_submission`)
│   │   ├── reporting.py           # Heuristic confidence assessment & evidence summary aggregation
│   │   └── rubric_evaluator.py    # Deterministic partial-credit evaluation & No Silent Zero
│   ├── integrations/              # External provider adapters (Gemini Vision OCR; Supabase planned)
│   │   ├── __init__.py            # Re-exports OCR providers & recognition contracts
│   │   └── ocr/
│   │       ├── __init__.py        # Public OCR architecture exports
│   │       ├── gemini_provider.py # Real Gemini Vision REST OCR adapter (via httpx)
│   │       ├── models.py          # OCRRecognitionRequest, OCRRecognitionResult, OCRPageResult, OCRTextBlock
│   │       └── provider.py        # OCRProvider protocol, validate_provider_response, test-only MockOCRProvider
│   ├── schemas/                   # Pydantic request/response & domain validation models
│   │   ├── __init__.py            # Re-exports public schema contracts
│   │   ├── common.py              # NyayaBaseSchema and validated primitive types
│   │   ├── health.py              # HealthResponse schema
│   │   ├── system.py              # SystemInfoResponse, ReadinessResponse, ErrorResponse
│   │   ├── submission.py          # MathSubmission, SubmissionSource, SubmissionMetadata
│   │   ├── evidence.py            # MathematicalEvidence, RecognizedStep, EvidenceReference, BoundingBox
│   │   └── evaluation.py          # EvaluationResult, EvaluationStatus, ReviewReason, ConfidenceInfo
│   └── utils/                     # Stateless, shared helper functions (planned)
│       └── __init__.py
└── tests/                         # Automated test suite (pytest)
    ├── __init__.py
    ├── test_health.py             # Health endpoint tests
    ├── unit/                      # Isolated unit tests for math, document, evaluation & utils
    │   └── __init__.py
    └── integration/               # API and workflow integration tests
        └── __init__.py
```

---

## Layer Responsibilities & Boundaries

To maintain grading integrity and testability, domain boundaries are strictly separated:

| Package | Responsibility | Must NOT Contain |
| :--- | :--- | :--- |
| `app/api/` | HTTP routing, request parsing, auth dependency injection, and response serialization via FastAPI. | Symbolic math logic, PDF/image manipulation, or rubric scoring rules. |
| `app/core/` | Environment-backed settings (`Pydantic Settings`), logging config, and security constants. | Hardcoded secrets or domain business logic. |
| `app/domain/` | Assignment, student submission, teacher review, student result contracts, and explicit submission lifecycle state transitions enforcing teacher authority. | FastAPI routes, database/ORM models, Supabase calls, or symbolic math evaluation. |
| `app/persistence/` | Stdlib SQLite schema, atomic transaction management (`DatabaseManager`), and repositories delegating all lifecycle rules to `app/domain/`. | Raw uploaded document bytes, FastAPI routes, Supabase calls, or duplicate lifecycle state machines. |
| `app/document_processing/` | PDF rendering (PyMuPDF), image validation/preprocessing (Pillow), page/region extraction, and coordinating OCR/handwriting recognition outputs. | Rubric evaluation, score calculations, or HTTP routing. |
| `app/math_engine/` | Deterministic symbolic verification with SymPy (parsing, simplification, equation solving, equivalence checking). | FastAPI imports, database calls, or AI SDK calls. |
| `app/evaluation/` | Enforcing the teacher-approved rubric gate, matching extracted steps to rubric criteria, invoking `math_engine`, computing provisional partial credit, linking evidence, and raising fairness flags (low confidence, illegible handwriting, unlisted valid methods). | Direct HTTP handling or raw PDF/image file I/O. |
| `app/integrations/` | Isolated adapters for future external services: **Google Gemini** (free-tier document/handwriting parsing & draft rubric proposals) and **Supabase** (PostgreSQL, Auth token verification, Private Storage signed URLs). | Core grading rules or mathematical verification logic. |
| `app/schemas/` | Pydantic models for API contracts and structured data exchange between layers. | Database queries or side-effectful logic. |
| `app/utils/` | Small, pure, stateless helper functions shared across modules. | Stateful services or external API clients. |

### Dependency Direction
```text
api  ──▶  evaluation  ──▶  math_engine
  │            │
  │            ├──▶  document_processing
  │            └──▶  integrations (Supabase / Gemini — future)
  └──▶  schemas / core
```

---

## OCR Architecture & Contracts (`app/integrations/ocr/`, Step 4.1)

Clean boundary separating document ingestion (`app/document_processing/`) from future OCR providers (e.g., Gemini Vision free tier) and the frozen mathematical evaluation core (`app/math_engine/`, `app/evaluation/`):

* **Contracts (`models.py`):** `OCRRecognitionRequest` (wraps `OCRReadyDocument` + optional `submission_id`), `OCRRecognitionResult`, `OCRPageResult`, `OCRTextBlock` (reuses `BoundingBox` from `app/schemas/evidence.py`), `OCRStatus` (`completed`, `completed_with_warnings`, `empty`, `failed`), `OCRProviderType` (`gemini_vision`, `mock`, `unspecified`), and `OCRBlockType`.
* **Provider Interface (`provider.py`):** Minimal `OCRProvider` `Protocol`, safe `validate_provider_response(...)` guard, and a test-only `MockOCRProvider` (explicitly marked `is_mock=True`, never fabricating text or confidence).
* **Confidence & Teacher-Review Separation:** OCR recognition confidence is strictly separate from Phase 2 mathematical verification confidence. Missing confidence/bounding boxes stay `None`, low recognition confidence (`< 0.70`) or empty/failed OCR requires teacher review (`requires_human_review=True`), and OCR uncertainty is never treated as proof of mathematical incorrectness.
* **Real vs. Mock OCR Providers (`gemini_provider.py`, Step 4.2):**
  * **`GeminiVisionOCRProvider`:** Real Gemini Vision OCR adapter using the official REST endpoint (`POST {GEMINI_API_BASE_URL}/models/{GEMINI_OCR_MODEL}:generateContent`, default model `gemini-2.5-flash-lite`) via existing `httpx` with `x-goog-api-key` header auth, `inlineData` base64 PNG payloads, and structured JSON `responseSchema`. Strictly OCR-only (never solves, corrects, or grades); never falls back silently to `MockOCRProvider`.
  * **`MockOCRProvider`:** Test-only adapter explicitly flagged `is_mock=True` for offline unit tests.
  * **Configuration (`app/core/config.py` / `backend/.env.example`):** `GEMINI_API_KEY` (optional `SecretStr`, never logged or exposed), `GEMINI_API_BASE_URL`, `GEMINI_OCR_MODEL`, `GEMINI_TIMEOUT_SECONDS`.
* **OCR-to-Evaluation Bridge (`app/evaluation/ocr_bridge.py`, Step 4.3):**
  * **Flow:** `OCRRecognitionResult → extract_solution_candidate_from_ocr(...) → evaluate_submission(...) → OCREvaluationResult`.
  * **Conservative Conversion:** Preserves exact recognized text, page order, block reading order, source references (`OCRSourceReference`), and provider-reported OCR confidence (never fabricated); excludes ordinary `TEXT` blocks while flagging `MIXED`/`UNKNOWN` or uncertain OCR outputs for manual teacher transcription rather than misclassifying OCR uncertainty as mathematical error.
  * **Mandatory Teacher-Review Safeguards:** Every `OCREvaluationResult` enforces `based_on_ocr=True`, `is_provisional=True`, `is_teacher_approved=False`, `is_published=False`, and `requires_teacher_review=True`. OCR transcription errors can affect downstream mathematical checks, so all OCR-derived marks are provisional suggestions only.
* **Unified Assignment Preparation Workflow (`app/evaluation/assignment_workflow.py`, Step 4.4):**
  * **Entry Point:** `prepare_assignment_for_teacher_review(content, validation, rubric, ocr_provider, ...)` → `AssignmentWorkflowResult` containing `TeacherReviewPackage`.
  * **End-to-End Backend Flow:** `Validate (Step 3.1) → prepare_document_for_ocr (Steps 3.2–3.5) → OCRProvider.recognize (GeminiVisionOCRProvider or test-only MockOCRProvider) → validate_provider_response → evaluate_ocr_recognition (Step 4.3 → Phase 2 evaluate_submission) → TeacherReviewPackage`.
  * **Teacher-Assisted Safeguards:** Every output is a **teacher-review preparation package, not a published grade** (`is_provisional=True`, `requires_teacher_review=True`, `is_teacher_approved=False`, `is_published=False`). Failed OCR still preserves the original prepared pages for manual teacher review and never falls back silently to `MockOCRProvider`.
* **Run End-to-End Integration & Opt-In Live Gemini Tests:**
  ```powershell
  # Offline E2E integration tests (default)
  .\backend\.venv\Scripts\python.exe -m pytest backend\tests\integration\test_assignment_evaluation_e2e.py -v

  # Opt-in live Gemini Vision OCR test (skipped unless explicitly enabled with GEMINI_API_KEY)
  $env:NYAYAMATH_RUN_LIVE_GEMINI_TESTS = "true"
  .\backend\.venv\Scripts\python.exe -m pytest backend\tests\integration\test_gemini_live_ocr.py -v
  ```

---

## Document Processing (`app/document_processing/`, Steps 3.1–3.2)

Secure, in-memory upload validation and page preparation using PyMuPDF and Pillow with **zero disk writes and zero content logging**:

* **Upload Validation (`validator.py`, Step 3.1):**
  * **Supported Formats:** `application/pdf` (`.pdf`), `image/png` (`.png`), `image/jpeg` (`.jpg`, `.jpeg`).
  * **Checks (`validate_document`):** Magic-byte signature verification (`%PDF-`, PNG, JPEG), extension/MIME mismatch rejection, PDF encryption/page-count/structure checks (PyMuPDF), and image integrity/decompression-bomb checks (Pillow with `Image.MAX_IMAGE_PIXELS` preserved).
* **PDF Page Extraction & Image Preparation (`page_extractor.py`, Step 3.2):**
  * **Entry Point:** `extract_document_pages(content, validation, *, render_dpi=None, ...)` — accepts only documents that passed `validate_document()`.
  * **PDF Rendering:** Renders pages sequentially into RGB PNG `ExtractedPage` objects at configurable `PDF_RENDER_DPI` (default `150` DPI, bounded `[72, 300]` via `MAX_PDF_RENDER_DPI`), preserving aspect ratio and page order (`page_index` 0-based, `page_number` 1-based). Estimates rendered pixel dimensions before allocating pixmaps and releases pixmaps immediately.
  * **Image Preparation:** Wraps validated RGB PNG/JPEG uploads as single-page `ExtractedPage` objects without unnecessary re-encoding (converts non-RGB modes like RGBA to RGB in memory).
  * **All-or-Nothing Semantics:** Never returns partial pages if any individual page fails; closes PyMuPDF documents in `finally`.
* **Configurable Limits (`app/core/config.py`):** `MAX_UPLOAD_FILE_SIZE_BYTES` (10 MB), `MAX_PDF_PAGES` (20), `MAX_IMAGE_WIDTH` / `MAX_IMAGE_HEIGHT` (10,000 px), `MAX_IMAGE_PIXELS` (50M px), `PDF_RENDER_DPI` (150), `MAX_PDF_RENDER_DPI` (300).
* **Image Preprocessing (`preprocessor.py`, Step 3.3):**
  * **Entry Point:** `preprocess_document_pages(extraction, *, options=None, ...)` — pure Pillow (no OpenCV/NumPy), in-memory only, deterministic.
  * **Original Preservation:** Never mutates `ExtractedPage.image_bytes`; each `PreprocessedPage` retains `original_page` alongside candidate `rgb_bytes`, `grayscale_bytes`, and optional `threshold_bytes`.
  * **Operations & Defaults (`app/core/config.py`):** RGB normalization + grayscale (always), conservative contrast enhancement (`PREPROCESS_CONTRAST_FACTOR=1.15`, bounded `1.0–2.0`), optional light denoising (`PREPROCESS_ENABLE_DENOISE=false`, Pillow 3×3 `MedianFilter`), optional conservative binary thresholding (`PREPROCESS_ENABLE_THRESHOLD=false`, `PREPROCESS_THRESHOLD_VALUE=180`, never the sole retained variant).
  * **Note:** Processed variants are candidates for future OCR; no OCR accuracy improvement is claimed until OCR is implemented and evaluated.
* **Document Quality Assessment (`quality_assessor.py`, Step 3.4):**
  * **Entry Point:** `assess_document_quality(document: PreprocessingResult | PageExtractionResult, ...)` — pure Pillow (`ImageStat`, `histogram`, `FIND_EDGES`), in-memory, deterministic.
  * **Measurements & Issue Codes:** Computes `mean_brightness`, `contrast_std`, `edge_intensity`, `near_white_ratio`, `near_black_ratio`, and `content_signal_ratio`; flags `blank_or_nearly_blank`, `low_contrast`, `too_dark`, `too_bright`, and `potentially_blurry` with actionable recommendations.
  * **Heuristic Warning Behavior:** Statuses `good`, `acceptable`, `poor` (visual warnings — never auto-rejects uploads), and `failed` (technical failure only). Explicitly marked `is_heuristic=True` and **must not be interpreted as OCR confidence or mathematical readability proof**.
* **OCR-Ready Document Preparation (`document_preparer.py`, Step 3.5):**
  * **Complete Ingestion Flow:** `Validate (Step 3.1) → Extract (Step 3.2) → Preprocess (Step 3.3) → Assess Quality (Step 3.4) → Prepare OCR-Ready Document (Step 3.5)`.
  * **Entry Point:** `prepare_document_for_ocr(content, validation, ...)` → `DocumentPreparationResult` (`ready`, `ready_with_warnings`, or `failed` with all-or-nothing semantics).
  * **OCR Handoff Contract (`OCRReadyDocument` & `OCRReadyPage`):** Provides ordered pages reusing `PreprocessedPage` directly (zero duplicate image byte buffers), convenience accessors (`original_image_bytes`, `preferred_image_bytes`, `rgb_image_bytes`, `grayscale_image_bytes`, `threshold_image_bytes`), per-page and document quality warnings, `problematic_page_numbers`, and `ocr_completed=False`.
  * **Default OCR Candidate:** `grayscale` (`PreferredOCRVariant.GRAYSCALE`) is the default candidate because it removes background color noise while preserving faint pencil/ink shading without binary thresholding artifacts; original, RGB, and optional threshold variants remain available alongside it.
* **Current Limitations:** Complete in-memory document preparation only — **OCR, handwriting recognition, Gemini AI parsing, Supabase storage, database persistence, and HTTP upload endpoints remain unimplemented**.
* **Run Document Processing Tests:**
  ```powershell
  .\backend\.venv\Scripts\python.exe -m pytest backend\tests\unit\test_document_validation.py backend\tests\unit\test_page_extractor.py backend\tests\unit\test_preprocessor.py backend\tests\unit\test_quality_assessor.py backend\tests\unit\test_document_preparer.py -v
  ```

---

## Rubric-Based Partial Credit Evaluation (`app/evaluation/`)

Deterministic rubric evaluation orchestrating `app/math_engine/` with **zero dependency on FastAPI, OCR, Gemini, or Supabase**:

* **Rubric Contracts (`models.py`):** `MarkingRubric` and `RubricCriterion` (`initial_equation`, `intermediate_step`, `final_answer`, `expression_match`, `manual_review`). Enforces positive marks, unique `criterion_id`, exact total match (`sum(criteria.marks) == max_marks`), max 20 criteria, safe validation of `expected_math` via `parse_expression()`, and double-marking prevention (rejects duplicate `(criterion_type, normalized_expected_math)` targets).
* **Criterion & Partial-Credit Evaluation (`rubric_evaluator.py`):** `evaluate_solution_against_rubric(raw_steps, rubric)` evaluates each criterion independently, awards marks only for positively verified criteria (requiring valid transitions for `intermediate_step`), prevents claiming the same step twice, and flags a matching final answer as `inconclusive` + `requires_human_review=True` if preceded by an invalid intermediate step.
* **Evaluation Statuses:**
  * Criterion: `satisfied`, `not_satisfied`, `inconclusive`, `unsupported`, `not_evaluated`.
  * Overall: `evaluated` (all criteria resolved; provisional `awarded_marks` populated, including confirmed `0.0`), `needs_review` (`awarded_marks=None`, `confirmed_earned_marks` reported, `requires_human_review=True`), `unsupported`, `invalid_rubric`.
* **No Silent Zero & Human Review:** Missing working, inconclusive/domain-restricted steps, unsupported notation, and manual-review criteria leave `awarded_marks=None` and set `requires_human_review=True`. All scores remain `is_provisional=True` pending teacher finalization.
* **Known Limitations (Phase 2 Core):**
  * **Limited Mathematical Notation:** Supports grades 8–10 algebra expressions (integers, exact rationals/decimals, allowlisted single-letter variables, `+`, `-`, `*`, `/`, `^`/`**`, `²`/`³`, `sqrt`, `abs`); trig/log/calculus and inequalities remain unsupported.
  * **Polynomial Equation Scope:** Automated equation equivalence covers single polynomial equations; systems of equations, inequalities, and rational/radical equations are flagged `inconclusive` for teacher review.
  * **No OCR / Handwriting Recognition:** Evaluates pre-segmented step text only; image/PDF transcription is not yet implemented.
  * **Heuristic Confidence Only:** Confidence values are rule-based verification heuristics, not calibrated probabilities.
  * **No Bounding-Box Coordinates:** Evidence references step indices and text; page bounding boxes will attach after document ingestion.
  * **No Persistence or Evaluation API Endpoints:** Pure in-process evaluation core only (no database, Supabase, or FastAPI grading endpoints yet).
* **Evidence & Confidence Reporting (`reporting.py`, Step 2.5):**
  * **Criterion Evidence (`CriterionEvidence`):** Records `criterion_id`, actual `step_index`, original & normalized student text (safely truncated at 256 chars), `expected_math`, `verification_method` (`equation_comparison`, `expression_comparison`, `step_transition_verification`, `manual_review`, `not_executed`), `verification_outcome`, and a clear explanation without fabricating unchecked evidence.
  * **Overall Evidence Summary (`EvaluationEvidenceSummary`):** Aggregates exact criterion counts (`total`, `satisfied`, `not_satisfied`, `inconclusive`, `unsupported`, `not_evaluated`, `criteria_requiring_review`), `evidence_completeness`, `overall_confidence_level`, `ConfidenceInfo` (reused from `app/schemas/evaluation.py`), and `requires_human_review`.
  * **Heuristic Confidence Levels:** `high` (all criteria deterministically verified), `medium` (mixed resolved + pending review), `low` (uncertain or unsupported), `unavailable` (missing evidence or manual-only). Numerical confidence values are **explicit rule-based heuristics**, never statistical probabilities or AI-calibrated scores, and never override mathematical verification or finalize provisional grades.
* **Unified Evaluation Pipeline (`pipeline.py`, Step 2.6):**
  * **Entry Point:** `evaluate_submission(submission: MathSolution | Sequence[str], rubric: MarkingRubric, *, submission_id: str | None = None) -> SubmissionEvaluationPipelineResult`.
  * **Flow:** Validates inputs safely → runs step verification once (`verify_solution` / `verify_steps`) → passes `step_verification` into `evaluate_solution_against_rubric` (zero duplicate verification) → returns a unified, JSON-serializable `SubmissionEvaluationPipelineResult` composing `step_verification`, `evaluation` (with `criterion_results`, `CriterionEvidence`, and `EvaluationEvidenceSummary`), `confidence_level`, `confidence`, and `requires_human_review`.
  * **Pipeline Statuses:** `evaluated` (provisional `awarded_marks` populated), `needs_review`, `unsupported_notation`, `invalid_input` (all non-`evaluated` statuses set `awarded_marks=None` and `requires_human_review=True`).
* **Run Evaluation & Pipeline Tests:**
  ```powershell
  .\backend\.venv\Scripts\python.exe -m pytest backend\tests\unit\test_rubric_evaluator.py backend\tests\unit\test_evaluation_reporting.py backend\tests\unit\test_evaluation_pipeline.py -v
  ```

---

## Mathematical Engine (`app/math_engine/`)

Pure symbolic mathematics module with **zero dependency on FastAPI, HTTP, databases, OCR, Gemini, or Supabase**.

### Step 2.1 Capabilities
* **`normalize_expression(raw)` (`normalizer.py`):** Trims/collapses whitespace, converts Unicode operators (`×`, `⋅`, `·` → `*`, `÷` → `/`, `−`, `–`, `—` → `-`), converts caret exponents (`^` → `**`), and inserts explicit `*` for unambiguous implicit multiplication (`2x`, `3(x+1)`, `(x+1)(x-1)`, `x(x+1)`).
* **`parse_expression(raw)` (`parser.py`):** Uses `ast.parse(..., mode="eval")` and an explicit AST-to-SymPy builder (never calls `eval()`, `exec()`, `sympy.sympify()`, or `sympy.parse_expr()`).
* **Supported Syntax:** Integers, decimals (exact `sympy.Rational`), fractions, allowlisted single-letter algebra variables (`a, b, c, k, m, n, p, q, r, t, u, v, x, y, z`), `+`, `-`, `*`, `/`, `^`/`**`, parentheses, and allowlisted single-argument functions (`sqrt`, `abs`).
* **Unsupported Syntax & Rejection Behavior:** Returns structured `ParsedExpression` / `ExpressionParseResult` statuses (`empty_input`, `invalid_syntax`, `unsupported_notation`, `limit_exceeded`) without executing arbitrary code or exposing raw internal tracebacks. Rejects non-allowlisted identifiers/functions, equations (`=`), booleans/strings, division by zero, and expressions exceeding safety limits (256 chars, 100 AST nodes, depth 20, exponent magnitude 100, integer digits 18).
### Step 2.2 Capabilities (Equivalence Checking)
* **`compare_answers(student, expected)` / `compare_expressions(...)` / `compare_equations(...)` (`comparator.py`):**
  * **Expression Equivalence:** Deterministic SymPy simplification for arithmetic, algebraic expansion/factorization, fractions, decimals, allowlisted variables, and real-valued `sqrt`/`abs` identities. Detects differing symbolic domain restrictions (e.g., `(x^2 - 1)/(x - 1)` vs `x + 1` or `sqrt(x)^2` vs `x`) and returns `inconclusive` + `requires_human_review=True` rather than blindly simplifying away restrictions.
  * **Equation Equivalence:** Splits equations on a single `=`, parses both sides via `parse_expression()`, and compares polynomial residuals (`lhs - rhs`) up to non-zero constant scaling without calling unrestricted `sympy.solve()`. Distinguishes extraneous roots (`x = 1` vs `x^2 = 1` → `not_equivalent`), flags multiplicity differences (`(x - 1)^2 = 0` vs `x - 1 = 0`) and rational/radical equations as `inconclusive` + `requires_human_review=True`.
  * **Supported Comparison Statuses:** `equivalent`, `not_equivalent`, `inconclusive`, `invalid_input`, `unsupported_notation`. Never assigns marks; `inconclusive` always sets `is_equivalent=None` and `requires_human_review=True`.
  * **Known Limitations:** Inequalities (`<`, `>`, `<=`, `>=`, `!=`) are rejected as `unsupported_notation`; systems of equations and non-polynomial equations are not auto-solved and are held for teacher review.
### Step 2.3 Capabilities (Step-by-Step Verification)
* **`verify_step_transition(...)` / `verify_solution(MathSolution)` / `verify_steps(raw_steps)` (`step_verifier.py`):**
  * Verifies consecutive transitions (`Step 1 → Step 2 → Step 3 ...`) deterministically by reusing Step 2.1 parsing and Step 2.2 equivalence comparison.
  * **Supported Transformations:** Addition, subtraction, multiplication, division, polynomial expansion, factorization, and algebraic simplification across equations and expressions (including Unicode superscripts `²` and `³`).
  * **Verification Statuses:** Step statuses (`valid`, `invalid`, `inconclusive`, `invalid_input`, `unsupported_notation`) and solution statuses (`verified`, `invalid`, `inconclusive`, `invalid_input`, `unsupported_notation`), tracking valid/invalid/inconclusive counts and `first_invalid_step_index`.
  * **No Silent Zero:** Domain-sensitive, rational-equation, radical, and unsupported transitions return `inconclusive` or `unsupported_notation` with `requires_human_review=True`, and a solution with any inconclusive transition is never marked `verified`. No marks are assigned in Step 2.3.
  * **Known Limitations:** Single-step solutions have no transitions to verify (`inconclusive` + human review); max 30 steps per solution; systems of equations and inequalities remain out of scope.
* **Run Math Engine Tests:**
  ```powershell
  .\backend\.venv\Scripts\python.exe -m pytest backend\tests\unit\test_math_parser.py backend\tests\unit\test_math_comparator.py backend\tests\unit\test_step_verifier.py -v
  ```

---

## Schema Organization (`app/schemas/`)

Schemas contain **data definitions and validation only** (no SymPy calculations, OCR, Gemini calls, Supabase queries, or grading algorithms):

* `common.py`: `NyayaBaseSchema` (`extra="forbid"`, whitespace stripping, assignment validation) and validated domain types (`IdentifierStr`, `ConfidenceScore`, `MarksValue`, `MaxMarksValue`).
* `health.py` & `system.py`: Operational endpoint contracts (`HealthResponse`, `SystemInfoResponse`, `ReadinessResponse`, `ErrorResponse`).
* `submission.py`: Input contracts for handwritten images/PDFs, printed images/PDFs, and text submissions (`MathSubmission`, `SubmissionSource`, `SubmissionMetadata`).
* `evidence.py`: Evidence-linked marking contracts (`MathematicalEvidence`, `RecognizedStep`, `EvidenceReference`, `BoundingBox`, `VerificationStatus`), decoupled from grading logic.
* `evaluation.py`: Provisional evaluation contracts (`EvaluationResult`, `EvaluationStatus`, `ReviewReason`, `ConfidenceInfo`) enforcing the **No Silent Zero** principle structurally (`unreadable`, `unsupported_math`, and `pending` states require `awarded_marks=None`; `unreadable`, `unsupported_math`, and `needs_review` require `requires_human_review=True`; legitimate `0.0` marks are only valid under `status="evaluated"`).

---

## Exception Handling (`app/core/exceptions.py`)

All API errors return the standardized `ErrorResponse` JSON contract:
* **`HTTPException` (4xx/5xx):** Preserves original HTTP status code and headers (`{"error": "http_error", "detail": "..."}`).
* **`RequestValidationError` (422):** Returns sanitized field-level validation details (`field`, `message`, `type`) without echoing raw submitted values (`{"error": "validation_error", "detail": "Request validation failed.", "errors": [...]}`).
* **Unhandled `Exception` (500):** Logs the exception internally via Python `logging` (`nyayamath.exceptions`, without logging headers, tokens, or request bodies) and returns a safe generic message (`{"error": "internal_server_error", "detail": "An unexpected internal error occurred."}`) with no stack traces.

---

## Available Endpoints

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Root-level liveness check confirming the FastAPI service is running. |
| `GET` | `/api/v1/health` | Versioned liveness check returning the same structured health payload. |
| `GET` | `/api/v1/system/info` | Returns safe, non-sensitive application metadata (`application`, `version`, `environment`, `api_prefix`, and `debug` when not in `production`). Never exposes secrets or filesystem paths. |
| `GET` | `/api/v1/system/readiness` | Lightweight application readiness check distinguishing local app/config readiness from unimplemented external integrations (Gemini, Supabase, database). |

### Example Responses

#### `GET /health` and `GET /api/v1/health`
```json
{
  "status": "healthy",
  "service": "NyayaMath AI",
  "version": "0.1.0"
}
```

#### `GET /api/v1/system/info` (Development)
```json
{
  "application": "NyayaMath AI",
  "version": "0.1.0",
  "environment": "development",
  "api_prefix": "/api/v1",
  "debug": true
}
```
*(In `production`, the `debug` field is omitted.)*

#### `GET /api/v1/system/readiness`
```json
{
  "status": "ready",
  "application_ready": true,
  "environment": "development",
  "version": "0.1.0",
  "checks": {
    "application": "ok",
    "configuration": "ok"
  },
  "external_integrations": {
    "gemini": "not_implemented",
    "supabase": "not_implemented",
    "database": "not_implemented"
  }
}
```

---

## Assignment, Submission & Review API (`/api/v1`, Step 5.3)

All endpoints reuse Step 5.1 domain rules (`app/domain/`) and Step 5.2 SQLite repositories (`app/persistence/`).

### Endpoints
* **Classrooms, Student Identity & Notifications:** `GET /api/v1/students/me/profile` (student permanent `NYM-YYYY-NNNNNN` ID), `GET /api/v1/students/me/notifications` & `POST /api/v1/students/me/notifications/{notification_id}/read` (in-app assignment notifications), `POST /api/v1/classrooms`, `GET /api/v1/classrooms`, `GET /api/v1/classrooms/{classroom_id}`, `PATCH /api/v1/classrooms/{classroom_id}`, `PATCH /api/v1/classrooms/{classroom_id}/status`, `POST /api/v1/classrooms/{classroom_id}/regenerate-code`, `GET /api/v1/classrooms/{classroom_id}/members?q=...` (owning teacher), `GET /api/v1/classrooms/invitations/{code}` (safe PII-free preview), `POST /api/v1/classrooms/invitations/{code}/join` (student), `GET /api/v1/students/me/classrooms`, `GET /api/v1/students/me/classrooms/{classroom_id}`.
* **Assignments:** `POST /api/v1/assignments/extract-from-pdf` (teacher PDF question extraction with original file preservation), `POST /api/v1/assignments` (teacher; requires explicit `teacher_confirmed_extraction=true` when `source_document_ref` is attached), `GET /api/v1/assignments`, `GET /api/v1/assignments/{assignment_id}`, `GET /api/v1/assignments/{assignment_id}/source-document` (owning teacher), `PATCH /api/v1/assignments/{assignment_id}/status` (owning teacher).
* **Submissions:** `POST /api/v1/assignments/{assignment_id}/submissions` (student multipart upload), `GET /api/v1/submissions/{submission_id}` (role-scoped), `GET /api/v1/assignments/{assignment_id}/submissions` (owning teacher), `GET /api/v1/students/me/submissions` (student, excludes provisional marks).
* **Teacher Review & Workbench (Phase B):** `GET /api/v1/teacher/workbench?q=&classroom_id=&status_filter=&review_status=&sort=` (unified KPIs, upcoming deadlines, filterable/sortable inbox), `GET /api/v1/teacher/review-queue`, `GET /api/v1/teacher/submissions/{submission_id}/review-package` (includes byte-free `analysis_evidence` & `structured_feedback`), `POST /api/v1/teacher/submissions/{submission_id}/review/start`, `POST /api/v1/teacher/submissions/{submission_id}/review`, `POST /api/v1/teacher/submissions/{submission_id}/review/approve`, `POST /api/v1/teacher/submissions/{submission_id}/review/reopen` (reverts pre-release review & clears approval), `POST /api/v1/teacher/submissions/{submission_id}/review/release`.
* **Tracking & Progress (Step 6.4):** `GET /api/v1/teacher/classrooms/{classroom_id}/overview`, `GET /api/v1/teacher/assignments/{assignment_id}/tracking?q=&status_filter=&timeliness=&sort=`, `GET /api/v1/teacher/students/{student_profile_id}/progress` (owning teacher only), `GET /api/v1/students/me/progress` (student-safe counts only, zero provisional/unreleased marks).
* **Student Results:** `GET /api/v1/students/me/results`, `GET /api/v1/students/me/results/{submission_id}` (returns only explicitly teacher-released results; returns HTTP 403 while unreleased).

### Authentication Boundary & Prototype Limitations
* **Fail-Closed Identity:** All assignment/submission/review/result endpoints fail closed with HTTP 401 by default. Real authentication (Supabase Auth / JWT verification) is not implemented yet.
* **Development-Only Header Adapter:** Local demos may opt into `X-Dev-Actor-Id` and `X-Dev-Actor-Role` (`teacher` | `student`) ONLY when `ENVIRONMENT=development` and `ENABLE_DEV_IDENTITY_HEADERS=true`. It is disabled by default, ignored in `testing`, and strictly rejected in `production`. Never treat it as real authentication.
* **Document Storage (Step 5.4):** Validated original PDF/PNG/JPEG bytes are persisted unmodified under opaque server-controlled keys (`<uuid4_hex>.<ext>`) in `DOCUMENT_STORAGE_PATH` (default `backend/storage/documents`, gitignored and outside public directories). Only metadata and opaque `document_ref` keys are stored in SQLite; orphan files are deleted on DB failure; OCR failure preserves the original file. Authorized retrieval is available via `GET /api/v1/teacher/submissions/{submission_id}/document` (owning teacher) and `GET /api/v1/submissions/{submission_id}/document` (owning student or teacher).

---

## Environment & Verification

All commands assume the existing virtual environment at `backend/.venv` (Python 3.12). Do not reinstall or upgrade packages without authorization.

### Run Automated Tests
```powershell
# Full backend suite
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -v

# Assignment & authorization API integration tests only
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\integration\test_assignment_api.py -v
```

### Start Development Server & Test Endpoints
```powershell
# Terminal 1: Start the backend server
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# Terminal 2: Query health and system endpoints
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/system/info
Invoke-RestMethod http://127.0.0.1:8000/api/v1/system/readiness
```
