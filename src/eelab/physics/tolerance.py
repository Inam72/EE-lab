"""Tolerance parsing, E-series snapping, and interval/RSS propagation."""
from __future__ import annotations

import itertools
import math
import re
from typing import Callable, Final, Sequence

from .units import ToleranceRange, Value, parse_quantity

_TOL_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*(.+?)\s*(?:±|\+/-|\+-)\s*([0-9]+(?:\.[0-9]+)?)\s*(%?)\s*$"
)

E_SERIES: Final[dict[str, tuple[float, ...]]] = {
    "E12": (1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2),
    "E24": (
        1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0,
        3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1,
    ),
    "E96": (
        1.00, 1.02, 1.05, 1.07, 1.10, 1.13, 1.15, 1.18, 1.21, 1.24, 1.27, 1.30,
        1.33, 1.37, 1.40, 1.43, 1.47, 1.50, 1.54, 1.58, 1.62, 1.65, 1.69, 1.74,
        1.78, 1.82, 1.87, 1.91, 1.96, 2.00, 2.05, 2.10, 2.15, 2.21, 2.26, 2.32,
        2.37, 2.43, 2.49, 2.55, 2.61, 2.67, 2.74, 2.80, 2.87, 2.94, 3.01, 3.09,
        3.16, 3.24, 3.32, 3.40, 3.48, 3.57, 3.65, 3.74, 3.83, 3.92, 4.02, 4.12,
        4.22, 4.32, 4.42, 4.53, 4.64, 4.75, 4.87, 4.99, 5.11, 5.23, 5.36, 5.49,
        5.62, 5.76, 5.90, 6.04, 6.19, 6.34, 6.49, 6.65, 6.81, 6.98, 7.15, 7.32,
        7.50, 7.68, 7.87, 8.06, 8.25, 8.45, 8.66, 8.87, 9.09, 9.31, 9.53, 9.76,
    ),
}


def parse_tolerance(spec: str) -> ToleranceRange:
    """Parse a tolerance specification like '10k±1%', '100n ±10%', or '5V +/-0.5%'."""
    match = _TOL_RE.match(spec)
    if match is None:
        raise ValueError(f"Cannot parse tolerance specification: {spec!r}")
    base_val = parse_quantity(match.group(1)).nominal
    tol_num = float(match.group(2))
    is_pct = match.group(3) == "%"
    delta = abs(base_val) * (tol_num / 100.0) if is_pct else tol_num
    return ToleranceRange(min_val=base_val - delta, nominal=base_val, max_val=base_val + delta)


def parse_quantity_with_tolerance(spec: str) -> Value:
    """Parse a quantity literal that may optionally include a tolerance suffix."""
    match = _TOL_RE.match(spec)
    if match is None:
        return parse_quantity(spec)
    base = parse_quantity(match.group(1))
    tol_num = float(match.group(2))
    is_pct = match.group(3) == "%"
    nom = base.nominal
    delta = abs(nom) * (tol_num / 100.0) if is_pct else tol_num
    return Value(
        value=nom,
        dim=base.dim,
        tolerance=ToleranceRange(min_val=nom - delta, nominal=nom, max_val=nom + delta),
    )


def propagate_interval(
    fn: Callable[..., float],
    ranges: Sequence[ToleranceRange],
) -> ToleranceRange:
    """Worst-case corner interval propagation for monotonic or smooth functions."""
    if not ranges:
        raise ValueError("At least one ToleranceRange is required")
    nominal = fn(*(r.nominal for r in ranges))
    corner_lists = [(r.min_val, r.max_val) for r in ranges]
    values = [nominal]
    for combo in itertools.product(*corner_lists):
        values.append(fn(*combo))
    return ToleranceRange(min_val=min(values), nominal=nominal, max_val=max(values))


def propagate_rss(
    fn: Callable[..., float],
    ranges: Sequence[ToleranceRange],
) -> ToleranceRange:
    """Root-sum-square (1-sigma) uncertainty propagation via central finite differences."""
    if not ranges:
        raise ValueError("At least one ToleranceRange is required")
    noms = [r.nominal for r in ranges]
    nominal = fn(*noms)
    var_sum = 0.0
    for idx, r in enumerate(ranges):
        half_span = 0.5 * (r.max_val - r.min_val)
        if half_span == 0.0:
            continue
        step = max(abs(r.nominal) * 1e-6, half_span * 1e-4, 1e-18)
        plus = list(noms)
        minus = list(noms)
        plus[idx] += step
        minus[idx] -= step
        df_dx = (fn(*plus) - fn(*minus)) / (2.0 * step)
        var_sum += (df_dx * half_span) ** 2
    sigma = math.sqrt(var_sum)
    return ToleranceRange(min_val=nominal - sigma, nominal=nominal, max_val=nominal + sigma)


def snap_e_series(value: float, series: str = "E24") -> float:
    """Snap a positive component value to the nearest standard E12/E24/E96 value."""
    if series not in E_SERIES:
        raise ValueError(f"Unsupported E-series {series!r}; expected one of {sorted(E_SERIES)}")
    if value <= 0.0 or not math.isfinite(value):
        raise ValueError(f"Value must be finite and positive for E-series snapping: {value}")

    decade = math.floor(math.log10(value))
    best = 0.0
    best_rel = math.inf
    for dec in (decade - 1, decade, decade + 1):
        scale = 10.0 ** dec
        for base in E_SERIES[series]:
            cand = base * scale
            rel = abs(math.log(cand / value))
            if rel < best_rel:
                best_rel = rel
                best = cand
    return round(best, 18)


__all__ = [
    "E_SERIES",
    "ToleranceRange",
    "parse_quantity_with_tolerance",
    "parse_tolerance",
    "propagate_interval",
    "propagate_rss",
    "snap_e_series",
]
