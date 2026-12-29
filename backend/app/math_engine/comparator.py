"""Deterministic SymPy-based mathematical expression and equation equivalence checking.

Reuses Step 2.1's safe AST-to-SymPy parser (`parse_expression`) and never calls
eval(), exec(), sympy.sympify(), sympy.parse_expr(), or unrestricted sympy.solve().
"""

import ast

import sympy as sp

from app.math_engine.models import (
    ComparisonResult,
    ComparisonStatus,
    ComparisonType,
    ParsedExpression,
    ParseStatus,
)
from app.math_engine.parser import parse_expression

_INEQUALITY_TOKENS: tuple[str, ...] = ("<=", ">=", "!=", "<", ">", "≤", "≥", "≠")


def _has_inequality(raw: str) -> bool:
    return any(tok in raw for tok in _INEQUALITY_TOKENS)


def _map_parse_failure(
    parsed: ParsedExpression,
    label: str,
    student_input: str,
    expected_input: str,
    comparison_type: ComparisonType,
) -> ComparisonResult:
    if parsed.status == ParseStatus.UNSUPPORTED_NOTATION:
        return ComparisonResult(
            status=ComparisonStatus.UNSUPPORTED_NOTATION,
            comparison_type=comparison_type,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            message=f"{label} contains unsupported notation: {parsed.error_message}",
            requires_human_review=True,
        )
    return ComparisonResult(
        status=ComparisonStatus.INVALID_INPUT,
        comparison_type=comparison_type,
        is_equivalent=None,
        student_input=student_input,
        expected_input=expected_input,
        message=f"{label} could not be parsed: {parsed.error_message}",
        requires_human_review=False,
    )


def _extract_var_denominators(expr: sp.Expr) -> set[sp.Expr]:
    """Return canonicalized variable-dependent denominator bases in an expression."""
    denoms: set[sp.Expr] = set()
    for node in sp.preorder_traversal(expr):
        if isinstance(node, sp.Pow) and node.exp.is_negative and node.base.free_symbols:
            denoms.add(sp.expand(node.base))
    return denoms


def _extract_var_radicands(expr: sp.Expr) -> set[sp.Expr]:
    """Return canonicalized variable-dependent radicands of non-integer rational powers."""
    radicands: set[sp.Expr] = set()
    for node in sp.preorder_traversal(expr):
        if (
            isinstance(node, sp.Pow)
            and isinstance(node.exp, sp.Rational)
            and not node.exp.is_integer
            and node.base.free_symbols
        ):
            radicands.add(sp.expand(node.base))
    return radicands


def _extract_ast_domain_terms(normalized: str | None) -> tuple[set[str], set[str]]:
    """Inspect the pre-evaluation AST for variable denominators and symbolic sqrt() radicands.

    SymPy eagerly simplifies forms like `(x - 1)/(x - 1) -> 1` and `sqrt(x)**2 -> x`
    during construction. Inspecting the parsed AST preserves those domain restrictions.
    """
    var_denoms: set[str] = set()
    var_radicands: set[str] = set()
    if not normalized:
        return var_denoms, var_radicands
    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError:
        return var_denoms, var_radicands

    def _has_variable(subtree: ast.AST) -> bool:
        return any(isinstance(n, ast.Name) for n in ast.walk(subtree))

    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            if _has_variable(node.right):
                var_denoms.add(ast.dump(node.right))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "sqrt"
            and node.args
            and _has_variable(node.args[0])
        ):
            var_radicands.add(ast.dump(node.args[0]))

    return var_denoms, var_radicands


def _to_real_symbols(expr: sp.Expr) -> sp.Expr:
    """Substitute default symbols with real-valued symbols of the same name."""
    if not expr.free_symbols:
        return expr
    subs_map = {sym: sp.Symbol(sym.name, real=True) for sym in expr.free_symbols}
    return expr.xreplace(subs_map)


