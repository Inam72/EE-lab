"""SI dimensional analysis, unit registry, complex values, and engineering notation.

Pure Python standard library implementation with exact 7-base SI dimension vectors
(M, L, T, I, Theta, N, J) so the deterministic physics layer has zero network or
runtime external dependencies.
"""
from __future__ import annotations

import cmath
import math
import re
from dataclasses import dataclass
from typing import Final

# SI base exponent tuple: (mass M, length L, time T, current I, temp Theta, amount N, lum J)
Dim = tuple[int, int, int, int, int, int, int]

DIM_DIMENSIONLESS: Final[Dim] = (0, 0, 0, 0, 0, 0, 0)
DIM_MASS: Final[Dim] = (1, 0, 0, 0, 0, 0, 0)
DIM_LENGTH: Final[Dim] = (0, 1, 0, 0, 0, 0, 0)
DIM_TIME: Final[Dim] = (0, 0, 1, 0, 0, 0, 0)
DIM_CURRENT: Final[Dim] = (0, 0, 0, 1, 0, 0, 0)
DIM_TEMPERATURE: Final[Dim] = (0, 0, 0, 0, 1, 0, 0)
DIM_FREQUENCY: Final[Dim] = (0, 0, -1, 0, 0, 0, 0)
DIM_FORCE: Final[Dim] = (1, 1, -2, 0, 0, 0, 0)
DIM_ENERGY: Final[Dim] = (1, 2, -2, 0, 0, 0, 0)
DIM_POWER: Final[Dim] = (1, 2, -3, 0, 0, 0, 0)
DIM_CHARGE: Final[Dim] = (0, 0, 1, 1, 0, 0, 0)
DIM_VOLTAGE: Final[Dim] = (1, 2, -3, -1, 0, 0, 0)
DIM_RESISTANCE: Final[Dim] = (1, 2, -3, -2, 0, 0, 0)
DIM_CONDUCTANCE: Final[Dim] = (-1, -2, 3, 2, 0, 0, 0)
DIM_CAPACITANCE: Final[Dim] = (-1, -2, 4, 2, 0, 0, 0)
DIM_INDUCTANCE: Final[Dim] = (1, 2, -2, -2, 0, 0, 0)
DIM_MAG_FLUX: Final[Dim] = (1, 2, -2, -1, 0, 0, 0)
DIM_MAG_FIELD: Final[Dim] = (1, 0, -2, -1, 0, 0, 0)
DIM_ELEC_FIELD: Final[Dim] = (1, 1, -3, -1, 0, 0, 0)
DIM_PERMITTIVITY: Final[Dim] = (-1, -3, 4, 2, 0, 0, 0)
DIM_PERMEABILITY: Final[Dim] = (1, 1, -2, -2, 0, 0, 0)
DIM_AREA: Final[Dim] = (0, 2, 0, 0, 0, 0, 0)
DIM_VELOCITY: Final[Dim] = (0, 1, -1, 0, 0, 0, 0)
DIM_THERMAL_RES: Final[Dim] = (-1, -2, 3, 0, 1, 0, 0)
DIM_THERMAL_COND: Final[Dim] = (1, 1, -3, 0, -1, 0, 0)
DIM_THERMAL_CAP: Final[Dim] = (1, 2, -2, 0, -1, 0, 0)
DIM_NOISE_V_DENSITY: Final[Dim] = (1, 2, -2, -1, 0, 0, 0)
DIM_VOLTAGE_SQ: Final[Dim] = (2, 4, -6, -2, 0, 0, 0)
DIM_RESISTANCE_PER_M: Final[Dim] = (1, 1, -3, -2, 0, 0, 0)
DIM_CAP_PER_M: Final[Dim] = (-1, -3, 4, 2, 0, 0, 0)
DIM_IND_PER_M: Final[Dim] = (1, 1, -2, -2, 0, 0, 0)
DIM_VOLT_HZ: Final[Dim] = (1, 2, -4, -1, 0, 0, 0)

