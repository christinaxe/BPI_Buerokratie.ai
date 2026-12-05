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


def undetermined(
    expr: str,
    profile: Mapping[str, Any],
    *,
    attributes: set[str],
) -> set[str]:
    """Return the unanswered attributes that can still change ``expr``.

    Empty once the outcome is settled, even if some attributes are unanswered:
    in ``program_language == german and has_dsd_ii``, an English programme
    already makes the condition False, so nobody needs to be asked about DSD II.
    This drives "ask only what is needed"; :func:`evaluate` is unaffected.
    """
    if not isinstance(expr, str) or not expr.strip():
        raise ConditionError("condition must be a non-empty string")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ConditionError(f"could not parse condition {expr!r}: {e}") from e
    return _decide(tree.body, profile, attributes)[1]


def explain(
    expr: str,
    profile: Mapping[str, Any],
    *,
    attributes: Optional[set[str]] = None,
) -> str:
    """Render ``expr`` as a human-readable sentence, e.g. ``"age at
    enrollment is 24 (under 30)"``.

    Parses with the same ``ast.parse`` call and walks the same node
    whitelist as :func:`evaluate` (same four branches, same "else raise"),
    and every operand's *value* is resolved via the exact same
    ``_eval_operand`` evaluate() itself uses — so anything unsafe for
    evaluate() is unsafe for explain() too; this is a second rendering of
    the already-validated tree, not a second parser.
    """
    if not isinstance(expr, str) or not expr.strip():
        raise ConditionError("condition must be a non-empty string")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ConditionError(f"could not parse condition {expr!r}: {e}") from e
    return _explain_node(tree.body, profile, attributes)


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


def _decide(
    node: ast.AST, profile: Mapping[str, Any], attrs: set[str]
) -> tuple[Optional[bool], set[str]]:
    """Three-valued evaluation: (True/False, nothing) when settled, else
    (None, the unanswered attributes it depends on)."""
    if isinstance(node, ast.BoolOp):
        results = [_decide(v, profile, attrs) for v in node.values]
        settles = isinstance(node.op, ast.Or)  # one True ends "or", one False ends "and"
        if any(value is settles for value, _ in results):
            return settles, set()
        missing = set().union(*(m for _, m in results))
        return (None, missing) if missing else (not settles, set())

    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        value, missing = _decide(node.operand, profile, attrs)
        return (None if value is None else not value), missing

    missing = {
        n.id for n in ast.walk(node)
        if isinstance(n, ast.Name) and n.id in attrs and n.id not in profile
    }
    if missing:
        return None, missing
    return bool(_eval_node(node, profile, attrs)), set()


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


# --- internal AST walk (explain) --------------------------------------------
# Mirrors _eval_node / _eval_compare above exactly (same node whitelist, same
# dispatch order, same "else raise ConditionError"); the only new logic here
# is turning an already-validated node into a sentence. Operand *values* are
# always resolved via _eval_operand (never re-implemented), so an expression
# that is unsafe for evaluate() is equally unsafe for explain().

_CMP_PHRASES = {
    ast.Lt: "under",
    ast.LtE: "at most",
    ast.Gt: "over",
    ast.GtE: "at least",
    ast.Eq: "must equal",
    ast.NotEq: "must not equal",
}
# Every comparison evaluate() supports must have a phrase here (In/NotIn are
# handled separately in _op_clause) — catches a future new operator that
# forgot to teach explain() its wording, loudly, at import time.
assert set(_CMP_PHRASES) == set(_CMP_OPS)


def _explain_node(node: ast.AST, profile: Mapping[str, Any], attrs: Optional[set[str]]) -> str:
    if isinstance(node, ast.BoolOp):
        parts = [_explain_node(v, profile, attrs) for v in node.values]
        if isinstance(node.op, ast.And):
            return " and ".join(parts)
        if isinstance(node.op, ast.Or):
            return " or ".join(parts)
        raise ConditionError(f"unsupported boolean operator {type(node.op).__name__}")

    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return f"not ({_explain_node(node.operand, profile, attrs)})"

    if isinstance(node, ast.Compare):
        return _explain_compare(node, profile, attrs)

    if isinstance(node, (ast.Name, ast.Constant, ast.List)):
        # A bare operand used as a whole condition (unusual, but must mirror
        # _eval_node's whitelist so unsafe input is rejected identically).
        value = _display(_eval_operand(node, profile, attrs))
        label = _subject_label(node)
        return f"{label} is {value}" if label else value

    raise ConditionError(f"unsupported expression element: {type(node).__name__}")


def _explain_compare(node: ast.Compare, profile: Mapping[str, Any], attrs: Optional[set[str]]) -> str:
    # Convention (per this module's docstring): attribute on the left,
    # literal(s) on the right. Each pairwise step is rendered the same way,
    # which also covers chained comparisons (a < b < c) — no shipped rule
    # file uses those today, so this stays a simple, generic join rather
    # than special-casing a "between" phrasing nothing currently needs.
    operands = [node.left, *node.comparators]
    clauses = []
    for left_node, op, right_node in zip(operands, node.ops, operands[1:]):
        label = _subject_label(left_node) or _display(_eval_operand(left_node, profile, attrs))
        value = _display(_eval_operand(left_node, profile, attrs))
        clause = _op_clause(op, right_node, profile, attrs)
        clauses.append(f"{label} is {value} ({clause})")
    return " and ".join(clauses)


def _op_clause(op: ast.cmpop, right_node: ast.AST, profile: Mapping[str, Any], attrs: Optional[set[str]]) -> str:
    right_value = _eval_operand(right_node, profile, attrs)
    if isinstance(op, ast.In):
        if not isinstance(right_value, (list, tuple, set)):
            raise ConditionError("'in' requires a list on the right-hand side")
        return f"must be one of: {_display(right_value)}"
    if isinstance(op, ast.NotIn):
        if not isinstance(right_value, (list, tuple, set)):
            raise ConditionError("'not in' requires a list on the right-hand side")
        return f"must not be one of: {_display(right_value)}"
    phrase = _CMP_PHRASES.get(type(op))
    if phrase is None:
        raise ConditionError(f"unsupported comparison {type(op).__name__}")
    return f"{phrase} {_display(right_value)}"


def _subject_label(node: ast.AST) -> Optional[str]:
    """Human label for a bare identifier (attribute, enum token, or a
    true/false/none word) — e.g. "age_at_enrollment" -> "age at
    enrollment". None when the node isn't a Name (the documented
    convention puts the attribute on the left; a literal there is an
    unsupported authoring pattern, not something this renders specially)."""
    if isinstance(node, ast.Name):
        return node.id.replace("_", " ")
    return None


def _display(value: Any) -> str:
    """Render a resolved operand value (from _eval_operand) for display."""
    if value is _MISSING:
        return "(not yet answered)"
    if isinstance(value, (list, tuple, set)):
        return ", ".join(_display(v) for v in value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if value is None:
        return "not set"
    if isinstance(value, str):
        return value.replace("_", " ")
    return str(value)
