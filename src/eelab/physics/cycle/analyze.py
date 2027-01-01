"""Cycle analysis orchestration: parse sim, recognize topology, lint, and report honestly.

Honesty rule (non-negotiable): NEVER auto-prefer analytic over simulation.
Always return BOTH analytic and simulated values, assumptions, and validity ranges
along with verdict in {"consistent", "inconsistent", "unverifiable_nonlinear"}.
"""
from __future__ import annotations

import pathlib
import tomllib
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping

from ..lint import LintReport, run_lint
from ..patterns import Pattern, recognize_topology
from .sim_parser import parse_sim_raw

Verdict = Literal["consistent", "inconsistent", "unverifiable_nonlinear"]


@dataclass(frozen=True)
class AnalysisReport:
    """Deterministic cross-validation report emitted by analyze_cycle()."""

    verdict: Verdict
    pattern_name: str | None
    analytic: dict[str, Any]
    simulated: dict[str, Any]
    discrepancies: list[dict[str, Any]]
    assumptions: list[str]
    validity_range: str
    lint: LintReport
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "pattern_name": self.pattern_name,
            "analytic": self.analytic,
            "simulated": self.simulated,
            "discrepancies": self.discrepancies,
            "assumptions": self.assumptions,
            "validity_range": self.validity_range,
            "lint": self.lint.to_dict(),
            "notes": self.notes,
        }


def _load_params_readonly(
    params: Mapping[str, Any] | None,
    params_toml_path: pathlib.Path | str | None,
) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    if params_toml_path is not None:
        p = pathlib.Path(params_toml_path)
        if not p.is_file():
            raise FileNotFoundError(f"params.toml not found: {p}")
        with p.open("rb") as fh:
            merged.update(tomllib.load(fh))
    if params:
        merged.update(params)
    return merged


def _compare_values(
    pattern: Pattern | None,
    sim_dict: dict[str, Any],
    rel_tol: float,
) -> list[dict[str, Any]]:
    if pattern is None:
        return []
    discrepancies: list[dict[str, Any]] = []
    if "fc_hz" in pattern.analytic and "fc_hz" in sim_dict:
        ana = float(pattern.analytic["fc_hz"])
        sim = float(sim_dict["fc_hz"])
        rel_err = abs(sim - ana) / abs(ana) if ana != 0 else abs(sim)
        if rel_err > rel_tol:
            discrepancies.append({
                "metric": "fc_hz",
                "analytic": ana,
                "simulated": sim,
                "rel_err": rel_err,
                "tolerance": rel_tol,
            })
    if "vout_v" in pattern.analytic and "node_voltages" in sim_dict:
        out_node = pattern.nodes.get("out", "out").lower()
        nodes = sim_dict["node_voltages"]
        if out_node in nodes:
            ana = float(pattern.analytic["vout_v"])
            sim = float(nodes[out_node])
            rel_err = abs(sim - ana) / abs(ana) if ana != 0 else abs(sim)
            if rel_err > rel_tol:
                discrepancies.append({
                    "metric": f"v({out_node})",
                    "analytic": ana,
                    "simulated": sim,
                    "rel_err": rel_err,
                    "tolerance": rel_tol,
                })
    return discrepancies


def analyze_cycle(
    netlist: str,
    sim_raw_path: pathlib.Path | str,
    params: Mapping[str, Any] | None = None,
    params_toml_path: pathlib.Path | str | None = None,
    datasheets: Mapping[str, Any] | None = None,
) -> AnalysisReport:
    """Parse sim output, recognize topology, cross-validate, lint, and return AnalysisReport."""
    merged_params = _load_params_readonly(params, params_toml_path)
    rel_tol = float(merged_params.get("rel_tol", 0.05))
    ds_map = dict(datasheets) if datasheets else {}

    pattern = recognize_topology(netlist)
    out_node = pattern.nodes.get("out") if pattern is not None else None
    sim_result = parse_sim_raw(sim_raw_path, out_node=out_node)
    sim_dict = sim_result.to_lint_dict()

    lint_report = run_lint(sim_dict, pattern, merged_params, ds_map)
    discrepancies = _compare_values(pattern, sim_dict, rel_tol=rel_tol)

    analytic_data = dict(pattern.analytic) if pattern is not None else {}
    assumptions = list(pattern.assumptions) if pattern is not None else ["No canonical linear topology recognized."]
    validity = pattern.validity_range if pattern is not None else "Unclassified netlist topology."
    notes: list[str] = [
        "Both analytic and simulated values are reported side-by-side; neither is auto-preferred."
    ]

    verdict: Verdict
    if pattern is not None and pattern.nonlinear:
        verdict = "unverifiable_nonlinear"
        notes.append(
            f"Topology '{pattern.name}' contains nonlinear semiconductor/switching devices; "
            "closed-form analytic expressions are approximate only."
        )
    elif discrepancies or lint_report.fail_count > 0:
        verdict = "inconsistent"
    else:
        verdict = "consistent"

    return AnalysisReport(
        verdict=verdict,
        pattern_name=pattern.name if pattern is not None else None,
        analytic=analytic_data,
        simulated=sim_dict,
        discrepancies=discrepancies,
        assumptions=assumptions,
        validity_range=validity,
        lint=lint_report,
        notes=notes,
    )




@dataclass(frozen=True)
class CycleReport:
    """Backward-compatible summary used by daemon builtin parse stage."""

    node_count: int
    edge_count: int
    ok: bool
    summary: str


def analyze(parsed_metrics: Mapping[str, object]) -> CycleReport:
    """Analyze parsed simulation/netlist metrics deterministically."""
    raw_nodes = parsed_metrics.get("node_count", 0)
    raw_edges = parsed_metrics.get("edge_count", 0)
    node_count = int(raw_nodes) if isinstance(raw_nodes, (int, float, str)) else 0
    edge_count = int(raw_edges) if isinstance(raw_edges, (int, float, str)) else 0
    ok = node_count >= 0 and edge_count >= 0
    return CycleReport(
        node_count=node_count,
        edge_count=edge_count,
        ok=ok,
        summary=f"nodes={node_count},edges={edge_count},ok={ok}",
    )

__all__ = ["AnalysisReport", "CycleReport", "Verdict", "analyze", "analyze_cycle"]