DIM_NAMES: Final[dict[str, Dim]] = {
    "dimensionless": DIM_DIMENSIONLESS,
    "1": DIM_DIMENSIONLESS,
    "mass": DIM_MASS,
    "length": DIM_LENGTH,
    "time": DIM_TIME,
    "current": DIM_CURRENT,
    "temperature": DIM_TEMPERATURE,
    "frequency": DIM_FREQUENCY,
    "force": DIM_FORCE,
    "energy": DIM_ENERGY,
    "power": DIM_POWER,
    "charge": DIM_CHARGE,
    "voltage": DIM_VOLTAGE,
    "resistance": DIM_RESISTANCE,
    "conductance": DIM_CONDUCTANCE,
    "capacitance": DIM_CAPACITANCE,
    "inductance": DIM_INDUCTANCE,
    "magnetic_flux": DIM_MAG_FLUX,
    "magnetic_field": DIM_MAG_FIELD,
    "electric_field": DIM_ELEC_FIELD,
    "permittivity": DIM_PERMITTIVITY,
    "permeability": DIM_PERMEABILITY,
    "area": DIM_AREA,
    "velocity": DIM_VELOCITY,
    "thermal_resistance": DIM_THERMAL_RES,
    "thermal_conductivity": DIM_THERMAL_COND,
    "thermal_capacitance": DIM_THERMAL_CAP,
    "voltage_sq": DIM_VOLTAGE_SQ,
    "resistance_per_m": DIM_RESISTANCE_PER_M,
    "capacitance_per_m": DIM_CAP_PER_M,
    "inductance_per_m": DIM_IND_PER_M,
    "slew_rate": DIM_VOLT_HZ,
}

SI_PREFIXES: Final[dict[str, float]] = {
    "f": 1e-15,
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "µ": 1e-6,
    "μ": 1e-6,
    "m": 1e-3,
    "": 1.0,
    "k": 1e3,
    "K": 1e3,
    "M": 1e6,
    "Meg": 1e6,
    "G": 1e9,
    "T": 1e12,
}

# Maps unit symbol -> (SI scale factor, SI dimension vector)
UNIT_DEFS: Final[dict[str, tuple[float, Dim]]] = {
    "": (1.0, DIM_DIMENSIONLESS),
    "1": (1.0, DIM_DIMENSIONLESS),
    "rad": (1.0, DIM_DIMENSIONLESS),
    "deg": (math.pi / 180.0, DIM_DIMENSIONLESS),
    "%": (0.01, DIM_DIMENSIONLESS),
    "dB": (1.0, DIM_DIMENSIONLESS),
    "dBm": (1.0, DIM_DIMENSIONLESS),
    "bit": (1.0, DIM_DIMENSIONLESS),
    "bits": (1.0, DIM_DIMENSIONLESS),
    "LSB": (1.0, DIM_DIMENSIONLESS),
    "s": (1.0, DIM_TIME),
    "sec": (1.0, DIM_TIME),
    "Hz": (1.0, DIM_FREQUENCY),
    "hz": (1.0, DIM_FREQUENCY),
    "rad/s": (1.0, DIM_FREQUENCY),
    "m": (1.0, DIM_LENGTH),
    "mm": (1e-3, DIM_LENGTH),
    "cm": (1e-2, DIM_LENGTH),
    "in": (0.0254, DIM_LENGTH),
    "mil": (2.54e-5, DIM_LENGTH),
    "m^2": (1.0, DIM_AREA),
    "m2": (1.0, DIM_AREA),
    "mm^2": (1e-6, DIM_AREA),
    "mm2": (1e-6, DIM_AREA),
    "m/s": (1.0, DIM_VELOCITY),
    "kg": (1.0, DIM_MASS),
    "g": (1e-3, DIM_MASS),
    "K": (1.0, DIM_TEMPERATURE),
    "degC": (1.0, DIM_TEMPERATURE),
    "C_temp": (1.0, DIM_TEMPERATURE),
    "A": (1.0, DIM_CURRENT),
    "V": (1.0, DIM_VOLTAGE),
    "V^2": (1.0, DIM_VOLTAGE_SQ),
    "V/s": (1.0, DIM_VOLT_HZ),
    "V/us": (1e6, DIM_VOLT_HZ),
    "V/m": (1.0, DIM_ELEC_FIELD),
    "ohm": (1.0, DIM_RESISTANCE),
    "ohms": (1.0, DIM_RESISTANCE),
    "Ω": (1.0, DIM_RESISTANCE),
    "Ohm": (1.0, DIM_RESISTANCE),
    "ohm/m": (1.0, DIM_RESISTANCE_PER_M),
    "Ω/m": (1.0, DIM_RESISTANCE_PER_M),
    "S": (1.0, DIM_CONDUCTANCE),
    "F": (1.0, DIM_CAPACITANCE),
    "F/m": (1.0, DIM_CAP_PER_M),
    "H": (1.0, DIM_INDUCTANCE),
    "H/m": (1.0, DIM_IND_PER_M),
    "C": (1.0, DIM_CHARGE),
    "W": (1.0, DIM_POWER),
    "J": (1.0, DIM_ENERGY),
    "N": (1.0, DIM_FORCE),
    "Wb": (1.0, DIM_MAG_FLUX),
    "T": (1.0, DIM_MAG_FIELD),
    "K/W": (1.0, DIM_THERMAL_RES),
    "C/W": (1.0, DIM_THERMAL_RES),
    "degC/W": (1.0, DIM_THERMAL_RES),
    "W/(m*K)": (1.0, DIM_THERMAL_COND),
    "J/K": (1.0, DIM_THERMAL_CAP),
    "Wh": (3600.0, DIM_ENERGY),
    "mAh": (3.6, DIM_CHARGE),
    "Ah": (3600.0, DIM_CHARGE),
}

