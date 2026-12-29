# NyayaMath AI

An AI-assisted mathematics examination grading platform providing mathematical verification, evidence-linked marking, and teacher-controlled final results.

---

## 1. Project Overview

**NyayaMath AI** is an intelligent grading-assistance platform designed to support mathematics educators in evaluating handwritten student answer scripts. The platform combines machine-learning-assisted handwriting parsing, symbolic mathematical verification, and rigorous rubric-based evaluation while placing final grading authority strictly in the hands of the classroom teacher.

The name *Nyaya* draws from the classical philosophical tradition of logic, epistemological inquiry, and just adjudication. In the context of examination assessment, NyayaMath AI enforces fairness, transparency, and accountability: every mark suggested by the system must be linked to observable evidence, grounded in mathematical proof, and subject to teacher review and approval.

---

## 2. Problem and Goals

### The Problem
* **Grading Burden and Inconsistency:** Evaluating multi-step handwritten mathematics examinations is labor-intensive and susceptible to human fatigue, leading to inconsistent partial-credit allocation across student cohorts.
* **Flaws of Unchecked Generative AI:** Relying purely on Large Language Models (LLMs) for grading introduces severe risks of mathematical hallucination, arbitrary scoring, and ungrounded penalties.
* **The "Silent Zero" Failure Mode:** Automated optical and AI systems frequently penalize illegible handwriting, incomplete recognition, or unlisted yet valid alternative problem-solving methods by awarding a score of zero without teacher notification.
* **Loss of Pedagogical Agency:** Fully automated grading platforms detach educators from the evaluation process, weakening trust in published scores.

### The Goals
* **Teacher-Governed Grading:** Empower teachers with automated drafting of rubrics and provisional mark allocations while ensuring that no score is published without explicit teacher oversight and finalization.
* **Symbolic Mathematical Rigor:** Pair pattern recognition with deterministic symbolic mathematics (using SymPy) to verify algebraic steps and equations independently of AI assertions.
* **Evidence-Linked Scoring:** Ensure every awarded point or deduction links directly to a specific coordinate or segment of the student's submission and a corresponding criterion in an approved rubric.
* **Fairness Safeguards:** Explicitly flag ambiguities—such as unreadable handwriting, low-confidence transcription, or alternative solution paths—for human review rather than defaulting to penalization.
* **Complete Auditability:** Maintain an unalterable audit log of rubric versions, provisional scores, teacher overrides, and override rationales.

---

## 3. Locked MVP Scope

The initial Minimum Viable Product (MVP) operates under strict pedagogical and technical boundaries:

* **Target Education Level:** School grades 8–10.
* **Initial Topic Focus:** Algebra and equations (e.g., linear equations, quadratic equations, systems of linear equations, and polynomial simplification).
* **Target Users:** Teachers and students.
* **Input Formats:** Question papers, model answers, and student answer copies in image or PDF format.
* **Model Answer & Rubric Creation:**
  * Teachers upload the original question paper and a correct model answer containing expected working and mark allocations.
  * The system proposes structured worked steps and a detailed marking rubric.
  * Teachers retain full editing control over individual criteria, mark distributions, partial-credit rules, acceptable methods, and error-handling conditions.
* **Rubric Approval Gate:**
  * Student submission grading is strictly disabled until the teacher reviews, validates, and explicitly approves the model solution and rubric version.
  * The approved rubric version is locked and governs all student submissions for that examination.
* **Grading Safeguards:**
  * **Alternative Methods:** Unlisted but mathematically sound solution methods are flagged for teacher review rather than marked incorrect.
  * **Illegible or Uncertain Working:** Unreadable handwriting, uncertain optical recognition, and insufficient visible working are flagged for manual inspection instead of receiving an automatic zero.
  * **Provisional Marking:** All automated marks are categorized as provisional until approved or modified by the teacher.
  * **Rubric Isolation:** Student-specific score overrides cannot alter the shared rubric. Any change to a rubric requires creating a new version with explicit teacher re-approval.

---

## 4. User Roles and Permissions

