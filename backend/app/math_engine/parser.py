"""Safe, deterministic AST-to-SymPy mathematical expression parser.

Security guarantees:
- Never calls eval(), exec(), sympy.sympify(), or sympy.parse_expr().
- Parses syntax only via ast.parse(..., mode="eval") and constructs SymPy objects
  exclusively from an explicit allowlist of AST nodes, variables, and functions.
- Enforces expression length, AST node count, nesting depth, integer digit, and
  exponent limits to prevent resource exhaustion.
"""

import ast
from typing import Callable

import sympy as sp

from app.math_engine.models import ExpressionParseResult, ParsedExpression, ParseStatus
from app.math_engine.normalizer import (
    ALLOWED_FUNCTION_NAMES,
    ALLOWED_VARIABLES,
    normalize_expression,
)

MAX_EXPRESSION_LENGTH = 256
MAX_AST_NODES = 100
MAX_AST_DEPTH = 20
MAX_INTEGER_DIGITS = 18
MAX_EXPONENT_ABS = 100

_ALLOWED_FUNCTIONS: dict[str, Callable[[sp.Expr], sp.Expr]] = {
    "sqrt": sp.sqrt,
    "abs": sp.Abs,
}

# Verify function registry stays aligned with normalizer allowlist
assert frozenset(_ALLOWED_FUNCTIONS.keys()) == ALLOWED_FUNCTION_NAMES


