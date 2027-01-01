"""Deterministic cycle analysis interface consumed by daemon stages.

Bit 3 owns full physics implementations; this module defines the minimal
offline deterministic contract so daemon stages can invoke it cleanly.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class CycleReport:
    """Summary of deterministic cycle analysis."""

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
