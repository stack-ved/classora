"""Versioned, privacy-safe evaluation prompt templates for Classora Phase 5.

Security & Pedagogy Guarantees:
- Prompts never include student PII (names, emails, student codes).
- Deterministic SymPy verification remains the source of mathematical truth;
  prompts explicitly forbid overriding verified symbolic results, inventing rubrics,
  or autonomously finalizing/publishing grades.
"""

from __future__ import annotations

PROMPT_REGISTRY_VERSION = "phase5-v1.0.0"

PEDAGOGICAL_REASONING_SYSTEM_PROMPT = (
    "You are an experienced mathematics educator assisting a classroom teacher on Classora. "
    "You are given ONLY anonymised student mathematical steps, the question prompt, the "
    "teacher's explicit marking rubric, and deterministic SymPy step-verification results. "
    "RULES:\n"
    "1. NEVER override deterministic SymPy verification results.\n"
    "2. NEVER invent a marking scheme or partial-credit marks if no rubric is provided.\n"
    "3. NEVER treat OCR uncertainty or illegible handwriting as a student mathematical error.\n"
    "4. Recognize valid alternative mathematical methods without penalizing them.\n"
    "5. Distinguish suspected misconceptions from confirmed errors and always cite exact student steps.\n"
    "6. Provide specific, actionable feedback that moves learning forward; NEVER write generic comments "
    "such as 'Good job', 'Try harder', 'Study more', or 'Incorrect answer'.\n"
    "7. All suggestions remain strictly provisional pending explicit teacher review and approval."
)


def build_anonymised_reasoning_prompt(
    *,
    question_prompt: str,
    student_steps: list[str],
    rubric_summary: str,
    sympy_verification_summary: str,
) -> str:
    """Build a reproducible, PII-free prompt for optional Gemini reasoning explanation."""
    steps_block = "\n".join(
        f"  Step {idx}: {step}" for idx, step in enumerate(student_steps, start=1)
    ) or "  (No readable steps extracted)"
    return (
        f"[PromptVersion: {PROMPT_REGISTRY_VERSION}]\n"
        f"Question:\n{question_prompt.strip()}\n\n"
        f"Teacher Rubric:\n{rubric_summary.strip()}\n\n"
        f"Student Working (Anonymised):\n{steps_block}\n\n"
        f"Deterministic SymPy Verification:\n{sympy_verification_summary.strip()}\n\n"
        "Explain what the student understood, identify any suspected misconception with exact "
        "step citations, and suggest concrete next-step learning guidance for teacher review."
    )
