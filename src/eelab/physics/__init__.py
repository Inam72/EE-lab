"""EE Lab Bit 3 deterministic physics judgment layer.

Pure Python, offline by default, zero network calls, zero LLM usage.
Public Python API consumed by higher layers (no IPC, no daemon dependency).
"""
from __future__ import annotations

from .cycle import AnalysisReport, SimResult, Verdict, analyze_cycle, parse_sim_raw
from .datasheets import DatasheetDB, parse_datasheet_pdf, query_ds_command
from .equations import (
    EXPECTED_DOMAINS,
    Equation,
    evaluate_equation,
    get_equation,
    list_domains,
    load_all_equations,
    load_domain,
    solve_equation_backward,
)
from .evaluator import DomainError, evaluate, evaluate_rc
from .lint import LintFinding, LintReport, list_rules, register_rule, run_lint
from .patterns import Component, Pattern, parse_netlist, recognize_topology
from .synth import ComponentProposal, synthesize
from .tolerance import (
    ToleranceRange,
    parse_quantity_with_tolerance,
    parse_tolerance,
    propagate_interval,
    propagate_rss,
    snap_e_series,
)
from .units import DimensionError, Value, format_engineering, parse_quantity

__all__ = [
    "AnalysisReport",
    "Component",
    "ComponentProposal",
    "DatasheetDB",
    "DimensionError",
    "DomainError",
    "EXPECTED_DOMAINS",
    "Equation",
    "LintFinding",
    "LintReport",
    "Pattern",
    "SimResult",
    "ToleranceRange",
    "Value",
    "Verdict",
    "analyze_cycle",
    "evaluate",
    "evaluate_equation",
    "evaluate_rc",
    "format_engineering",
    "get_equation",
    "list_domains",
    "list_rules",
    "load_all_equations",
    "load_domain",
    "parse_datasheet_pdf",
    "parse_netlist",
    "parse_quantity",
    "parse_quantity_with_tolerance",
    "parse_sim_raw",
    "parse_tolerance",
    "propagate_interval",
    "propagate_rss",
    "query_ds_command",
    "recognize_topology",
    "register_rule",
    "run_lint",
    "snap_e_series",
    "solve_equation_backward",
    "synthesize",
]