def _is_provably_nonzero_real(expr: sp.Expr) -> bool:
    """Conservatively check if a real-valued expression is provably non-zero at a safe point."""
    if expr.is_number:
        return bool(expr.is_zero is False)
    syms = sorted(expr.free_symbols, key=lambda s: s.name)
    for val in (2, -2, 3, -3, 5):
        subs = {s: sp.Integer(val + idx) for idx, s in enumerate(syms)}
        try:
            evaluated = sp.simplify(expr.subs(subs))
            if evaluated.is_real and evaluated.is_zero is False:
                return True
        except Exception:
            continue
    return False


def compare_expressions(student_input: str, expected_input: str) -> ComparisonResult:
    """Compare two mathematical expressions for deterministic symbolic equivalence."""
    if not isinstance(student_input, str) or not isinstance(expected_input, str):
        return ComparisonResult(
            status=ComparisonStatus.INVALID_INPUT,
            comparison_type=ComparisonType.EXPRESSION,
            is_equivalent=None,
            student_input=str(student_input) if student_input is not None else "",
            expected_input=str(expected_input) if expected_input is not None else "",
            message="Both student and expected inputs must be strings.",
            requires_human_review=False,
        )

    if _has_inequality(student_input) or _has_inequality(expected_input):
        return ComparisonResult(
            status=ComparisonStatus.UNSUPPORTED_NOTATION,
            comparison_type=ComparisonType.EXPRESSION,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            message="Inequalities are not supported for equivalence checking.",
            requires_human_review=True,
        )

    parsed_student = parse_expression(student_input)
    if not parsed_student.is_valid or parsed_student.sympy_expr is None:
        return _map_parse_failure(
            parsed_student,
            "Student answer",
            student_input,
            expected_input,
            ComparisonType.EXPRESSION,
        )

    parsed_expected = parse_expression(expected_input)
    if not parsed_expected.is_valid or parsed_expected.sympy_expr is None:
        return _map_parse_failure(
            parsed_expected,
            "Expected answer",
            student_input,
            expected_input,
            ComparisonType.EXPRESSION,
        )

    s_expr = parsed_student.sympy_expr
    e_expr = parsed_expected.sympy_expr
    s_norm = parsed_student.normalized_expression
    e_norm = parsed_expected.normalized_expression

    # Inspect domain restrictions before algebraic simplification (both AST and SymPy)
    s_denoms = _extract_var_denominators(s_expr)
    e_denoms = _extract_var_denominators(e_expr)
    s_radicands = _extract_var_radicands(s_expr)
    e_radicands = _extract_var_radicands(e_expr)
    s_ast_denoms, s_ast_radicands = _extract_ast_domain_terms(s_norm)
    e_ast_denoms, e_ast_radicands = _extract_ast_domain_terms(e_norm)

    try:
        diff = sp.expand(s_expr - e_expr)
        if diff != 0:
            diff = sp.simplify(diff)
    except Exception:
        return ComparisonResult(
            status=ComparisonStatus.INCONCLUSIVE,
            comparison_type=ComparisonType.EXPRESSION,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            student_normalized=s_norm,
            expected_normalized=e_norm,
            message="Symbolic simplification could not safely determine equivalence; requires teacher review.",
            requires_human_review=True,
        )

    if diff == 0:
        if (
            s_denoms != e_denoms
            or s_radicands != e_radicands
            or s_ast_denoms != e_ast_denoms
            or s_ast_radicands != e_ast_radicands
        ):
            return ComparisonResult(
                status=ComparisonStatus.INCONCLUSIVE,
                comparison_type=ComparisonType.EXPRESSION,
                is_equivalent=None,
                student_input=student_input,
                expected_input=expected_input,
                student_normalized=s_norm,
                expected_normalized=e_norm,
                message=(
                    "Expressions simplify identically, but have differing symbolic domain "
                    "restrictions; requires teacher review."
                ),
                requires_human_review=True,
            )
        return ComparisonResult(
            status=ComparisonStatus.EQUIVALENT,
            comparison_type=ComparisonType.EXPRESSION,
            is_equivalent=True,
            student_input=student_input,
            expected_input=expected_input,
            student_normalized=s_norm,
            expected_normalized=e_norm,
            message="Expressions are mathematically equivalent.",
            requires_human_review=False,
        )

    # Check real-valued simplification for sqrt/Abs identities (e.g., sqrt(x^2) == abs(x))
    try:
        real_diff = sp.simplify(_to_real_symbols(s_expr) - _to_real_symbols(e_expr))
    except Exception:
        real_diff = diff

    if real_diff == 0:
        if s_denoms != e_denoms:
            return ComparisonResult(
                status=ComparisonStatus.INCONCLUSIVE,
                comparison_type=ComparisonType.EXPRESSION,
                is_equivalent=None,
                student_input=student_input,
                expected_input=expected_input,
                student_normalized=s_norm,
                expected_normalized=e_norm,
                message=(
                    "Expressions match over real numbers but have differing domain "
                    "restrictions; requires teacher review."
                ),
                requires_human_review=True,
            )
        return ComparisonResult(
            status=ComparisonStatus.EQUIVALENT,
            comparison_type=ComparisonType.EXPRESSION,
            is_equivalent=True,
            student_input=student_input,
            expected_input=expected_input,
            student_normalized=s_norm,
            expected_normalized=e_norm,
            message="Expressions are mathematically equivalent over real numbers.",
            requires_human_review=False,
        )

    # Confirm definite non-equivalence when difference is a non-zero number, polynomial, or provably non-zero
    if diff.is_number and diff.is_zero is False:
        return ComparisonResult(
            status=ComparisonStatus.NOT_EQUIVALENT,
            comparison_type=ComparisonType.EXPRESSION,
            is_equivalent=False,
            student_input=student_input,
            expected_input=expected_input,
            student_normalized=s_norm,
            expected_normalized=e_norm,
            message="Expressions evaluate to different numerical values.",
            requires_human_review=False,
        )

    all_vars = sorted(diff.free_symbols, key=lambda s: s.name)
    if all_vars:
        try:
            poly = sp.Poly(diff, *all_vars)
            if not poly.is_zero:
                return ComparisonResult(
                    status=ComparisonStatus.NOT_EQUIVALENT,
                    comparison_type=ComparisonType.EXPRESSION,
                    is_equivalent=False,
                    student_input=student_input,
                    expected_input=expected_input,
                    student_normalized=s_norm,
                    expected_normalized=e_norm,
                    message="Expressions are not algebraically equivalent.",
                    requires_human_review=False,
                )
        except sp.PolynomialError:
            pass

    if _is_provably_nonzero_real(real_diff):
        return ComparisonResult(
            status=ComparisonStatus.NOT_EQUIVALENT,
            comparison_type=ComparisonType.EXPRESSION,
            is_equivalent=False,
            student_input=student_input,
            expected_input=expected_input,
            student_normalized=s_norm,
            expected_normalized=e_norm,
            message="Expressions are not mathematically equivalent.",
            requires_human_review=False,
        )

    return ComparisonResult(
        status=ComparisonStatus.INCONCLUSIVE,
        comparison_type=ComparisonType.EXPRESSION,
        is_equivalent=None,
        student_input=student_input,
        expected_input=expected_input,
        student_normalized=s_norm,
        expected_normalized=e_norm,
        message="Equivalence could not be conclusively established; requires teacher review.",
        requires_human_review=True,
    )


