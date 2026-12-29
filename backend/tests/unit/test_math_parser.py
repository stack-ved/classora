"""Unit tests for safe mathematical expression normalization and AST-to-SymPy parsing."""

import json
import sys
from pathlib import Path

import pytest
import sympy as sp

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.math_engine import (
    MAX_EXPRESSION_LENGTH,
    ExpressionParseResult,
    ParseStatus,
    normalize_expression,
    parse_expression,
)


def test_normalization_examples() -> None:
    """Verify whitespace, Unicode operators, carets, and safe implicit multiplication."""
    assert normalize_expression(" 2 + 3 ") == "2 + 3"
    assert normalize_expression("2   +   3") == "2 + 3"
    assert normalize_expression("2 × 3") == "2 * 3"
    assert normalize_expression("8 ÷ 2") == "8 / 2"
    assert normalize_expression("−5 + 3") == "-5 + 3"
    assert normalize_expression("x^2 + 2x") == "x**2 + 2*x"
    assert normalize_expression("3(x + 1)") == "3*(x + 1)"
    assert normalize_expression("(x + 1)(x - 1)") == "(x + 1)*(x - 1)"
    assert normalize_expression("x(x + 2)") == "x*(x + 2)"
    # Allowed functions must NOT be broken by implicit multiplication
    assert normalize_expression("sqrt(x + 1)") == "sqrt(x + 1)"
    assert normalize_expression("2sqrt(9)") == "2*sqrt(9)"


def test_basic_arithmetic_and_negative_numbers() -> None:
    """Verify integer arithmetic and negative numbers evaluate cleanly to SymPy values."""
    res_add = parse_expression(" 2 + 3 * 4 ")
    assert res_add.is_valid
    assert res_add.sympy_expr == sp.Integer(14)

    res_neg = parse_expression("−5 + 3")
    assert res_neg.is_valid
    assert res_neg.sympy_expr == sp.Integer(-2)

    res_unary = parse_expression("-(-4) + (+2)")
    assert res_unary.is_valid
    assert res_unary.sympy_expr == sp.Integer(6)


def test_variables_and_allowed_functions() -> None:
    """Verify allowlisted algebraic variables and safe functions (sqrt, abs)."""
    res = parse_expression("x^2 + 2x - 3y + 1")
    assert res.is_valid
    x, y = sp.symbols("x y")
    assert sp.simplify(res.sympy_expr - (x**2 + 2 * x - 3 * y + 1)) == 0
    assert res.result.variables == ["x", "y"]

    res_fn = parse_expression("sqrt(x^2) + abs(-3)")
    assert res_fn.is_valid
    assert res_fn.sympy_expr == sp.sqrt(x**2) + sp.Integer(3)


def test_fractions_and_decimals() -> None:
    """Verify exact rational parsing for fractions and decimal numbers."""
    frac = parse_expression("3/4 + 1/2")
    assert frac.is_valid
    assert frac.sympy_expr == sp.Rational(5, 4)

    dec = parse_expression("0.5 + 1.25")
    assert dec.is_valid
    assert dec.sympy_expr == sp.Rational(7, 4)

    # Decimal and fraction equivalence
    assert parse_expression("0.5").sympy_expr == parse_expression("1/2").sympy_expr


def test_exponents_and_parentheses() -> None:
    """Verify caret and double-star exponents as well as nested parentheses."""
    r1 = parse_expression("(x + 2)^2")
    r2 = parse_expression("(x + 2)**2")
    assert r1.is_valid and r2.is_valid
    assert sp.simplify(r1.sympy_expr - r2.sympy_expr) == 0

    nested = parse_expression("((2 + 3) * (4 - 1))^2")
    assert nested.is_valid
    assert nested.sympy_expr == sp.Integer(225)


def test_unicode_mathematical_operators() -> None:
    """Verify Unicode multiplication, division, and minus operators parse accurately."""
    r_mul = parse_expression("6 × 7")
    assert r_mul.is_valid
    assert r_mul.sympy_expr == sp.Integer(42)

    r_dot = parse_expression("3 ⋅ x + 4 · y")
    assert r_dot.is_valid
    x, y = sp.symbols("x y")
    assert sp.simplify(r_dot.sympy_expr - (3 * x + 4 * y)) == 0

    r_div = parse_expression("9 ÷ 3")
    assert r_div.is_valid
    assert r_div.sympy_expr == sp.Integer(3)


@pytest.mark.parametrize("empty_val", ["", "   ", "\t\n"])
def test_empty_expressions(empty_val: str) -> None:
    """Verify empty or whitespace-only inputs return EMPTY_INPUT."""
    parsed = parse_expression(empty_val)
    assert not parsed.is_valid
    assert parsed.status == ParseStatus.EMPTY_INPUT
    assert parsed.sympy_expr is None
    assert parsed.error_message is not None


