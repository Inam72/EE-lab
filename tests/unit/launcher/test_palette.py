"""Unit tests for Ctrl+K palette prefix parsing and action parity."""

from __future__ import annotations

from eelab.launcher.ui.palette import PaletteAction, parse_palette_query


def test_palette_prefixes_match_contract() -> None:
    assert parse_palette_query("?1+2").mode == "help"
    assert parse_palette_query(">run stale").mode == "action"
    assert parse_palette_query("$pytest").mode == "shell"
    assert parse_palette_query("g:lm317 datasheet").mode == "web"
    assert parse_palette_query("kicad").mode == "search"


def test_palette_prefix_strips_token() -> None:
    assert parse_palette_query("? 2*pi").query == "2*pi"
    assert parse_palette_query("> Snapshot").query == "Snapshot"
    assert parse_palette_query("$ git status").query == "git status"
    assert parse_palette_query("g: op amp").query == "op amp"
    assert parse_palette_query("  amp board  ").query == "amp board"


def test_palette_action_disabled_requires_reason_tooltip() -> None:
    action = PaletteAction(
        action_id="run_stale",
        label="Run stale",
        enabled=False,
        disabled_reason="No stale stages to run",
    )
    assert action.effective_tooltip == "No stale stages to run"
