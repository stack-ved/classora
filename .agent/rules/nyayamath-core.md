# NyayaMath AI — Permanent Core Development Rules

> **Status:** Locked Permanent Rules  
> **Target Scope:** All agent sessions, developers, and automated tools working on the NyayaMath AI codebase.  
> **Authority:** This document defines mandatory constraints and development protocols. It must be consulted and strictly obeyed during every task.

---

## A. PROJECT IDENTITY

* **Project Name:** NyayaMath AI
* **Purpose:** An AI-assisted handwritten mathematics examination grading platform providing mathematical verification, evidence-linked marking, and teacher-controlled final results.
* **Locked MVP Scope:**
  * **Target Education Level:** School grades 8–10.
  * **Target Curriculum Topic:** Algebra and equations (linear equations, quadratic equations, systems of linear equations, and polynomial simplification).
  * **User Roles:** Teacher and student accounts.
  * **Frontend Technology:** React, Vite, TypeScript.
  * **Database, Auth & Storage:** Supabase (PostgreSQL with Row Level Security, Supabase Auth, and Supabase Private Storage).
  * **Backend API:** Python and FastAPI.
  * **Mathematical Verification Engine:** SymPy.

> [!IMPORTANT]
> These requirements and stack components are **locked**. Do not independently change, extend, swap, or deprecate any of these components without explicit authorization.

---

## B. ABSOLUTE WORKFLOW PRESERVATION

The teacher-approved rubric is the central, non-negotiable authority for all grading. Under no circumstances may student evaluations proceed without a teacher-approved rubric version.

Every examination evaluation must follow this exact 12-step sequential workflow:

1. **Create Exam:** Teacher creates the exam record.
2. **Upload Question Paper & Model Answer:** Teacher uploads the question paper and model answer with expected working and marks.
3. **AI Proposal Generation:** AI extracts questions and proposes worked solutions and marking criteria.
4. **Teacher Rubric Review & Curation:** Teacher reviews and edits the proposed solution, individual criteria, marks, partial-credit rules, acceptable methods, and error-handling conditions.
5. **Consistency Validation:** System validates mark distributions, question and exam totals, and rubric consistency.
6. **Explicit Teacher Approval:** Teacher explicitly approves the rubric version.
7. **Version Locking:** System stores an immutable, locked snapshot of the approved rubric version.
8. **Student Copy Ingestion:** System accepts student answer sheet submissions (PDF or image).
9. **Backend Rubric Retrieval:** Backend retrieves the exact, locked approved rubric version.
10. **Rubric-Governed Evaluation:** Student answers are graded strictly against that exact approved rubric version.
11. **Evidence & Check Recording:** System records provisional marks, bounding-box evidence links, SymPy verification checks, confidence metrics, and review flags.
12. **Teacher Review & Finalization:** Teacher inspects flagged items, reviews provisional scores, overrides marks where necessary with documented rationales, and publishes finalized results.

> [!CAUTION]
> Never skip, reorder, combine, or bypass mandatory approval stages. Grading student copies before step 6 is strictly forbidden.

---

## C. RUBRIC INTEGRITY

1. **No Grading Against Unapproved Rubrics:** Never evaluate student submissions against a draft, missing, or unapproved rubric.
2. **No Dynamic Regeneration:** Never silently regenerate, modify, or recalculate the shared rubric during student grading.
3. **Server-Authoritative Rubric State:** Never allow frontend or client-submitted data to override trusted server-side rubric records or calculated totals.
4. **Strict Version Referencing:** Every student submission evaluation and provisional score record must store a foreign-key reference to the exact rubric version used.
5. **Immutability of Approved Versions:** Approved rubric versions must never be edited in place. Any modification requires generating a new draft version that must undergo explicit teacher validation and approval.
6. **Isolation of Overrides:** Individual student score adjustments or teacher overrides must never modify shared grading criteria or alter the baseline rubric.

---

## D. MATHEMATICAL INTEGRITY

