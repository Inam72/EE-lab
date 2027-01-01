"""Safe deterministic AST expression evaluator with SI units, complex numbers, and tolerances.

Never invokes eval() or exec(). Never accesses the network or filesystem.
"""
from __future__ import annotations

import ast
import cmath
import math
import re
from typing import Any, Callable, Final, Mapping

from .tolerance import parse_quantity_with_tolerance
from .units import (
    DIM_DIMENSIONLESS,
    DIM_FREQUENCY,
    DIM_TIME,
    DimensionError,
    Value,
    format_engineering,
    parse_unit,
)

class DomainError(ValueError):
    """Raised when an input value falls outside the mathematical or physical domain."""


_NUM_UNIT_RE: Final[re.Pattern[str]] = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"(\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
    r"([A-Za-zΩµμ][A-Za-zΩµμ0-9/^]*)?"
    r"(?:\s*(?:±|\+/-|\+-)\s*[0-9]+(?:\.[0-9]+)?%?)?"
)

_CONSTANTS: Final[dict[str, Value]] = {
    "pi": Value(math.pi, DIM_DIMENSIONLESS),
    "e": Value(math.e, DIM_DIMENSIONLESS),
    "j": Value(1j, DIM_DIMENSIONLESS),
    "i": Value(1j, DIM_DIMENSIONLESS),
    "k_B": Value(1.380649e-23, DIM_DIMENSIONLESS),  # scalar convenience; typed constants live in constants/
}


def _fn_sqrt(x: Value) -> Value:
    if isinstance(x.value, complex):
        return Value(cmath.sqrt(x.value), DIM_DIMENSIONLESS if x.dim == DIM_DIMENSIONLESS else (x ** 0.5).dim)
    if x.value < 0.0:
        raise DomainError(f"sqrt() domain error for negative value {x.value}")
    return x ** 0.5


def _fn_log(x: Value) -> Value:
    if x.dim != DIM_DIMENSIONLESS:
        raise DimensionError("log() requires a dimensionless argument")
    if isinstance(x.value, complex):
        return Value(cmath.log(x.value), DIM_DIMENSIONLESS)
    if x.value <= 0.0:
        raise DomainError(f"log() domain error for non-positive value {x.value}")
    return Value(math.log(x.value), DIM_DIMENSIONLESS)


def _fn_log10(x: Value) -> Value:
    if x.dim != DIM_DIMENSIONLESS:
        raise DimensionError("log10() requires a dimensionless argument")
    if isinstance(x.value, complex):
        return Value(cmath.log10(x.value), DIM_DIMENSIONLESS)
    if x.value <= 0.0:
        raise DomainError(f"log10() domain error for non-positive value {x.value}")
    return Value(math.log10(x.value), DIM_DIMENSIONLESS)


def _fn_exp(x: Value) -> Value:
    if x.dim != DIM_DIMENSIONLESS:
        raise DimensionError("exp() requires a dimensionless argument")
    if isinstance(x.value, complex):
        return Value(cmath.exp(x.value), DIM_DIMENSIONLESS)
    if x.value > 709.0:
        raise DomainError(f"exp() overflow for value {x.value}")
    return Value(math.exp(x.value), DIM_DIMENSIONLESS)


def _fn_trig(fn: Callable[[float], float], name: str, require_unit_interval: bool = False) -> Callable[[Value], Value]:
    def _inner(x: Value) -> Value:
        if x.dim != DIM_DIMENSIONLESS:
            raise DimensionError(f"{name}() requires a dimensionless argument")
        v = x.nominal
        if require_unit_interval and not (-1.0 <= v <= 1.0):
            raise DomainError(f"{name}() domain error for {v}; expected [-1, 1]")
        return Value(fn(v), DIM_DIMENSIONLESS)
    return _inner


def _fn_atan2(y: Value, x: Value) -> Value:
    if y.dim != x.dim:
        raise DimensionError("atan2() arguments must share the same dimension")
    return Value(math.atan2(y.nominal, x.nominal), DIM_DIMENSIONLESS)


def _fn_abs(x: Value) -> Value:
    return Value(abs(x.value), x.dim)


def _fn_phase_deg(x: Value) -> Value:
    return Value(x.phase_deg(), DIM_DIMENSIONLESS)


def _fn_phase_rad(x: Value) -> Value:
    return Value(cmath.phase(x.value), DIM_DIMENSIONLESS)


def _fn_real(x: Value) -> Value:
    v = x.value.real if isinstance(x.value, complex) else x.value
    return Value(v, x.dim)