@pytest.mark.parametrize(
    "bad_expr",
    [
        "2 +",
        "(x + 1",
        "x + 1)",
        "2 * * 3",
        "1 / 0",
        "sqrt()",
        "sqrt(x, y)",
    ],
)
def test_malformed_expressions(bad_expr: str) -> None:
    """Verify malformed syntax and division by zero return INVALID_SYNTAX cleanly."""
    parsed = parse_expression(bad_expr)
    assert not parsed.is_valid
    assert parsed.status == ParseStatus.INVALID_SYNTAX
    assert parsed.sympy_expr is None
    assert parsed.error_message is not None


@pytest.mark.parametrize(
    "unsupported_ident",
    [
        "foo + 1",
        "os + 2",
        "True + 1",
        "False",
        "None",
        "X + 1",
        "'abc'",
        "x = 2",
        "x == 2",
    ],
)
def test_unsupported_identifiers_and_literals(unsupported_ident: str) -> None:
    """Verify non-allowlisted identifiers, booleans, strings, and equations are rejected."""
    parsed = parse_expression(unsupported_ident)
    assert not parsed.is_valid
    assert parsed.status == ParseStatus.UNSUPPORTED_NOTATION
    assert parsed.sympy_expr is None


@pytest.mark.parametrize(
    "unsupported_call",
    [
        "sin(x)",
        "cos(0)",
        "log(10)",
        "print(1)",
        "open('file.txt')",
        "sqrt(x=4)",
    ],
)
def test_unsupported_function_calls(unsupported_call: str) -> None:
    """Verify non-allowlisted functions and keyword arguments are rejected."""
    parsed = parse_expression(unsupported_call)
    assert not parsed.is_valid
    assert parsed.status == ParseStatus.UNSUPPORTED_NOTATION
    assert parsed.sympy_expr is None


@pytest.mark.parametrize(
    "injection",
    [
        "__import__('os').system('echo hacked')",
        "eval('1 + 1')",
        "exec('import os')",
        "().__class__.__bases__[0].__subclasses__()",
        "(lambda x: x + 1)(2)",
        "[x for x in range(10)]",
        "{'a': 1}",
        "getattr(x, '__class__')",
    ],
)
def test_python_injection_attempts_rejected(injection: str) -> None:
    """Verify Python code-injection payloads are safely rejected without execution."""
    parsed = parse_expression(injection)
    assert not parsed.is_valid
    assert parsed.status in (ParseStatus.UNSUPPORTED_NOTATION, ParseStatus.INVALID_SYNTAX)
    assert parsed.sympy_expr is None


def test_safety_limits_enforced() -> None:
    """Verify length, nesting depth, exponent magnitude, and integer digit limits."""
    too_long = "1 + " * (MAX_EXPRESSION_LENGTH // 2) + "1"
    r_len = parse_expression(too_long)
    assert r_len.status == ParseStatus.LIMIT_EXCEEDED

    deep_nested = "(" * 25 + "x" + ")" * 25
    r_depth = parse_expression(deep_nested)
    assert r_depth.status == ParseStatus.LIMIT_EXCEEDED

    huge_exp = parse_expression("2^1000")
    assert huge_exp.status == ParseStatus.LIMIT_EXCEEDED

    huge_int = parse_expression("1" + "0" * 30)
    assert huge_int.status == ParseStatus.LIMIT_EXCEEDED


def test_equivalence_of_normalized_representations_and_json_serialization() -> None:
    """Verify equivalent input notations yield equivalent SymPy expressions and valid JSON."""
    pairs = [
        (" 2 × 3 ", "2 * 3"),
        ("8 ÷ 2", "8 / 2"),
        ("−5 + 3", "-5 + 3"),
        ("x^2 + 2x", "x**2 + 2*x"),
        ("(x + 1)(x - 1)", "(x + 1) * (x - 1)"),
        ("0.25x", "(1/4)*x"),
    ]
    for expr_a, expr_b in pairs:
        pa = parse_expression(expr_a)
        pb = parse_expression(expr_b)
        assert pa.is_valid and pb.is_valid
        assert sp.simplify(pa.sympy_expr - pb.sympy_expr) == 0

    # Verify JSON serialization of ExpressionParseResult
    parsed = parse_expression("x^2 + 2x")
    raw_json = parsed.result.model_dump_json()
    loaded = json.loads(raw_json)
    assert loaded["status"] == "success"
    assert loaded["normalized_expression"] == "x**2 + 2*x"
    assert loaded["variables"] == ["x"]
    assert loaded["error_message"] is None
    assert ExpressionParseResult.model_validate_json(raw_json) == parsed.result