1. **Deterministic Verification with SymPy:** Use SymPy for all supported symbolic calculations, algebraic simplifications, equation factorizations, and equivalence verifications.
2. **No AI Infallibility:** Never treat AI reasoning, OCR text output, or LLM-generated explanations as verified mathematical truth.
3. **No Step Fabrication:** Do not invent or hallucinate missing student solution steps. Grade solely on what is demonstrable from the student submission.
4. **Preservation of Valid Alternative Methods:** Do not automatically reject mathematically valid solution methods simply because they differ from the model answer. Flag unlisted alternative methods for teacher review.
5. **Granular Error Classification:** Distinguish between arithmetic mistakes, conceptual misunderstandings, and optical transcription uncertainty whenever evidence supports it.
6. **No "Silent Zeros":**
   * Do not assume an unreadable answer is mathematically incorrect.
   * Do not assign an automatic zero mark when optical character recognition (OCR) confidence is low or handwriting is illegible.
   * Flag low-confidence and unreadable submissions for manual teacher inspection.
7. **Empirical Verification Claims:** Never claim a calculation or step was mathematically verified unless the SymPy engine actually executed and validated the step.

---

## E. SECURITY RULES

1. **Secrets Management:** Always use environment variables for secrets, API tokens, and connection strings.
2. **Credential Hygiene:** Never hardcode API keys, service-role keys, database passwords, or private tokens anywhere in the codebase.
3. **Client Privilege Restriction:** Never expose privileged credentials (such as Supabase service-role keys) to frontend client code.
4. **Private Storage Enforcement:** Keep student answer sheets, question papers, and model answers in private Supabase Storage buckets. Never use public URLs. Access must be granted exclusively via authenticated, short-lived signed URLs generated on the backend.
5. **Backend Authentication & Authorization:** Enforce authentication and authorization checks on every backend endpoint.
6. **Row Level Security (RLS):** Apply strict Supabase Row Level Security policies to all database tables to enforce tenant and role isolation.
7. **Zero Client Trust:** Validate all incoming requests and payloads on the server. Never trust client-supplied user roles, rubric approval statuses, mark totals, or resource ownership.
8. **No Security Bypasses:** Never disable, weaken, or bypass security policies, RLS rules, or authentication checks merely to make a test or feature work.
9. **Privacy in Telemetry:** Never log or leak private student information, personally identifiable information (PII), or confidential answer sheets in server logs or error responses.

---

## F. FILE MODIFICATION RULES

Before modifying any file in the repository:
1. **Inspect:** Examine the file's current contents and context.
2. **Trace Dependencies:** Understand its callers, imports, and downstream dependencies.
3. **Minimize Blast Radius:** Identify the smallest safe change required to achieve the goal.
4. **Preserve Integrity:** Preserve unrelated functionality, comments, and structure.
5. **Avoid Duplication:** Prevent duplicate components, redundant utility functions, and duplicate business logic.

**Forbidden Actions:**
* Never rewrite the entire project or unrelated modules to implement a small feature.
* Never delete files without explicit user authorization.
* Never rename major directories, tables, or modules without explicit approval.
* Never replace working functionality with placeholder, dummy, or mock implementations.
* Never modify unrelated database migrations.
* Never change the locked technology stack independently.
* Never perform destructive database changes without prior authorization.

> If a requested change conflicts with existing code or locked architecture, **stop immediately** and explain the conflict.

---

## G. DEPENDENCY AND PLUGIN RULES

1. **Frontend Dependencies:** Inspect `package.json` before proposing or adding any frontend package.
2. **Python Dependencies:** Inspect Python dependency files (`requirements.txt`, `pyproject.toml`) before proposing or adding any Python package.
3. **Prefer Existing Tools:** Always prefer using already installed libraries and standard library tools when suitable.
4. **Documented Justification:** Clearly explain why every proposed dependency is strictly required.
5. **No Speculative Installs:** Never install a package just because it might be useful in the future.
6. **No Unnecessary Tooling:** Do not add extraneous MCP servers, extensions, or third-party plugins.
7. **Explicit Permission Required:** Always obtain user approval before installing any new package or external integration.
8. **No Blind Upgrades:** Do not upgrade dependency trees or major package versions without explicit authorization.

---

## H. DATABASE AND MIGRATION RULES

1. **Schema Inspection:** Inspect the existing database schema and migrations before writing or modifying schema files.
2. **Version-Controlled Migrations:** Use sequential, version-controlled SQL migration files for all schema changes.
3. **No Destructive Shortcuts:**
   * Never reset or drop a database to fix an ordinary development or debugging problem.
   * Never delete existing records or truncate tables as a troubleshooting shortcut.