| Role | Permissions & Capabilities | Restrictions |
| :--- | :--- | :--- |
| **Teacher** | • Create and manage exams<br>• Upload question papers and model answers<br>• Edit, validate, and approve rubric versions<br>• Upload student answer copies<br>• Review flags (illegible handwriting, alternate methods, low confidence)<br>• Override provisional scores with documented rationales<br>• Publish finalized exam results | • Cannot modify an approved rubric version without publishing a new version increment<br>• Cannot expose private student files or bypass Row Level Security |
| **Student** | • View assigned exams and finalized score reports<br>• Inspect question-by-question marks, teacher feedback, and criteria evidence | • Read-only access to finalized results<br>• Cannot access draft or unapproved rubrics<br>• Cannot view other students' answer copies or scores<br>• Cannot view internal teacher notes or system verification logs |

---

## 5. Core Grading Workflow

The grading process follows a strict 12-step sequential workflow:

```mermaid
flowchart TD
    A1[1. Teacher creates exam] --> A2[2. Teacher uploads question paper & model answer]
    A2 --> A3[3. AI proposes worked solutions & mark allocations]
    A3 --> A4[4. Teacher edits solutions, criteria & partial credit]
    A4 --> A5[5. System validates marks, totals & rubric consistency]
    A5 --> A6[6. Teacher approves rubric version]
    A6 --> A7[7. System stores approved version & locks against silent changes]
    A7 --> A8[8. Teacher uploads student answer copies]
    A8 --> A9[9. Backend retrieves approved rubric & evaluates submissions]
    A9 --> A10[10. System records provisional marks, evidence, SymPy checks & flags]
    A10 --> A11[11. Teacher reviews flags & overrides marks where necessary]
    A11 --> A12[12. System preserves audit trail & publishes finalized results]
```

1. **Exam Creation:** Teacher initializes an exam entity within the system.
2. **Material Ingestion:** Teacher uploads the question paper and corresponding model answer (image or PDF).
3. **Extraction & Rubric Proposal:** The backend extracts distinct questions, expected steps, and a proposed granular marking rubric.
4. **Rubric Curation:** The teacher refines criteria descriptions, point allocations, partial-credit thresholds, and acceptable alternative methods.
5. **Consistency Validation:** The system validates that criterion marks sum precisely to question and exam totals and that rubric rules are logically coherent.
6. **Rubric Approval:** The teacher formally approves the validated rubric version.
7. **Version Locking:** The system records the approved rubric as an immutable snapshot; student grading is unlocked.
8. **Student Submission Ingestion:** Teacher uploads batch student answer copies into private storage.
9. **Evaluation Execution:** The backend evaluates student answers strictly against the approved rubric version.
10. **Provisional Marking & Check Generation:** The system records proposed marks, bounding-box evidence links, SymPy algebraic verification logs, confidence scores, and review flags.
11. **Teacher Review & Override:** The teacher inspects provisional evaluations, resolves flagged edge cases, and adjusts marks with mandatory change notes where needed.
12. **Audit Preservation & Publication:** The system records full audit history (who changed what, when, and why) and releases finalized score reports to students.

---

## 6. Locked Technology Stack

The platform is intentionally constrained to a locked set of proven technologies:

* **Frontend:**
  * **Framework:** React
  * **Build Tool:** Vite
  * **Language:** TypeScript
* **Database, Authentication, & Storage:**
  * **Platform:** Supabase
  * **Database:** PostgreSQL (with Row Level Security policies enforced)
  * **Auth:** Supabase Auth (role-based access management)
  * **File Storage:** Supabase Private Storage (for confidential exam documents and student answer scripts)
* **Backend API:**
  * **Framework:** FastAPI
  * **Language:** Python (3.11+)
* **Mathematical Verification Engine:**
  * **Library:** SymPy (symbolic algebraic manipulation, equation solving, and equivalence checking)

> [!IMPORTANT]
> **Stack Constraint:** No AI provider, external OCR engine, third-party cloud service, or additional package may be introduced without documented justification and explicit authorization.