_CANONICAL_UNITS: Final[dict[Dim, str]] = {
    DIM_DIMENSIONLESS: "",
    DIM_TIME: "s",
    DIM_FREQUENCY: "Hz",
    DIM_LENGTH: "m",
    DIM_MASS: "kg",
    DIM_TEMPERATURE: "K",
    DIM_CURRENT: "A",
    DIM_VOLTAGE: "V",
    DIM_RESISTANCE: "Ω",
    DIM_CONDUCTANCE: "S",
    DIM_CAPACITANCE: "F",
    DIM_INDUCTANCE: "H",
    DIM_CHARGE: "C",
    DIM_POWER: "W",
    DIM_ENERGY: "J",
    DIM_FORCE: "N",
    DIM_MAG_FLUX: "Wb",
    DIM_MAG_FIELD: "T",
    DIM_ELEC_FIELD: "V/m",
    DIM_AREA: "m²",
    DIM_VELOCITY: "m/s",
    DIM_THERMAL_RES: "K/W",
}

_QUANTITY_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-zΩµμ/%^0-9*().-]*)\s*$"
)

# Prefixed base unit regex (longest prefix checked explicitly)
_PREFIXABLE_BASES: Final[tuple[str, ...]] = (
    "ohms",
    "ohm",
    "Ohm",
    "Hz",
    "hz",
    "V",
    "A",
    "Ω",
    "F",
    "H",
    "W",
    "J",
    "S",
    "C",
    "T",
    "s",
    "m",
    "g",
)

_ENG_PREFIXES: Final[tuple[tuple[int, str], ...]] = (
    (12, "T"),
    (9, "G"),
    (6, "M"),
    (3, "k"),
    (0, ""),
    (-3, "m"),
    (-6, "µ"),
    (-9, "n"),
    (-12, "p"),
    (-15, "f"),
)


class DimensionError(TypeError):
    """Raised when an operation combines incompatible physical dimensions."""


def dim_add(a: Dim, b: Dim) -> Dim:
    """Multiply dimensions (add exponent vectors)."""
    return (
        a[0] + b[0],
        a[1] + b[1],
        a[2] + b[2],
        a[3] + b[3],
        a[4] + b[4],
        a[5] + b[5],
        a[6] + b[6],
    )


