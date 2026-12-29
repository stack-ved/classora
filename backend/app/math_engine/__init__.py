"""Deterministic symbolic mathematics engine (SymPy).

Current capabilities (Phase 2, Steps 2.1–2.3):
- Deterministic mathematical expression normalization (`normalize_expression`)
- Safe AST-to-SymPy expression parsing (`parse_expression`) with allowlisted
  variables/functions and complexity limits (no eval/exec/sympify)
- Deterministic expression & polynomial equation equivalence checking
  (`compare_answers`, `compare_expressions`, `compare_equations`)
- Step-by-step mathematical solution verification
  (`verify_step_transition`, `verify_solution`, `verify_steps`)

Boundary: Pure mathematical logic only. Must not depend on FastAPI,
database clients, or AI providers.
"""

from app.math_engine.comparator import (
    compare_answers,
    compare_equations,
    compare_expressions,
)
from app.math_engine.models import (
    MAX_SOLUTION_STEPS,
    ComparisonResult,
    ComparisonStatus,
    ComparisonType,
    ExpressionParseResult,
    MathSolution,
    MathStep,
    OverallVerificationStatus,
    ParsedExpression,
    ParseStatus,
    SolutionVerificationResult,
    StepTransitionResult,
    StepVerificationStatus,
)
from app.math_engine.normalizer import (
    ALLOWED_FUNCTION_NAMES,
    ALLOWED_VARIABLES,
    normalize_expression,
)
from app.math_engine.parser import (
    MAX_AST_DEPTH,
    MAX_AST_NODES,
    MAX_EXPONENT_ABS,
    MAX_EXPRESSION_LENGTH,
    parse_expression,
)
from app.math_engine.step_verifier import (
    verify_solution,
    verify_step_transition,
    verify_steps,
)

__all__ = [
    "ALLOWED_FUNCTION_NAMES",
    "ALLOWED_VARIABLES",
    "ComparisonResult",
    "ComparisonStatus",
    "ComparisonType",
    "ExpressionParseResult",
    "MAX_AST_DEPTH",
    "MAX_AST_NODES",
    "MAX_EXPONENT_ABS",
    "MAX_EXPRESSION_LENGTH",
    "MAX_SOLUTION_STEPS",
    "MathSolution",
    "MathStep",
    "OverallVerificationStatus",
    "ParseStatus",
    "ParsedExpression",
    "SolutionVerificationResult",
    "StepTransitionResult",
    "StepVerificationStatus",
    "compare_answers",
    "compare_equations",
    "compare_expressions",
    "normalize_expression",
    "parse_expression",
    "verify_solution",
    "verify_step_transition",
    "verify_steps",
]