4. **Data Preservation:** Design migrations to preserve existing data safely.
5. **Relational Rigor:** Include appropriate foreign keys, cascading constraints, unique constraints, and indexes.
6. **Boundary Enforcement:** Enforce teacher, student, and exam ownership boundaries at the schema and RLS level.
7. **History Preservation:** Keep approved rubric versions and student grading audit records permanently intact.
8. **Explicit Authorization:** Always obtain explicit human approval before executing destructive SQL statements or applying production migrations.

---

## I. AI AGENT EXECUTION RULES

Work on **exactly one approved task at a time**.

For every task, follow this standard operating procedure:
1. **Read:** Read the task instructions completely and carefully.
2. **Inspect:** Inspect all relevant files and existing state before acting.
3. **Plan:** State a clear, minimal implementation plan.
4. **Scope:** Explicitly identify the files that will be created or modified.
5. **Implement:** Implement only the approved scope.
6. **Verify:** Run relevant checks, linters, and tests.
7. **Review:** Inspect the final diffs and output files.
8. **Report:** Report results honestly, including what was completed, commands run, and any unresolved issues.
9. **Wait:** Stop and wait for the user's next instruction.

**Handling Ambiguity:**
* If a requirement is ambiguous or underspecified, stop and ask one focused clarification question. Do not guess.

**Handling Failure:**
* Do not make random changes to unrelated files.
* Do not hide or silence error messages.
* Explain the root cause once diagnosed.
* Preserve the last known working state.
* Suggest the smallest safe corrective fix.

> Never continue to the next milestone or implementation phase automatically.

---

## J. CONTEXT AND MEMORY MANAGEMENT

Do not assume that previous agent conversation history is permanently preserved or accessible across sessions.

The following project files serve as the authoritative **sources of truth**:
* `README.md`: High-level product definition, locked requirements, architecture, and current repository status.
* `.agent/rules/nyayamath-core.md`: Permanent, non-negotiable development rules (this document).
* `IMPLEMENTATION_TRACKER.md`: Project task progress, milestone statuses, and implementation notes (when created).
* Relevant architecture specifications and schema definitions as they are created.

**Protocol:**
* Before starting each new task, inspect the relevant project documentation.
* Update `IMPLEMENTATION_TRACKER.md` only when explicitly requested in the task scope.
* Never invent completed progress or claim unverified capabilities.

---

## K. TESTING REQUIREMENTS

A successful build or compilation does not prove the grading system is pedagogically or mathematically correct.

All features must be validated with comprehensive automated tests covering:
1. **Authentication and Authorization:** Role separation between teachers and students.
2. **Rubric Approval Enforcement:** Negative tests confirming submissions cannot be evaluated against unapproved rubrics.
3. **Rubric Version Consistency:** Verification that criterion weights and mark totals validate correctly.
4. **Mathematical Equivalence:** SymPy unit tests covering equation solving, factorization, expansions, and edge cases.
5. **Partial-Credit Calculations:** Validation that partial marks are awarded accurately based on defined criteria.
6. **Unlisted Alternative Methods:** Verification that non-standard solution methods trigger review flags instead of erroneous deductions.
7. **Unreadable Handwriting & OCR Ambiguity:** Verification that low-confidence transcriptions trigger review flags rather than zero marks.
8. **Provisional vs. Finalized Scoring:** Tests confirming that AI scores remain provisional until explicit teacher finalization.
9. **Audit Trail Integrity:** Tests ensuring every score override, timestamp, and teacher rationale is persisted.
10. **Student Data Isolation:** Security tests confirming students cannot access peers' submissions or unapproved rubrics.

> [!WARNING]
> Never claim tests passed unless they were actually executed and their output results inspected.

---

## L. STOP CONDITIONS

The agent must **immediately stop and request human approval** before:
1. Changing any locked MVP requirement (grade level, topic, roles, inputs).
2. Modifying the locked technology stack (React, Vite, TS, Supabase, FastAPI, SymPy).
3. Deleting, replacing, or deprecating existing working features.
4. Performing destructive database operations (dropping tables/columns, resetting databases, truncating data).
5. Modifying authentication, authorization, or Row Level Security architecture.
6. Publishing, modifying, or exposing private student data or storage bucket privacy.
7. Modifying an approved grading rubric version in place.
8. Installing major new libraries, dependencies, external APIs, or integrations.
9. Taking any irreversible action.