class _ParseFailure(Exception):
    """Internal control-flow exception carrying a structured ParseStatus and safe message."""

    def __init__(self, status: ParseStatus, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _check_ast_limits(tree: ast.AST) -> None:
    """Enforce node count and nesting depth bounds before building SymPy objects."""
    node_count = 0

    def _walk(node: ast.AST, depth: int) -> None:
        nonlocal node_count
        node_count += 1
        if node_count > MAX_AST_NODES:
            raise _ParseFailure(
                ParseStatus.LIMIT_EXCEEDED,
                f"Expression exceeds maximum complexity limit of {MAX_AST_NODES} nodes.",
            )
        if depth > MAX_AST_DEPTH:
            raise _ParseFailure(
                ParseStatus.LIMIT_EXCEEDED,
                f"Expression exceeds maximum nesting depth of {MAX_AST_DEPTH}.",
            )
        for child in ast.iter_child_nodes(node):
            _walk(child, depth + 1)

    _walk(tree, 0)


def _ast_to_sympy(node: ast.AST) -> sp.Expr:
    """Recursively convert an allowlisted Python AST node into a SymPy expression."""
    if isinstance(node, ast.Expression):
        return _ast_to_sympy(node.body)

    if isinstance(node, ast.Constant):
        value = node.value
        # Reject booleans explicitly because bool is a subclass of int in Python
        if isinstance(value, bool):
            raise _ParseFailure(
                ParseStatus.UNSUPPORTED_NOTATION,
                "Boolean literals are not supported in mathematical expressions.",
            )
        if isinstance(value, int):
            if len(str(abs(value))) > MAX_INTEGER_DIGITS:
                raise _ParseFailure(
                    ParseStatus.LIMIT_EXCEEDED,
                    f"Integer literal exceeds maximum of {MAX_INTEGER_DIGITS} digits.",
                )
            return sp.Integer(value)
        if isinstance(value, float):
            return sp.Rational(str(value))
        raise _ParseFailure(
            ParseStatus.UNSUPPORTED_NOTATION,
            "Only numeric constants are supported in mathematical expressions.",
        )

    if isinstance(node, ast.Name):
        if node.id in ALLOWED_VARIABLES:
            return sp.Symbol(node.id)
        raise _ParseFailure(
            ParseStatus.UNSUPPORTED_NOTATION,
            f"Unsupported identifier '{node.id}'.",
        )

    if isinstance(node, ast.UnaryOp):
        operand = _ast_to_sympy(node.operand)
        if isinstance(node.op, ast.UAdd):
            return operand
        if isinstance(node.op, ast.USub):
            return -operand
        raise _ParseFailure(
            ParseStatus.UNSUPPORTED_NOTATION,
            "Unsupported unary operator.",
        )

    if isinstance(node, ast.BinOp):
        left = _ast_to_sympy(node.left)
        right = _ast_to_sympy(node.right)

        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if right == 0:
                raise _ParseFailure(
                    ParseStatus.INVALID_SYNTAX,
                    "Division by zero is undefined.",
                )
            return left / right
        if isinstance(node.op, ast.Pow):
            if right.is_number and abs(right) > MAX_EXPONENT_ABS:
                raise _ParseFailure(
                    ParseStatus.LIMIT_EXCEEDED,
                    f"Exponent magnitude exceeds safety limit of {MAX_EXPONENT_ABS}.",
                )
            return sp.Pow(left, right)

        raise _ParseFailure(
            ParseStatus.UNSUPPORTED_NOTATION,
            "Unsupported binary operator.",
        )

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise _ParseFailure(
                ParseStatus.UNSUPPORTED_NOTATION,
                "Attribute or dynamic function calls are not permitted.",
            )
        func_name = node.func.id
        if func_name not in _ALLOWED_FUNCTIONS:
            raise _ParseFailure(
                ParseStatus.UNSUPPORTED_NOTATION,
                f"Unsupported function call '{func_name}'.",
            )
        if node.keywords:
            raise _ParseFailure(
                ParseStatus.UNSUPPORTED_NOTATION,
                "Keyword arguments are not supported in mathematical functions.",
            )
        if len(node.args) != 1:
            raise _ParseFailure(
                ParseStatus.INVALID_SYNTAX,
                f"Function '{func_name}' requires exactly 1 argument.",
            )
        arg_expr = _ast_to_sympy(node.args[0])
        return _ALLOWED_FUNCTIONS[func_name](arg_expr)

    raise _ParseFailure(
        ParseStatus.UNSUPPORTED_NOTATION,
        "Unsupported mathematical or Python syntax.",
    )


def _failure(
    raw_input: str,
    status: ParseStatus,
    message: str,
    normalized: str | None = None,
) -> ParsedExpression:
    return ParsedExpression(
        result=ExpressionParseResult(
            status=status,
            raw_input=raw_input,
            normalized_expression=normalized,
            error_message=message,
        ),
        sympy_expr=None,
    )


def parse_expression(raw: str) -> ParsedExpression:
    """Normalize and safely parse a mathematical expression into a SymPy Expr."""
    if not isinstance(raw, str):
        return _failure(
            raw_input="",
            status=ParseStatus.INVALID_SYNTAX,
            message="Expression input must be a string.",
        )

    if len(raw) > MAX_EXPRESSION_LENGTH:
        return _failure(
            raw_input=raw[:MAX_EXPRESSION_LENGTH],
            status=ParseStatus.LIMIT_EXCEEDED,
            message=f"Expression exceeds maximum length of {MAX_EXPRESSION_LENGTH} characters.",
        )

    normalized = normalize_expression(raw)
    if not normalized:
        return _failure(
            raw_input=raw,
            status=ParseStatus.EMPTY_INPUT,
            message="Expression input is empty.",
        )

    if len(normalized) > MAX_EXPRESSION_LENGTH:
        return _failure(
            raw_input=raw,
            status=ParseStatus.LIMIT_EXCEEDED,
            message=f"Normalized expression exceeds maximum length of {MAX_EXPRESSION_LENGTH} characters.",
        )

    if "=" in normalized:
        return _failure(
            raw_input=raw,
            status=ParseStatus.UNSUPPORTED_NOTATION,
            message="Equations and comparisons ('=') are not supported by the expression parser.",
            normalized=normalized,
        )

    paren_depth = 0
    for ch in normalized:
        if ch == "(":
            paren_depth += 1
            if paren_depth > MAX_AST_DEPTH:
                return _failure(
                    raw_input=raw,
                    status=ParseStatus.LIMIT_EXCEEDED,
                    message=f"Expression exceeds maximum nesting depth of {MAX_AST_DEPTH}.",
                    normalized=normalized,
                )
        elif ch == ")":
            paren_depth = max(0, paren_depth - 1)

    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError:
        return _failure(
            raw_input=raw,
            status=ParseStatus.INVALID_SYNTAX,
            message="Invalid mathematical syntax.",
            normalized=normalized,
        )

    try:
        _check_ast_limits(tree)
        sympy_expr = _ast_to_sympy(tree)
    except _ParseFailure as exc:
        return _failure(
            raw_input=raw,
            status=exc.status,
            message=exc.message,
            normalized=normalized,
        )

    variables = sorted(str(sym) for sym in sympy_expr.free_symbols)
    return ParsedExpression(
        result=ExpressionParseResult(
            status=ParseStatus.SUCCESS,
            raw_input=raw,
            normalized_expression=normalized,
            canonical_expression=str(sympy_expr),
            variables=variables,
        ),
        sympy_expr=sympy_expr,
    )
