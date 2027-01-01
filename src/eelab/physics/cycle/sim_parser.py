"""Offline SPICE ASCII .raw / .op / .ac / .tran simulation output parser."""
from __future__ import annotations

import math
import pathlib
import re
from dataclasses import dataclass, field
from typing import Any

_NODE_V_RE = re.compile(r"^V\(([^)]+)\)$", re.IGNORECASE)
_BRANCH_I_RE = re.compile(r"^I\(([^)]+)\)$", re.IGNORECASE)


@dataclass(frozen=True)
class SimResult:
    """Structured representation of a parsed SPICE simulation result."""

    plotname: str
    is_complex: bool
    variables: list[str]
    rows: list[list[float | complex]]
    source_path: str
    derived: dict[str, Any] = field(default_factory=dict)

    def to_lint_dict(self) -> dict[str, Any]:
        """Flatten node voltages, branch currents, and derived metrics for run_lint()."""
        out: dict[str, Any] = dict(self.derived)
        node_voltages: dict[str, float] = {}
        branch_currents: dict[str, float] = {}
        if self.rows:
            first = self.rows[0]
            for name, val in zip(self.variables, first):
                m_v = _NODE_V_RE.match(name)
                if m_v is not None:
                    node_voltages[m_v.group(1).lower()] = abs(val) if isinstance(val, complex) else float(val)
                m_i = _BRANCH_I_RE.match(name)
                if m_i is not None:
                    branch_currents[m_i.group(1).lower()] = abs(val) if isinstance(val, complex) else float(val)
        out["node_voltages"] = node_voltages
        out["branch_currents"] = branch_currents
        return out


def _parse_scalar(tok: str, is_complex: bool) -> float | complex:
    if is_complex and "," in tok:
        re_s, im_s = tok.split(",", 1)
        return complex(float(re_s), float(im_s))
    return float(tok.split(",", 1)[0])


def _extract_ac_fc_hz(variables: list[str], rows: list[list[float | complex]], out_node: str | None = None) -> float | None:
    if not rows or not variables:
        return None
    freq_idx = None
    out_idx = None
    in_idx = None
    for idx, name in enumerate(variables):
        low = name.lower()
        if low == "frequency":
            freq_idx = idx
        elif out_node and low == f"v({out_node.lower()})":
            out_idx = idx
        elif low == "v(out)" and out_idx is None:
            out_idx = idx
        elif low == "v(in)" and in_idx is None:
            in_idx = idx
    if freq_idx is None or out_idx is None:
        return None

    freqs: list[float] = []
    mags: list[float] = []
    for row in rows:
        f_val = abs(row[freq_idx])
        v_out = abs(row[out_idx])
        v_in = abs(row[in_idx]) if in_idx is not None and abs(row[in_idx]) > 0 else 1.0
        freqs.append(f_val)
        mags.append(v_out / v_in)

    peak = max(mags)
    if peak <= 0.0:
        return None
    target = peak / math.sqrt(2.0)

    # Exact match or log-linear interpolation around -3 dB crossing
    best_idx = min(range(len(mags)), key=lambda i: abs(mags[i] - target))
    if abs(mags[best_idx] - target) / peak < 1e-3:
        return freqs[best_idx]
    for i in range(len(mags) - 1):
        m0, m1 = mags[i], mags[i + 1]
        if (m0 >= target >= m1) or (m0 <= target <= m1):
            frac = (target - m0) / (m1 - m0) if m1 != m0 else 0.0
            return freqs[i] + frac * (freqs[i + 1] - freqs[i])
    return freqs[best_idx]


def parse_sim_raw(raw_path: pathlib.Path | str, out_node: str | None = None) -> SimResult:
    """Parse an ASCII SPICE .raw / .op / .ac / .tran file into a SimResult."""
    path = pathlib.Path(raw_path)
    if not path.is_file():
        raise FileNotFoundError(f"Simulation output not found: {path}")

    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    plotname = ""
    flags = ""
    n_vars = 0
    variables: list[str] = []
    rows: list[list[float | complex]] = []
    mode = "header"
    current_tokens: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if mode == "header":
            low = stripped.lower()
            if low.startswith("plotname:"):
                plotname = stripped.split(":", 1)[1].strip()
            elif low.startswith("flags:"):
                flags = stripped.split(":", 1)[1].strip().lower()
            elif low.startswith("no. variables:"):
                n_vars = int(stripped.split(":", 1)[1].strip())
            elif low == "variables:":
                mode = "vars"
        elif mode == "vars":
            if stripped.lower() == "values:":
                mode = "values"
                continue
            parts = stripped.split()
            if len(parts) >= 2:
                variables.append(parts[1])
        elif mode == "values":
            parts = stripped.split()
            # First line of a point starts with "<point_index> <first_val>"
            if not current_tokens and len(parts) >= 2:
                current_tokens.extend(parts[1:])
            else:
                current_tokens.extend(parts)
            if n_vars > 0 and len(current_tokens) >= n_vars:
                is_cx = "complex" in flags
                rows.append([_parse_scalar(t, is_cx) for t in current_tokens[:n_vars]])
                current_tokens = []

    if n_vars == 0:
        n_vars = len(variables)
    is_complex = "complex" in flags
    derived: dict[str, Any] = {}
    if "ac" in plotname.lower() or is_complex:
        fc = _extract_ac_fc_hz(variables, rows, out_node=out_node)
        if fc is not None:
            derived["fc_hz"] = fc

    return SimResult(
        plotname=plotname,
        is_complex=is_complex,
        variables=variables,
        rows=rows,
        source_path=str(path),
        derived=derived,
    )


__all__ = ["SimResult", "parse_sim_raw"]
