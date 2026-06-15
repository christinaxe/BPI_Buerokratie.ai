"""Safe evaluator for rule-file ``applies_when`` conditions.

A condition is a tiny boolean expression over the applicant *profile*, e.g.::

    age_at_enrollment < 30
    age_at_enrollment >= 30 and prior_eu_statutory_insurance == true
    funding_source in [savings, partial_scholarship]

It must stay **data, not code**: the rules colleague writes these in YAML and
they are evaluated deterministically. We therefore do NOT use ``eval``. Instead
we parse with :mod:`ast` and walk a strict whitelist of node types. Anything
outside the whitelist (calls, attribute access, comprehensions, ...) raises.

Value resolution:

* A bare identifier listed in ``attributes`` (the declared profile schema) is an
  **attribute reference**: it resolves to the profile value, or to *missing* if
  the profile has not answered it.
* ``true`` / ``false`` resolve to booleans; ``none`` / ``null`` to ``None``.
* Any other bare identifier is an **enum literal** (a string token), so
  ``funding_source in [savings, parental]`` compares against ``"savings"`` and
  ``"parental"``.
* Quoted strings and numbers are literals as written.

A comparison involving a *missing* attribute evaluates to ``False`` — an
unanswered question means "this requirement is not (yet) triggered". When
``attributes`` is not supplied, every bare identifier is resolved from the
profile if present and otherwise treated as a literal token (convenient for
unit tests; the engine always passes ``attributes``).

Convention: attribute on the left of a comparison, literal(s) on the right.
"""
from __future__ import annotations

import ast
from typing import Any, Mapping, Optional

_BOOL_WORDS = {"true": True, "false": False}
_NONE_WORDS = {"none": None, "null": None}

_MISSING = object()  # a declared attribute the profile has not answered


class ConditionError(ValueError):
    """Raised when an ``applies_when`` expression is malformed or unsafe."""


def evaluate(
    expr: str,
    profile: Mapping[str, Any],
    *,
    attributes: Optional[set[str]] = None,
) -> bool:
    """Evaluate ``expr`` against ``profile`` and return a bool.

    ``attributes`` is the set of declared profile-schema attribute ids. When
    given, only those identifiers are treated as attribute references (and an
    absent one counts as *missing* -> comparison is ``False``); all other bare
    identifiers are enum string literals.
    """
    if not isinstance(expr, str) or not expr.strip():
        raise ConditionError("condition must be a non-empty string")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ConditionError(f"could not parse condition {expr!r}: {e}") from e
    return bool(_eval_node(tree.body, profile, attributes))


def referenced_attributes(expr: str, attributes: set[str]) -> set[str]:
    """Return the declared attributes a condition reads (for the hybrid logic)."""
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ConditionError(f"could not parse condition {expr!r}: {e}") from e
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id in attributes}


# --- internal AST walk -------------------------------------------------------

_CMP_OPS = {
    ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b,
    ast.Gt: lambda a, b: a > b,
    ast.GtE: lambda a, b: a >= b,
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
}


def _eval_node(node: ast.AST, profile: Mapping[str, Any], attrs: Optional[set[str]]) -> Any:
    if isinstance(node, ast.BoolOp):
        values = [_eval_node(v, profile, attrs) for v in node.values]
        if isinstance(node.op, ast.And):
            return all(bool(v) for v in values)
        if isinstance(node.op, ast.Or):
            return any(bool(v) for v in values)
        raise ConditionError(f"unsupported boolean operator {type(node.op).__name__}")

    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not bool(_eval_node(node.operand, profile, attrs))

    if isinstance(node, ast.Compare):
        return _eval_compare(node, profile, attrs)

    if isinstance(node, (ast.Name, ast.Constant, ast.List)):
        val = _eval_operand(node, profile, attrs)
        return False if val is _MISSING else val

    raise ConditionError(f"unsupported expression element: {type(node).__name__}")


def _eval_compare(node: ast.Compare, profile: Mapping[str, Any], attrs: Optional[set[str]]) -> bool:
    left = _eval_operand(node.left, profile, attrs)
    for op, comparator in zip(node.ops, node.comparators):
        right = _eval_operand(comparator, profile, attrs)
        if left is _MISSING or right is _MISSING:
            return False
        if isinstance(op, ast.In):
            if not isinstance(right, (list, tuple, set)):
                raise ConditionError("'in' requires a list on the right-hand side")
            ok = left in right
        elif isinstance(op, ast.NotIn):
            if not isinstance(right, (list, tuple, set)):
                raise ConditionError("'not in' requires a list on the right-hand side")
            ok = left not in right
        else:
            fn = _CMP_OPS.get(type(op))
            if fn is None:
                raise ConditionError(f"unsupported comparison {type(op).__name__}")
            try:
                ok = fn(left, right)
            except TypeError as e:
                raise ConditionError(f"cannot compare {left!r} and {right!r}: {e}") from e
        if not ok:
            return False
        left = right  # chained comparisons (a < b < c)
    return True


def _eval_operand(node: ast.AST, profile: Mapping[str, Any], attrs: Optional[set[str]]) -> Any:
    if isinstance(node, ast.List):
        return [_eval_operand(e, profile, attrs) for e in node.elts]
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        ident = node.id
        low = ident.lower()
        if low in _BOOL_WORDS:
            return _BOOL_WORDS[low]
        if low in _NONE_WORDS:
            return _NONE_WORDS[low]
        if attrs is None:
            # test/standalone mode: profile value if present, else literal token
            return profile[ident] if ident in profile else ident
        if ident in attrs:
            return profile.get(ident, _MISSING)
        return ident  # enum literal token
    raise ConditionError(f"unsupported operand: {type(node).__name__}")