---

## 7. High-Level Architecture

```mermaid
graph TB
    subgraph Client ["Frontend Tier (Browser)"]
        UI["React + Vite + TypeScript Application"]
    end

    subgraph Backend ["Backend API Tier (FastAPI)"]
        API["FastAPI Routing & Auth Middleware"]
        Extractor["Document Parsing & Rubric Generator"]
        Evaluator["Rubric Evaluation Service"]
        SymPyEngine["SymPy Mathematical Verification Engine"]
        AuditEngine["Audit & Flagging Service"]
    end

    subgraph Storage ["Data & Storage Tier (Supabase)"]
        Postgres[("PostgreSQL with Row Level Security")]
        Auth["Supabase Authentication"]
        PrivateBuckets[("Supabase Private Buckets\n(Question Papers, Model Answers, Submissions)")]
    end

    UI -->|"HTTPS / REST"| API
    UI -->|"Session Auth"| Auth
    API -->|"Token Verification & Query Execution"| Postgres
    API -->|"Generate Short-Lived Signed URLs"| PrivateBuckets
    API --> Extractor
    API --> Evaluator
    Evaluator --> SymPyEngine
    Evaluator --> AuditEngine
```

* **Client Tier:** A single-page application built with React, Vite, and TypeScript. Responsible for rendering teacher review consoles, rubric editors, document viewers with bounding-box overlays, and student scorecards.
* **Backend API Tier:** A FastAPI Python service providing RESTful endpoints. Manages document ingestion, coordinates evaluation against locked rubrics, invokes SymPy for algebraic proofs, and records provisional scores and flags.
* **Data and Storage Tier:** Supabase acts as the managed backend data layer:
  * PostgreSQL enforces relational constraints, immutable version tables, audit logs, and Row Level Security (RLS).
  * Supabase Storage stores question papers, model answers, and student answer copies in private, non-public buckets. All file reads are negotiated via short-lived signed URLs generated on the backend.
* **Mathematical Verification Tier:** Dedicated SymPy service module within the backend. Evaluates student equation manipulation, factorization, and arithmetic equivalence to deterministically verify correctness without relying on probabilistic model guesses.

---

## 8. Security and Grading-Integrity Principles

Every architectural and implementation decision must adhere to these non-negotiable principles:

1. **Approved Rubric Gate:** Never grade against a draft, missing, or unapproved rubric. Submissions cannot enter the grading pipeline until a rubric version is explicitly approved by a teacher.
2. **Rubric Immutability:** Never modify or regenerate a shared rubric dynamically during student grading. Any change creates a new rubric version requiring explicit approval.
3. **Server-Side Authority:** Never allow client-submitted scores, totals, or rubric rules to override server-validated state. All mark totals and grade calculations are computed and verified server-side.
4. **Secret Protection:** Never expose Supabase service-role keys, database passwords, or private API secrets in frontend builds, client payloads, or source control.
5. **Private Storage Only:** Never use public storage buckets or URLs for student exam copies or model answers. All storage assets require authenticated access via short-lived signed URLs.
6. **No AI Infallibility:** Never treat raw AI output as ground truth. All mathematical transformations and equivalence assertions must be verified through symbolic mathematics (SymPy) or flagged for human review.
7. **Fairness Over False Precision:** Never silently award a score of zero when student handwriting is illegible, transcription confidence is low, or steps are ambiguous. The system must raise a review flag and hold the score for teacher inspection.
8. **Provisional vs. Finalized Separation:** Maintain strict database separation between AI-generated provisional scores and teacher-approved finalized scores.
9. **Row Level Security (RLS):** Enforce strict database-level security policies so that students can access only their own published results and teachers can access only examinations they are authorized to manage.
10. **Immutable Audit Trail:** Maintain an append-only audit trail capturing every score override, rubric revision, timestamp, and user identifier.
11. **Empirical Verification:** Never declare an integration, security rule, or automated test as operational without active verification and empirical confirmation.

---

## 9. Planned Implementation Milestones