def _parse_equation_sides(
    raw: str,
    label: str,
    student_input: str,
    expected_input: str,
) -> tuple[ParsedExpression, ParsedExpression] | ComparisonResult:
    """Split an equation on a single '=' and parse both sides using parse_expression()."""
    if raw.count("=") != 1:
        return ComparisonResult(
            status=ComparisonStatus.INVALID_INPUT,
            comparison_type=ComparisonType.EQUATION,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            message=f"{label} must contain exactly one '=' equality separator.",
            requires_human_review=False,
        )

    lhs_raw, rhs_raw = raw.split("=", maxsplit=1)
    if not lhs_raw.strip() or not rhs_raw.strip():
        return ComparisonResult(
            status=ComparisonStatus.INVALID_INPUT,
            comparison_type=ComparisonType.EQUATION,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            message=f"{label} is malformed: both sides of '=' must be non-empty.",
            requires_human_review=False,
        )

    lhs_parsed = parse_expression(lhs_raw)
    if not lhs_parsed.is_valid or lhs_parsed.sympy_expr is None:
        return _map_parse_failure(
            lhs_parsed,
            f"{label} left-hand side",
            student_input,
            expected_input,
            ComparisonType.EQUATION,
        )

    rhs_parsed = parse_expression(rhs_raw)
    if not rhs_parsed.is_valid or rhs_parsed.sympy_expr is None:
        return _map_parse_failure(
            rhs_parsed,
            f"{label} right-hand side",
            student_input,
            expected_input,
            ComparisonType.EQUATION,
        )

    return lhs_parsed, rhs_parsed