def dim_sub(a: Dim, b: Dim) -> Dim:
    """Divide dimensions (subtract exponent vectors)."""
    return (
        a[0] - b[0],
        a[1] - b[1],
        a[2] - b[2],
        a[3] - b[3],
        a[4] - b[4],
        a[5] - b[5],
        a[6] - b[6],
    )


def dim_mul_scalar(a: Dim, exp: int) -> Dim:
    """Raise a dimension vector to an integer exponent."""
    return (
        a[0] * exp,
        a[1] * exp,
        a[2] * exp,
        a[3] * exp,
        a[4] * exp,
        a[5] * exp,
        a[6] * exp,
    )


def dim_root(a: Dim, n: int) -> Dim:
    """Take the n-th root of a dimension vector, requiring integer exponents."""
    out: list[int] = []
    for exp in a:
        if exp % n != 0:
            raise DimensionError(f"Dimension {format_dim(a)} is not an exact {n}-th power")
        out.append(exp // n)
    return (out[0], out[1], out[2], out[3], out[4], out[5], out[6])


def format_dim(dim: Dim) -> str:
    """Human-readable representation of a dimension vector."""
    if dim in _CANONICAL_UNITS and _CANONICAL_UNITS[dim]:
        return _CANONICAL_UNITS[dim]
    labels = ("kg", "m", "s", "A", "K", "mol", "cd")
    parts = [f"{lbl}^{exp}" if exp != 1 else lbl for lbl, exp in zip(labels, dim) if exp != 0]
    return "·".join(parts) if parts else "1"


def dim_from_name(name: str) -> Dim:
    """Look up a dimension vector by its canonical name."""
    if name not in DIM_NAMES:
        raise ValueError(f"Unknown dimension name: {name!r}")
    return DIM_NAMES[name]


def parse_unit(unit_str: str) -> tuple[float, Dim]:
    """Parse a unit string (possibly with SI prefix) into (scale_to_si, dim)."""
    raw = unit_str.strip()
    if raw in UNIT_DEFS:
        return UNIT_DEFS[raw]

    # Exact prefix-only literal (e.g. "10k", "100n", "1M") -> dimensionless scaled
    if raw in SI_PREFIXES:
        return (SI_PREFIXES[raw], DIM_DIMENSIONLESS)

    # Check prefixed base units (longest prefix first so "Meg" beats "M")
    for prefix in sorted(SI_PREFIXES.keys(), key=len, reverse=True):
        if prefix and raw.startswith(prefix):
            rest = raw[len(prefix):]
            if rest in _PREFIXABLE_BASES:
                base_scale, dim = UNIT_DEFS[rest]
                return (SI_PREFIXES[prefix] * base_scale, dim)

    raise ValueError(f"Unknown unit: {unit_str!r}")


@dataclass(frozen=True)
class ToleranceRange:
    """Min / nominal / max interval representing a component or derived tolerance."""

    min_val: float
    nominal: float
    max_val: float

    @property
    def rel_tol(self) -> float:
        """Maximum symmetric relative deviation around nominal."""
        if self.nominal == 0.0:
            return 0.0
        half = max(abs(self.max_val - self.nominal), abs(self.nominal - self.min_val))
        return half / abs(self.nominal)


def _combine_tol_linear(
    a: ToleranceRange | None,
    b: ToleranceRange | None,
    va: float,
    vb: float,
    sign: float,
) -> ToleranceRange | None:
    if a is None and b is None:
        return None
    ra = a if a is not None else ToleranceRange(va, va, va)
    rb = b if b is not None else ToleranceRange(vb, vb, vb)
    if sign > 0:
        return ToleranceRange(ra.min_val + rb.min_val, ra.nominal + rb.nominal, ra.max_val + rb.max_val)
    return ToleranceRange(ra.min_val - rb.max_val, ra.nominal - rb.nominal, ra.max_val - rb.min_val)


def _combine_tol_mul(
    a: ToleranceRange | None,
    b: ToleranceRange | None,
    va: float,
    vb: float,
) -> ToleranceRange | None:
    if a is None and b is None:
        return None
    ra = a if a is not None else ToleranceRange(va, va, va)
    rb = b if b is not None else ToleranceRange(vb, vb, vb)
    corners = (
        ra.min_val * rb.min_val,
        ra.min_val * rb.max_val,
        ra.max_val * rb.min_val,
        ra.max_val * rb.max_val,
    )
    return ToleranceRange(min(corners), ra.nominal * rb.nominal, max(corners))


def _combine_tol_div(
    a: ToleranceRange | None,
    b: ToleranceRange | None,
    va: float,
    vb: float,
) -> ToleranceRange | None:
    if a is None and b is None:
        return None
    ra = a if a is not None else ToleranceRange(va, va, va)
    rb = b if b is not None else ToleranceRange(vb, vb, vb)
    if rb.min_val <= 0.0 <= rb.max_val:
        raise ZeroDivisionError("Tolerance interval in denominator spans zero")
    corners = (
        ra.min_val / rb.min_val,
        ra.min_val / rb.max_val,
        ra.max_val / rb.min_val,
        ra.max_val / rb.max_val,
    )
    return ToleranceRange(min(corners), ra.nominal / rb.nominal, max(corners))


@dataclass(frozen=True)
class Value:
    """Physical quantity with SI value (real or complex), dimension, and optional tolerance."""

    value: float | complex
    dim: Dim = DIM_DIMENSIONLESS
    tolerance: ToleranceRange | None = None

    @property
    def nominal(self) -> float:
        """Real nominal value (raises ValueError if imaginary part is significant)."""
        if isinstance(self.value, complex):
            if abs(self.value.imag) > 1e-12 * max(1.0, abs(self.value.real)):
                raise ValueError(f"Quantity is complex ({self.value}), has no single real nominal")
            return self.value.real
        return float(self.value)

    @property
    def magnitude(self) -> float:
        """Absolute magnitude of real or complex quantity."""
        return abs(self.value)

    def phase_deg(self) -> float:
        """Phase angle in degrees."""
        return math.degrees(cmath.phase(self.value))

    def unit_str(self) -> str:
        """Canonical SI unit string for this dimension."""
        return _CANONICAL_UNITS.get(self.dim, format_dim(self.dim))

    def format_eng(self, sig_figs: int = 3) -> str:
        """Format real quantity in engineering notation."""
        return format_engineering(self.nominal, self.unit_str(), sig_figs=sig_figs)

    def __add__(self, other: Value | float | complex) -> Value:
        rhs = other if isinstance(other, Value) else Value(other, DIM_DIMENSIONLESS)
        if self.dim != rhs.dim:
            raise DimensionError(
                f"Cannot add {format_dim(self.dim)} and {format_dim(rhs.dim)}"
            )
        tol: ToleranceRange | None = None
        if not isinstance(self.value, complex) and not isinstance(rhs.value, complex):
            tol = _combine_tol_linear(self.tolerance, rhs.tolerance, self.value, rhs.value, +1.0)
        return Value(self.value + rhs.value, self.dim, tol)

    def __radd__(self, other: float | complex) -> Value:
        return Value(other, DIM_DIMENSIONLESS) + self

    def __sub__(self, other: Value | float | complex) -> Value:
        rhs = other if isinstance(other, Value) else Value(other, DIM_DIMENSIONLESS)
        if self.dim != rhs.dim:
            raise DimensionError(
                f"Cannot subtract {format_dim(rhs.dim)} from {format_dim(self.dim)}"
            )
        tol: ToleranceRange | None = None
        if not isinstance(self.value, complex) and not isinstance(rhs.value, complex):
            tol = _combine_tol_linear(self.tolerance, rhs.tolerance, self.value, rhs.value, -1.0)
        return Value(self.value - rhs.value, self.dim, tol)

    def __rsub__(self, other: float | complex) -> Value:
        return Value(other, DIM_DIMENSIONLESS) - self

    def __mul__(self, other: Value | float | complex) -> Value:
        rhs = other if isinstance(other, Value) else Value(other, DIM_DIMENSIONLESS)
        tol: ToleranceRange | None = None
        if not isinstance(self.value, complex) and not isinstance(rhs.value, complex):
            tol = _combine_tol_mul(self.tolerance, rhs.tolerance, self.value, rhs.value)
        return Value(self.value * rhs.value, dim_add(self.dim, rhs.dim), tol)

    def __rmul__(self, other: float | complex) -> Value:
        return Value(other, DIM_DIMENSIONLESS) * self

    def __truediv__(self, other: Value | float | complex) -> Value:
        rhs = other if isinstance(other, Value) else Value(other, DIM_DIMENSIONLESS)
        if rhs.value == 0:
            raise ZeroDivisionError("Division by zero quantity")
        tol: ToleranceRange | None = None
        if not isinstance(self.value, complex) and not isinstance(rhs.value, complex):
            tol = _combine_tol_div(self.tolerance, rhs.tolerance, self.value, rhs.value)
        return Value(self.value / rhs.value, dim_sub(self.dim, rhs.dim), tol)

    def __rtruediv__(self, other: float | complex) -> Value:
        return Value(other, DIM_DIMENSIONLESS) / self

    def __neg__(self) -> Value:
        tol = (
            ToleranceRange(-self.tolerance.max_val, -self.tolerance.nominal, -self.tolerance.min_val)
            if self.tolerance is not None
            else None
        )
        return Value(-self.value, self.dim, tol)

    def __pow__(self, exponent: float | int) -> Value:
        if isinstance(exponent, float) and not exponent.is_integer():
            if self.dim != DIM_DIMENSIONLESS:
                if abs(exponent - 0.5) < 1e-12:
                    new_dim = dim_root(self.dim, 2)
                elif abs(exponent + 0.5) < 1e-12:
                    new_dim = dim_mul_scalar(dim_root(self.dim, 2), -1)
                else:
                    raise DimensionError(
                        f"Non-integer power {exponent} not supported for dimension {format_dim(self.dim)}"
                    )
            else:
                new_dim = DIM_DIMENSIONLESS
        else:
            new_dim = dim_mul_scalar(self.dim, int(exponent))
        val = self.value ** exponent
        if isinstance(val, complex) and abs(val.imag) == 0.0:
            val = val.real
        return Value(val, new_dim)


def parse_quantity(text: str) -> Value:
    """Parse a literal quantity such as '10kΩ', '100nF', '5V', or '4.7k'."""
    match = _QUANTITY_RE.match(text)
    if match is None:
        raise ValueError(f"Cannot parse quantity literal: {text!r}")
    num = float(match.group(1))
    unit = match.group(2)
    scale, dim = parse_unit(unit)
    return Value(num * scale, dim)


def format_engineering(val: float, unit: str = "", sig_figs: int = 3) -> str:
    """Format a floating-point value in SI engineering notation (e.g. '1.00 ms', '159 Hz')."""
    if not math.isfinite(val):
        return f"{val} {unit}".strip()
    if val == 0.0:
        return f"0 {unit}".strip()

    abs_val = abs(val)
    exp10 = math.floor(math.log10(abs_val))
    eng_exp = 3 * math.floor(exp10 / 3)
    eng_exp = max(-15, min(12, eng_exp))

    prefix = ""
    for p_exp, p_sym in _ENG_PREFIXES:
        if p_exp == eng_exp:
            prefix = p_sym
            break

    scaled = val / (10.0 ** eng_exp)
    if abs(scaled) >= 999.95 and eng_exp < 12:
        eng_exp += 3
        for p_exp, p_sym in _ENG_PREFIXES:
            if p_exp == eng_exp:
                prefix = p_sym
                break
        scaled = val / (10.0 ** eng_exp)

    if abs(scaled) >= 99.95:
        decimals = max(0, sig_figs - 3)
    elif abs(scaled) >= 9.995:
        decimals = max(0, sig_figs - 2)
    else:
        decimals = max(0, sig_figs - 1)

    num_str = f"{scaled:.{decimals}f}"
    unit_full = f"{prefix}{unit}"
    return f"{num_str} {unit_full}".strip()