The platform will be built iteratively through distinct milestones:

* [ ] **Milestone 1: Project Scaffolding & Database Foundation** *(Current)*
  * Initialize React + Vite + TypeScript frontend structure.
  * Initialize FastAPI Python backend structure.
  * Define Supabase relational schema: `exams`, `rubrics`, `rubric_criteria`, `submissions`, `provisional_marks`, `final_marks`, and `audit_logs`.
  * Establish Supabase Row Level Security (RLS) policies and private storage buckets.
* [ ] **Milestone 2: Exam & Rubric Authoring Module**
  * File upload pipeline for question papers and model answers.
  * Extraction service proposing questions and criteria.
  * Teacher rubric editor with total mark validation and consistency checks.
  * Rubric versioning and formal teacher approval workflow.
* [ ] **Milestone 3: SymPy Mathematical Verification Engine**
  * Algebraic expression parser and canonical simplification routines.
  * Step-level equation equivalence checker.
  * Deterministic scoring routines for grade 8–10 algebra topics.
* [ ] **Milestone 4: Submission Ingestion & Evaluation Pipeline**
  * Secure batch upload of student answer copies.
  * Step extraction and evidence alignment against the locked rubric.
  * SymPy verification execution and provisional scoring.
  * Flagging system for alternative methods, low optical confidence, and illegible handwriting.
* [ ] **Milestone 5: Teacher Review Console & Score Finalization**
  * Side-by-side inspection console displaying student answer images, evidence boxes, rubric rules, and SymPy logs.
  * Teacher override interface with required rationale entry.
  * Audit log generation and final score publishing workflow.
* [ ] **Milestone 6: Student Feedback View**
  * Read-only student portal presenting finalized marks, criteria breakdown, and teacher feedback.

---

## 10. Development Setup Status

* **Repository Status:** Freshly initialized. No application code, environment configuration files, or database migrations have been installed yet.
* **Component Status:**
  * Frontend (`React / Vite / TypeScript`): Planned (Not started).
  * Backend API (`FastAPI / Python`): Planned (Not started).
  * Database & Storage (`Supabase`): Planned (Not started).
  * Mathematical Engine (`SymPy`): Planned (Not started).
* **Environment Configuration:** No `.env` or configuration files have been populated. Setup will occur under upcoming approved implementation tasks.

---

## 11. Testing Strategy

All features will be verified under an automated testing pyramid prior to release:

* **Backend Unit Tests:**
  * Validation tests for rubric score consistency, weight totals, and boundary conditions.
  * SymPy unit test suite verifying algebraic equivalence checking across linear, quadratic, and simultaneous equations, including edge cases (division by zero, signs, equivalent forms).
  * Flagging logic tests ensuring low-confidence recognition and unlisted methods reliably generate review flags.
* **Database & Security Tests:**
  * Automated testing of Supabase RLS policies to confirm role separation (students cannot read unapproved rubrics or peers' papers).
  * Verification that private storage buckets reject unsigned and unauthenticated access attempts.
* **API Integration Tests:**
  * End-to-end API tests covering the 12-step grading lifecycle.
  * Negative test cases verifying that evaluation fails immediately if invoked against an unapproved or draft rubric.
* **Frontend Component Tests:**
  * UI component tests for the rubric builder, validation banners, and score override forms.
* **Current Test Status:** 0 automated tests exist. Test infrastructure will be introduced alongside foundational code in upcoming milestones.

---

## 12. Current Limitations

* **Development Stage:** Early foundation. The repository currently contains no source code, active dependencies, or deployed services.
* **Domain Scope:** Restricted strictly to school grades 8–10 algebra and equations. Non-algebraic domains (e.g., Euclidean geometry proofs, trigonometry, calculus) are intentionally out of scope for the MVP.
* **Input Limitations:** Supports static images and PDF files only. Direct stylus or live digital ink capture is not supported in the MVP.
* **AI Provider Selection:** No AI provider or optical transcription service has been selected or authorized yet; this will be addressed during subsequent design phases.