def compare_equations(student_input: str, expected_input: str) -> ComparisonResult:
    """Compare two equations deterministically via polynomial residual equivalence."""
    if not isinstance(student_input, str) or not isinstance(expected_input, str):
        return ComparisonResult(
            status=ComparisonStatus.INVALID_INPUT,
            comparison_type=ComparisonType.EQUATION,
            is_equivalent=None,
            student_input=str(student_input) if student_input is not None else "",
            expected_input=str(expected_input) if expected_input is not None else "",
            message="Both student and expected inputs must be strings.",
            requires_human_review=False,
        )

    if _has_inequality(student_input) or _has_inequality(expected_input):
        return ComparisonResult(
            status=ComparisonStatus.UNSUPPORTED_NOTATION,
            comparison_type=ComparisonType.EQUATION,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            message="Inequalities are not supported as equations.",
            requires_human_review=True,
        )

    student_sides = _parse_equation_sides(
        student_input, "Student equation", student_input, expected_input
    )
    if isinstance(student_sides, ComparisonResult):
        return student_sides

    expected_sides = _parse_equation_sides(
        expected_input, "Expected equation", student_input, expected_input
    )
    if isinstance(expected_sides, ComparisonResult):
        return expected_sides

    s_lhs, s_rhs = student_sides
    e_lhs, e_rhs = expected_sides
    assert s_lhs.sympy_expr is not None and s_rhs.sympy_expr is not None
    assert e_lhs.sympy_expr is not None and e_rhs.sympy_expr is not None

    s_norm = f"{s_lhs.normalized_expression} = {s_rhs.normalized_expression}"
    e_norm = f"{e_lhs.normalized_expression} = {e_rhs.normalized_expression}"

    s_residual = sp.expand(s_lhs.sympy_expr - s_rhs.sympy_expr)
    e_residual = sp.expand(e_lhs.sympy_expr - e_rhs.sympy_expr)

    # Non-polynomial equations (e.g., variable denominators or symbolic radicals) are held for review
    has_domain_terms = bool(
        _extract_var_denominators(s_lhs.sympy_expr)
        or _extract_var_denominators(s_rhs.sympy_expr)
        or _extract_var_denominators(e_lhs.sympy_expr)
        or _extract_var_denominators(e_rhs.sympy_expr)
        or _extract_var_radicands(s_lhs.sympy_expr)
        or _extract_var_radicands(s_rhs.sympy_expr)
        or _extract_var_radicands(e_lhs.sympy_expr)
        or _extract_var_radicands(e_rhs.sympy_expr)
    )
    if has_domain_terms:
        return ComparisonResult(
            status=ComparisonStatus.INCONCLUSIVE,
            comparison_type=ComparisonType.EQUATION,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            student_normalized=s_norm,
            expected_normalized=e_norm,
            message=(
                "Equation contains variable denominators or symbolic radicals with domain "
                "restrictions; requires teacher review."
            ),
            requires_human_review=True,
        )

    all_vars = sorted(
        s_residual.free_symbols | e_residual.free_symbols, key=lambda sym: sym.name
    )

    # Handle constant/identity equations (no variables)
    if not all_vars:
        if s_residual == 0 and e_residual == 0:
            return ComparisonResult(
                status=ComparisonStatus.EQUIVALENT,
                comparison_type=ComparisonType.EQUATION,
                is_equivalent=True,
                student_input=student_input,
                expected_input=expected_input,
                student_normalized=s_norm,
                expected_normalized=e_norm,
                message="Both equations are equivalent numerical identities.",
                requires_human_review=False,
            )
        if (s_residual == 0) != (e_residual == 0):
            return ComparisonResult(
                status=ComparisonStatus.NOT_EQUIVALENT,
                comparison_type=ComparisonType.EQUATION,
                is_equivalent=False,
                student_input=student_input,
                expected_input=expected_input,
                student_normalized=s_norm,
                expected_normalized=e_norm,
                message="Equations do not have equivalent truth values.",
                requires_human_review=False,
            )
        return ComparisonResult(
            status=ComparisonStatus.INCONCLUSIVE,
            comparison_type=ComparisonType.EQUATION,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            student_normalized=s_norm,
            expected_normalized=e_norm,
            message="Both equations are contradictory constant statements; requires teacher review.",
            requires_human_review=True,
        )

    try:
        p_student = sp.Poly(s_residual, *all_vars, domain="EX")
        p_expected = sp.Poly(e_residual, *all_vars, domain="EX")
    except Exception:
        return ComparisonResult(
            status=ComparisonStatus.INCONCLUSIVE,
            comparison_type=ComparisonType.EQUATION,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            student_normalized=s_norm,
            expected_normalized=e_norm,
            message="Equation is not a supported polynomial equation; requires teacher review.",
            requires_human_review=True,
        )

    if p_student.is_zero or p_expected.is_zero:
        if p_student.is_zero and p_expected.is_zero:
            return ComparisonResult(
                status=ComparisonStatus.EQUIVALENT,
                comparison_type=ComparisonType.EQUATION,
                is_equivalent=True,
                student_input=student_input,
                expected_input=expected_input,
                student_normalized=s_norm,
                expected_normalized=e_norm,
                message="Both equations are equivalent algebraic identities.",
                requires_human_review=False,
            )
        return ComparisonResult(
            status=ComparisonStatus.NOT_EQUIVALENT,
            comparison_type=ComparisonType.EQUATION,
            is_equivalent=False,
            student_input=student_input,
            expected_input=expected_input,
            student_normalized=s_norm,
            expected_normalized=e_norm,
            message="One equation is an identity while the other imposes a constraint.",
            requires_human_review=False,
        )

    # Check equivalence up to non-zero constant scaling: p_s * LC(p_e) - p_e * LC(p_s) == 0
    scaled_diff = sp.simplify(
        sp.expand(p_student.as_expr() * p_expected.LC() - p_expected.as_expr() * p_student.LC())
    )
    if scaled_diff == 0:
        return ComparisonResult(
            status=ComparisonStatus.EQUIVALENT,
            comparison_type=ComparisonType.EQUATION,
            is_equivalent=True,
            student_input=student_input,
            expected_input=expected_input,
            student_normalized=s_norm,
            expected_normalized=e_norm,
            message="Equations are algebraically equivalent.",
            requires_human_review=False,
        )

    # Check for repeated-root multiplicity differences (e.g. (x - 1)^2 = 0 vs x - 1 = 0)
    # Only flag inconclusive if square-free parts are proportional; otherwise definitively not equivalent.
    try:
        sqf_s = sp.Poly(sp.sqf_part(s_residual), *all_vars, domain="EX")
        sqf_e = sp.Poly(sp.sqf_part(e_residual), *all_vars, domain="EX")
        if not sqf_s.is_zero and not sqf_e.is_zero:
            sqf_diff = sp.simplify(
                sp.expand(sqf_s.as_expr() * sqf_e.LC() - sqf_e.as_expr() * sqf_s.LC())
            )
            if sqf_diff == 0:
                return ComparisonResult(
                    status=ComparisonStatus.INCONCLUSIVE,
                    comparison_type=ComparisonType.EQUATION,
                    is_equivalent=None,
                    student_input=student_input,
                    expected_input=expected_input,
                    student_normalized=s_norm,
                    expected_normalized=e_norm,
                    message=(
                        "Equations share the same roots but differ in algebraic multiplicity; "
                        "requires teacher review."
                    ),
                    requires_human_review=True,
                )
    except Exception:
        pass

    return ComparisonResult(
        status=ComparisonStatus.NOT_EQUIVALENT,
        comparison_type=ComparisonType.EQUATION,
        is_equivalent=False,
        student_input=student_input,
        expected_input=expected_input,
        student_normalized=s_norm,
        expected_normalized=e_norm,
        message="Equations are not algebraically equivalent.",
        requires_human_review=False,
    )