def _fn_imag(x: Value) -> Value:
    v = x.value.imag if isinstance(x.value, complex) else 0.0
    return Value(v, x.dim)


def _fn_db(x: Value) -> Value:
    mag = abs(x.value)
    if mag <= 0.0:
        raise DomainError("db() requires strictly positive magnitude")
    return Value(20.0 * math.log10(mag), DIM_DIMENSIONLESS)


def _fn_db_pow(x: Value) -> Value:
    mag = abs(x.value)
    if mag <= 0.0:
        raise DomainError("db_pow() requires strictly positive magnitude")
    return Value(10.0 * math.log10(mag), DIM_DIMENSIONLESS)


def _fn_par(*args: Value) -> Value:
    if len(args) < 2:
        raise ValueError("par() requires at least 2 arguments")
    ref_dim = args[0].dim
    for arg in args[1:]:
        if arg.dim != ref_dim:
            raise DimensionError("par() arguments must share the same dimension")
    inv_sum: Value = Value(0.0, DIM_DIMENSIONLESS) / Value(1.0, ref_dim)
    for arg in args:
        if arg.value == 0:
            raise DomainError("par() received zero impedance/resistance")
        inv_sum = inv_sum + (Value(1.0, DIM_DIMENSIONLESS) / arg)
    return Value(1.0, DIM_DIMENSIONLESS) / inv_sum


def _fn_min(*args: Value) -> Value:
    if not args:
        raise ValueError("min() requires at least 1 argument")
    ref_dim = args[0].dim
    for a in args[1:]:
        if a.dim != ref_dim:
            raise DimensionError("min() arguments must share the same dimension")
    return Value(min(a.nominal for a in args), ref_dim)


def _fn_max(*args: Value) -> Value:
    if not args:
        raise ValueError("max() requires at least 1 argument")
    ref_dim = args[0].dim
    for a in args[1:]:
        if a.dim != ref_dim:
            raise DimensionError("max() arguments must share the same dimension")
    return Value(max(a.nominal for a in args), ref_dim)


_FUNCTIONS: Final[dict[str, Callable[..., Value]]] = {
    "sqrt": _fn_sqrt,
    "log": _fn_log,
    "ln": _fn_log,
    "log10": _fn_log10,
    "exp": _fn_exp,
    "sin": _fn_trig(math.sin, "sin"),
    "cos": _fn_trig(math.cos, "cos"),
    "tan": _fn_trig(math.tan, "tan"),
    "asin": _fn_trig(math.asin, "asin", require_unit_interval=True),
    "acos": _fn_trig(math.acos, "acos", require_unit_interval=True),
    "atan": _fn_trig(math.atan, "atan"),
    "atan2": _fn_atan2,
    "sinh": _fn_trig(math.sinh, "sinh"),
    "cosh": _fn_trig(math.cosh, "cosh"),
    "tanh": _fn_trig(math.tanh, "tanh"),
    "abs": _fn_abs,
    "mag": _fn_abs,
    "phase": _fn_phase_deg,
    "phase_deg": _fn_phase_deg,
    "phase_rad": _fn_phase_rad,
    "real": _fn_real,
    "imag": _fn_imag,
    "db": _fn_db,
    "db_pow": _fn_db_pow,
    "par": _fn_par,
    "min": _fn_min,
    "max": _fn_max,
}


def _preprocess_literals(expr: str) -> tuple[str, dict[str, Value]]:
    """Replace engineering/unit/tolerance literals with deterministic AST symbols."""
    literals: dict[str, Value] = {}

    def _replace(match: re.Match[str]) -> str:
        raw = match.group(0)
        # Keep plain integers/floats untouched for cleaner exponents/AST
        if re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", raw):
            return raw
        unit_part = match.group(2) or ""
        # Handle imaginary literal suffix like "2j"
        if unit_part == "j" and "±" not in raw and "+/-" not in raw and "+-" not in raw:
            return raw
        # Check if it's a valid unit/tolerance literal
        parsed: Value
        try:
            parsed = parse_quantity_with_tolerance(raw)
        except ValueError as exc:
            # Handle numeric + trailing "%" cleanly
            if unit_part == "%":
                parsed = parse_quantity_with_tolerance(raw)
            else:
                raise ValueError(f"Invalid literal {raw!r} in expression {expr!r}") from exc
        sym = f"__lit_{len(literals)}__"
        literals[sym] = parsed
        return sym

    # Also support bare numeric followed by '%' (not matched by [A-Za-zΩµμ])
    normalized = re.sub(
        r"(?<![A-Za-z0-9_])(\d+(?:\.\d*)?|\.\d+)\s*(?:±|\+/-|\+-)\s*([0-9]+(?:\.[0-9]+)?%?)",
        lambda m: f"{m.group(0)}",
        expr,
    )
    out = _NUM_UNIT_RE.sub(_replace, normalized)
    return out, literals


