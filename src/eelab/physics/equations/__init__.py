"""TOML-backed cited equation library with forward, backward, domain, and unit validation."""
from __future__ import annotations

import pathlib
import tomllib
from dataclasses import dataclass
from typing import Any, Final, Mapping

from ..evaluator import DomainError, evaluate
from ..units import (
    DIM_CURRENT,
    DIM_DIMENSIONLESS,
    DIM_RESISTANCE,
    DIM_VOLTAGE,
    DimensionError,
    Value,
    dim_from_name,
    parse_unit,
)

EXPECTED_DOMAINS: Final[tuple[str, ...]] = (
    "dc",
    "ac",
    "filters",
    "opamps",
    "transistors",
    "diodes",
    "noise",
    "si",
    "em",
    "thermal",
    "power",
    "digital",
    "adc",
    "control",
)

_EQUATIONS_DIR = pathlib.Path(__file__).resolve().parent


@dataclass(frozen=True)
class VarSpec:
    """Metadata and domain/dimensional bounds for one equation variable."""

    name: str
    unit: str
    dim: str
    description: str
    min_val: float | None = None
    max_val: float | None = None
    strict_min: bool = False
    strict_max: bool = False


@dataclass(frozen=True)
class Equation:
    """One cited, testable engineering equation loaded from a domain TOML file."""

    id: str
    name: str
    domain: str
    formula: str
    source: str
    vars: dict[str, VarSpec]
    return_unit: str
    return_dim: str
    return_desc: str
    forward_expr: str
    inverse_var: str
    inverse_expr: str
    test_forward: dict[str, Any]
    test_backward: dict[str, Any]
    test_out_of_domain: dict[str, Any]
    test_bad_unit: dict[str, Any]
    assumptions: str = ""
    validity_range: str = ""
    verified: bool = False
    verified_at_commit: str = ""


def _parse_equation(raw: Mapping[str, Any], domain_default: str) -> Equation:
    eq_id = str(raw["id"])
    source = str(raw.get("source", "")).strip()
    if not source:
        raise ValueError(f"Equation {eq_id} is missing required citation 'source'")

    vars_map: dict[str, VarSpec] = {}
    for vname, vdata in raw["vars"].items():
        vars_map[vname] = VarSpec(
            name=vname,
            unit=str(vdata["unit"]),
            dim=str(vdata["dim"]),
            description=str(vdata.get("desc", "")),
            min_val=float(vdata["min"]) if "min" in vdata else None,
            max_val=float(vdata["max"]) if "max" in vdata else None,
            strict_min=bool(vdata.get("strict_min", False)),
            strict_max=bool(vdata.get("strict_max", False)),
        )

    ret = raw["returns"]
    return Equation(
        id=eq_id,
        name=str(raw["name"]),
        domain=str(raw.get("domain", domain_default)),
        formula=str(raw["formula"]),
        source=source,
        vars=vars_map,
        return_unit=str(ret["unit"]),
        return_dim=str(ret["dim"]),
        return_desc=str(ret.get("desc", "")),
        forward_expr=str(raw["forward_expr"]),
        inverse_var=str(raw["inverse_var"]),
        inverse_expr=str(raw["inverse_expr"]),
        test_forward=dict(raw["test_forward"]),
        test_backward=dict(raw["test_backward"]),
        test_out_of_domain=dict(raw["test_out_of_domain"]),
        test_bad_unit=dict(raw["test_bad_unit"]),
        assumptions=str(raw.get("assumptions", "")),
        validity_range=str(raw.get("validity_range", "")),
        verified=bool(raw.get("verified", False)),
        verified_at_commit=str(raw.get("verified_at_commit", "")),
    )


def list_domains() -> list[str]:
    """Return sorted equation domain names backed by TOML files."""
    return sorted(p.stem for p in _EQUATIONS_DIR.glob("*.toml"))


def load_domain(domain: str) -> list[Equation]:
    """Load all equations for a single domain."""
    path = _EQUATIONS_DIR / f"{domain}.toml"
    if not path.is_file():
        raise FileNotFoundError(f"Unknown equation domain: {domain!r}")
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    return [_parse_equation(entry, domain) for entry in data.get("equations", [])]


def load_all_equations() -> list[Equation]:
    """Load every equation across all domain TOML files."""
    all_eqs: list[Equation] = []
    for domain in list_domains():
        all_eqs.extend(load_domain(domain))
    return all_eqs


def get_equation(eq_id: str) -> Equation:
    """Look up a single equation by ID."""
    for eq in load_all_equations():
        if eq.id == eq_id:
            return eq
    raise KeyError(f"Unknown equation id: {eq_id!r}")