def compare_answers(student_input: str, expected_input: str) -> ComparisonResult:
    """Compare a student answer against an expected answer (auto-detecting expression vs equation)."""
    if not isinstance(student_input, str) or not isinstance(expected_input, str):
        return ComparisonResult(
            status=ComparisonStatus.INVALID_INPUT,
            comparison_type=ComparisonType.UNKNOWN,
            is_equivalent=None,
            student_input=str(student_input) if student_input is not None else "",
            expected_input=str(expected_input) if expected_input is not None else "",
            message="Both student and expected inputs must be strings.",
            requires_human_review=False,
        )

    if _has_inequality(student_input) or _has_inequality(expected_input):
        return ComparisonResult(
            status=ComparisonStatus.UNSUPPORTED_NOTATION,
            comparison_type=ComparisonType.UNKNOWN,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            message="Inequalities are not supported for equivalence checking.",
            requires_human_review=True,
        )

    s_has_eq = "=" in student_input
    e_has_eq = "=" in expected_input

    if s_has_eq and e_has_eq:
        return compare_equations(student_input, expected_input)
    if not s_has_eq and not e_has_eq:
        return compare_expressions(student_input, expected_input)

    # Check if the input with '=' is actually malformed (e.g. multiple '=' or empty side)
    if student_input.count("=") > 1 or expected_input.count("=") > 1:
        return ComparisonResult(
            status=ComparisonStatus.INVALID_INPUT,
            comparison_type=ComparisonType.UNKNOWN,
            is_equivalent=None,
            student_input=student_input,
            expected_input=expected_input,
            message="Malformed equation: multiple '=' separators detected.",
            requires_human_review=False,
        )

    # Validate the non-equation side so injection/malformed inputs are rejected explicitly
    expr_side, expr_label = (
        (student_input, "Student answer")
        if not s_has_eq
        else (expected_input, "Expected answer")
    )
    parsed_expr_side = parse_expression(expr_side)
    if not parsed_expr_side.is_valid:
        return _map_parse_failure(
            parsed_expr_side,
            expr_label,
            student_input,
            expected_input,
            ComparisonType.UNKNOWN,
        )

    return ComparisonResult(
        status=ComparisonStatus.INCONCLUSIVE,
        comparison_type=ComparisonType.UNKNOWN,
        is_equivalent=None,
        student_input=student_input,
        expected_input=expected_input,
        message=(
            "Cannot automatically compare an equation against a standalone expression; "
            "requires teacher review."
        ),
        requires_human_review=True,
    )
