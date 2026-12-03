"""Deterministic verification for Data Generation mode.

The model proposes content; this module checks mathematics and structured visual
specifications without asking the language model to grade its own arithmetic.
"""
from __future__ import annotations

import ast
import math
import operator
from typing import Any

_BINOPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {name: getattr(math, name) for name in (
    "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "log", "log10",
    "exp", "fabs", "floor", "ceil", "degrees", "radians",
)}
_CONSTS = {"pi": math.pi, "e": math.e, "tau": math.tau}


def _safe_eval(node: ast.AST, variables: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body, variables)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in variables:
            return float(variables[node.id])
        if node.id in _CONSTS:
            return float(_CONSTS[node.id])
        raise ValueError(f"unknown variable: {node.id}")
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_safe_eval(node.operand, variables))
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        left = _safe_eval(node.left, variables)
        right = _safe_eval(node.right, variables)
        if type(node.op) is ast.Pow and abs(right) > 100:
            raise ValueError("exponent too large")
        return float(_BINOPS[type(node.op)](left, right))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        if node.keywords:
            raise ValueError("keyword arguments are not allowed")
        return float(_FUNCS[node.func.id](*[_safe_eval(a, variables) for a in node.args]))
    raise ValueError("unsupported expression")


def evaluate_expression(expression: str, variables: dict[str, Any] | None = None) -> float:
    if not isinstance(expression, str) or not expression.strip():
        raise ValueError("expression must be non-empty text")
    if len(expression) > 500:
        raise ValueError("expression too long")
    parsed = ast.parse(expression, mode="eval")
    values = {}
    for key, value in (variables or {}).items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"variable {key} is not numeric")
        values[str(key)] = float(value)
    result = _safe_eval(parsed, values)
    if not math.isfinite(result):
        raise ValueError("result is not finite")
    return result


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected numeric value")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("numeric value is not finite")
    return value


def verify_calculations(item: dict, template: dict) -> dict:
    """Verify declarative calculations defined by the active template.

    A calculation can use either:
      {"expression": "mass * acceleration", "variables": {"mass": "mass", ...},
       "output_field": "force"}
    or:
      {"expression_field": "calculation", "output_field": "answer"}
    """
    specs = template.get("calculations", [])
    if specs is None:
        specs = []
    if not isinstance(specs, list):
        return {"ok": False, "errors": ["calculations must be a list"], "checks": []}
    errors, checks = [], []
    for i, spec in enumerate(specs):
        if not isinstance(spec, dict):
            errors.append(f"calculation {i} must be an object")
            continue
        try:
            expression = spec.get("expression")
            if expression is None:
                field = str(spec.get("expression_field", "")).strip()
                expression = item.get(field)
            variables = {}
            mappings = spec.get("variables", {})
            if mappings:
                if not isinstance(mappings, dict):
                    raise ValueError("variables mapping must be an object")
                for variable, field in mappings.items():
                    variables[str(variable)] = item.get(str(field))
            actual = evaluate_expression(str(expression), variables)
            output_field = str(spec.get("output_field", "")).strip()
            if not output_field or output_field not in item:
                raise ValueError(f"missing output field: {output_field or '<unset>'}")
            expected = _number(item[output_field])
            tolerance = float(spec.get("tolerance", 1e-9))
            if tolerance < 0 or not math.isfinite(tolerance):
                raise ValueError("invalid tolerance")
            scale = max(1.0, abs(actual), abs(expected))
            passed = abs(actual - expected) <= tolerance * scale
            checks.append({"name": spec.get("name", f"calculation_{i+1}"), "expected": expected, "computed": actual, "tolerance": tolerance, "ok": passed})
            if not passed:
                errors.append(f"calculation {i}: {output_field}={expected} does not match computed {actual}")
        except Exception as exc:
            errors.append(f"calculation {i}: {type(exc).__name__}: {exc}")
    return {"ok": not errors, "errors": errors, "checks": checks}
