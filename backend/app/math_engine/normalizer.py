"""Deterministic normalization for mathematical expression strings."""

import re

ALLOWED_VARIABLES: frozenset[str] = frozenset(
    {"a", "b", "c", "k", "m", "n", "p", "q", "r", "t", "u", "v", "x", "y", "z"}
)
ALLOWED_FUNCTION_NAMES: frozenset[str] = frozenset({"sqrt", "abs"})

_UNICODE_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("\u2212", "-"),  # Unicode minus sign (−)
    ("\u2013", "-"),  # En dash (–)
    ("\u2014", "-"),  # Em dash (—)
    ("\u00d7", "*"),  # Multiplication sign (×)
    ("\u22c5", "*"),  # Dot operator (⋅)
    ("\u00b7", "*"),  # Middle dot (·)
    ("\u00f7", "/"),  # Division sign (÷)
)

_WHITESPACE_RE = re.compile(r"\s+")
# Common Unicode superscripts for grades 8-10 algebra (e.g., x² -> x**2, (x+1)³ -> (x+1)**3)
_SUPERSCRIPT_2_RE = re.compile(r"([0-9A-Za-z)])\u00b2")
_SUPERSCRIPT_3_RE = re.compile(r"([0-9A-Za-z)])\u00b3")
# Number immediately followed by identifier or opening parenthesis: 2x -> 2*x, 2(x+1) -> 2*(x+1)
_NUM_BEFORE_IDENT_OR_PAREN_RE = re.compile(r"(\d)(?=[A-Za-z(])")
# Closing parenthesis immediately followed by number, identifier, or opening parenthesis
_PAREN_BEFORE_TERM_RE = re.compile(r"\)(?=[0-9A-Za-z(])")
# Single-letter variable immediately followed by opening parenthesis (excluding allowed functions)
_VAR_BEFORE_PAREN_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z])\(")


def normalize_expression(raw: str) -> str:
    """Normalize whitespace, Unicode math operators, carets, and safe implicit multiplication.

    Does not guess on ambiguous notation or split multi-letter identifiers so that
    unsupported functions/identifiers are caught cleanly by the parser.
    """
    text = raw.strip()
    if not text:
        return ""

    for src, dst in _UNICODE_REPLACEMENTS:
        text = text.replace(src, dst)

    # Convert safe Unicode superscripts (² and ³) and caret exponentiation
    text = _SUPERSCRIPT_2_RE.sub(r"\1**2", text)
    text = _SUPERSCRIPT_3_RE.sub(r"\1**3", text)
    text = text.replace("^", "**")

    # Collapse repeated internal whitespace
    text = _WHITESPACE_RE.sub(" ", text)

    # Insert explicit multiplication only in unambiguous algebraic cases
    text = _NUM_BEFORE_IDENT_OR_PAREN_RE.sub(r"\1*", text)
    text = _PAREN_BEFORE_TERM_RE.sub(")*", text)

    def _replace_var_paren(match: re.Match[str]) -> str:
        ident = match.group(1)
        if ident in ALLOWED_VARIABLES:
            return f"{ident}*("
        return match.group(0)

    text = _VAR_BEFORE_PAREN_RE.sub(_replace_var_paren, text)
    return text