def _eval_node(node: ast.AST, env: Mapping[str, Value]) -> Value:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, env)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float, complex)) and not isinstance(node.value, bool):
            return Value(node.value, DIM_DIMENSIONLESS)
        raise ValueError(f"Unsupported constant type: {type(node.value).__name__}")
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        if node.id in _CONSTANTS:
            return _CONSTANTS[node.id]
        raise ValueError(f"Unknown symbol: {node.id!r}")
    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return operand
        if isinstance(node.op, ast.USub):
            return -operand
        raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, env)
        right = _eval_node(node.right, env)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            try:
                return left / right
            except ZeroDivisionError as exc:
                raise DomainError("Division by zero") from exc
        if isinstance(node.op, ast.Pow):
            if right.dim != DIM_DIMENSIONLESS:
                raise DimensionError("Exponent must be dimensionless")
            exp = right.nominal
            if left.value == 0 and exp < 0:
                raise DomainError("Zero raised to negative power")
            return left ** exp
        raise ValueError(f"Unsupported binary operator: {type(node.op).__name__}")
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCTIONS:
            raise ValueError(f"Unsupported function call in expression")
        if node.keywords:
            raise ValueError("Keyword arguments are not supported in expressions")
        args = [_eval_node(arg, env) for arg in node.args]
        return _FUNCTIONS[node.func.id](*args)
    raise ValueError(f"Disallowed expression construct: {type(node).__name__}")


def coerce_value(raw: Value | float | int | complex | str, unit: str = "") -> Value:
    """Convert a Python number, string literal, or Value into a typed Value."""
    if isinstance(raw, Value):
        return raw
    if isinstance(raw, str):
        return parse_quantity_with_tolerance(raw)
    if isinstance(raw, (int, float, complex)) and not isinstance(raw, bool):
        if unit:
            scale, dim = parse_unit(unit)
            return Value(raw * scale, dim)
        return Value(raw, DIM_DIMENSIONLESS)
    raise TypeError(f"Cannot coerce {type(raw).__name__} to Value")


def evaluate(
    expr: str,
    variables: Mapping[str, Value | float | int | complex | str] | None = None,
) -> Value:
    """Safely evaluate a deterministic engineering expression into a typed Value."""
    if not isinstance(expr, str) or not expr.strip():
        raise ValueError("Expression must be a non-empty string")
    processed, literals = _preprocess_literals(expr)
    try:
        tree = ast.parse(processed, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Syntax error in expression {expr!r}: {exc.msg}") from exc

    env: dict[str, Value] = dict(literals)
    if variables:
        for key, val in variables.items():
            env[key] = coerce_value(val)
    return _eval_node(tree, env)


def evaluate_rc(r_spec: str, c_spec: str) -> dict[str, Any]:
    """Fast deterministic RC calculator for command palette use (p50 <= 5ms, p99 <= 50ms)."""
    r_val = parse_quantity_with_tolerance(r_spec)
    c_val = parse_quantity_with_tolerance(c_spec)
    # If caller omitted unit suffix (e.g. "10k" "100n"), assign R/C dimensions
    r_si = Value(r_val.value, parse_unit("Ω")[1], r_val.tolerance) if r_val.dim == DIM_DIMENSIONLESS else r_val
    c_si = Value(c_val.value, parse_unit("F")[1], c_val.tolerance) if c_val.dim == DIM_DIMENSIONLESS else c_val
    tau = r_si * c_si
    if tau.dim != DIM_TIME:
        raise DimensionError(f"Expected R*C to have time dimension, got {tau.dim}")
    fc = Value(1.0, DIM_DIMENSIONLESS) / (Value(2.0 * math.pi, DIM_DIMENSIONLESS) * tau)
    if fc.dim != DIM_FREQUENCY:
        raise DimensionError(f"Expected cutoff frequency dimension, got {fc.dim}")
    return {
        "tau_s": tau.nominal,
        "fc_hz": fc.nominal,
        "tau_formatted": format_engineering(tau.nominal, "s", sig_figs=3),
        "fc_formatted": format_engineering(fc.nominal, "Hz", sig_figs=3),
        "tau_range": tau.tolerance,
        "fc_range": fc.tolerance,
    }


__all__ = [
    "DomainError",
    "coerce_value",
    "evaluate",
    "evaluate_rc",
]