def _validate_var_value(spec: VarSpec, raw_val: float | Value) -> Value:
    expected_dim = dim_from_name(spec.dim)
    if isinstance(raw_val, Value):
        if raw_val.dim != expected_dim:
            raise DimensionError(
                f"Variable {spec.name!r} expected dimension {spec.dim!r}, got {raw_val.dim}"
            )
        val_num = raw_val.nominal
        val = raw_val
    else:
        scale, unit_dim = parse_unit(spec.unit)
        if unit_dim != expected_dim:
            raise DimensionError(
                f"Unit {spec.unit!r} for {spec.name!r} does not match dimension {spec.dim!r}"
            )
        val_num = float(raw_val) * scale
        val = Value(val_num, expected_dim)

    if spec.min_val is not None:
        if (spec.strict_min and val_num <= spec.min_val) or (not spec.strict_min and val_num < spec.min_val):
            op = "<=" if spec.strict_min else "<"
            raise DomainError(f"{spec.name}={val_num} out of domain ({op} min {spec.min_val})")
    if spec.max_val is not None:
        if (spec.strict_max and val_num >= spec.max_val) or (not spec.strict_max and val_num > spec.max_val):
            op = ">=" if spec.strict_max else ">"
            raise DomainError(f"{spec.name}={val_num} out of domain ({op} max {spec.max_val})")
    return val


def evaluate_equation(eq: Equation, inputs: Mapping[str, float | Value]) -> Value:
    """Evaluate an equation forward with strict dimensional and domain validation."""
    missing = set(eq.vars.keys()) - set(inputs.keys())
    if missing:
        raise ValueError(f"Equation {eq.id} missing required inputs: {sorted(missing)}")
    env: dict[str, Value] = {}
    for vname, spec in eq.vars.items():
        env[vname] = _validate_var_value(spec, inputs[vname])
    # Evaluate with raw SI numeric magnitudes so formulas involving log/exp/empirical fits stay uniform
    scalar_env = {k: Value(v.nominal, DIM_DIMENSIONLESS) for k, v in env.items()}
    result = evaluate(eq.forward_expr, scalar_env)
    ret_dim = dim_from_name(eq.return_dim)
    return Value(result.nominal, ret_dim)


def solve_equation_backward(eq: Equation, inputs: Mapping[str, float | Value], target: float | Value) -> Value:
    """Evaluate an equation's registered inverse expression for eq.inverse_var."""
    env: dict[str, Value] = {}
    for vname, spec in eq.vars.items():
        if vname == eq.inverse_var:
            continue
        if vname not in inputs:
            raise ValueError(f"Equation {eq.id} backward solve missing input: {vname!r}")
        env[vname] = _validate_var_value(spec, inputs[vname])
    ret_dim = dim_from_name(eq.return_dim)
    if isinstance(target, Value):
        if target.dim != ret_dim:
            raise DimensionError(f"Target expected dimension {eq.return_dim!r}, got {target.dim}")
        target_num = target.nominal
    else:
        target_num = float(target)
    scalar_env = {k: Value(v.nominal, DIM_DIMENSIONLESS) for k, v in env.items()}
    scalar_env["out"] = Value(target_num, DIM_DIMENSIONLESS)
    result = evaluate(eq.inverse_expr, scalar_env)
    inv_dim = dim_from_name(eq.vars[eq.inverse_var].dim)
    return Value(result.nominal, inv_dim)


def check_equation_forward(eq: Equation) -> tuple[float, float, float]:
    """Run an equation's declared forward test; return (actual, expected, rel_tol)."""
    got = evaluate_equation(eq, eq.test_forward["inputs"]).nominal
    expected = float(eq.test_forward["expected"])
    rel_tol = float(eq.test_forward.get("rel_tol", 1e-3))
    return got, expected, rel_tol


def check_equation_backward(eq: Equation) -> tuple[float, float, float]:
    """Run an equation's declared backward test; return (actual, expected, rel_tol)."""
    got = solve_equation_backward(
        eq,
        eq.test_backward["inputs"],
        float(eq.test_backward["target"]),
    ).nominal
    expected = float(eq.test_backward["expected"])
    rel_tol = float(eq.test_backward.get("rel_tol", 1e-3))
    return got, expected, rel_tol


def check_equation_domain(eq: Equation) -> bool:
    """Confirm out-of-domain fixture raises DomainError."""
    try:
        evaluate_equation(eq, eq.test_out_of_domain["inputs"])
    except DomainError:
        return True
    return False


def _wrong_dim_value_for(dim_name: str) -> Value:
    actual = dim_from_name(dim_name)
    if actual != DIM_RESISTANCE:
        return Value(1.0, DIM_RESISTANCE)
    return Value(1.0, DIM_VOLTAGE if actual != DIM_VOLTAGE else DIM_CURRENT)


def check_equation_unit(eq: Equation) -> bool:
    """Confirm passing a wrong-dimension Value raises DimensionError."""
    bad_var = str(eq.test_bad_unit["var"])
    spec = eq.vars[bad_var]
    bad_inputs: dict[str, float | Value] = dict(eq.test_forward["inputs"])
    bad_inputs[bad_var] = _wrong_dim_value_for(spec.dim)
    try:
        evaluate_equation(eq, bad_inputs)
    except DimensionError:
        return True
    return False


__all__ = [
    "EXPECTED_DOMAINS",
    "Equation",
    "VarSpec",
    "check_equation_backward",
    "check_equation_domain",
    "check_equation_forward",
    "check_equation_unit",
    "evaluate_equation",
    "get_equation",
    "list_domains",
    "load_all_equations",
    "load_domain",
    "solve_equation_backward",
]
