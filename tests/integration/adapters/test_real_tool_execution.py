from __future__ import annotations

import json
from pathlib import Path

import pytest

from eelab.adapters.arduino.adapter import ArduinoAdapter
from eelab.adapters.kicad.adapter import KiCadAdapter
from eelab.adapters.ltspice.adapter import LTspiceAdapter
from eelab.daemon.scheduler.spawn import DaemonProcessRunner
from eelab.shared.adapters.protocols import DiscoveryAdapter, StageRequest, ToolInfo

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests" / "fixtures"
PROJECT_FIXTURES = FIXTURES / "projects" / "rc_lowpass"
RUNNER = DaemonProcessRunner()


def _require_tool(adapter: DiscoveryAdapter, tool_name: str) -> None:
    info = adapter.detect()[0]
    if not info.available or info.executable is None:
        pytest.skip(f"{tool_name} is not installed; owner @Inam72 tracks setup in #6")


def test_ltspice_runs_real_rc_simulation_and_writes_raw(tmp_path: Path) -> None:
    adapter = LTspiceAdapter(process_runner=RUNNER)
    _require_tool(adapter, "LTspice")
    request = StageRequest(
        "real-eda-project",
        "sim",
        (PROJECT_FIXTURES / "rc.asc",),
        tmp_path,
        params={"output": "rc.raw", "timeout_s": 120.0, "include_netlist": True},
    )

    result = adapter.run_stage(request)

    raw = tmp_path / "rc.raw"
    assert result.exit_code == 0, result.stderr
    netlist = tmp_path / "rc.net"
    assert result.outputs == (raw, netlist)
    assert raw.is_file() and raw.stat().st_size > 0
    assert netlist.is_file() and netlist.stat().st_size > 0
    assert (tmp_path / "ltspice_stdout.log").is_file()
    assert (tmp_path / "ltspice_stderr.log").is_file()


def test_kicad_runs_real_erc_drc_and_spice_netlist(tmp_path: Path) -> None:
    adapter = KiCadAdapter(process_runner=RUNNER)
    _require_tool(adapter, "KiCad CLI")

    erc_dir = tmp_path / "erc"
    erc = adapter.run_stage(
        StageRequest("real-kicad-project", "erc", (FIXTURES / "amp.kicad_sch",), erc_dir)
    )
    assert erc.exit_code == 0, erc.stderr
    erc_report = erc_dir / "erc.json"
    erc_payload: object = json.loads(erc_report.read_text(encoding="utf-8"))
    assert erc_report.is_file() and isinstance(erc_payload, dict)

    drc_dir = tmp_path / "drc"
    drc = adapter.run_stage(
        StageRequest(
            "real-kicad-project",
            "drc",
            (PROJECT_FIXTURES / "rc.kicad_pcb",),
            drc_dir,
        )
    )
    assert drc.exit_code == 0, drc.stderr
    drc_report = drc_dir / "drc.json"
    drc_payload: object = json.loads(drc_report.read_text(encoding="utf-8"))
    assert drc_report.is_file() and isinstance(drc_payload, dict)

    netlist_dir = tmp_path / "netlist"
    netlist = adapter.run_stage(
        StageRequest(
            "real-kicad-project",
            "netlist",
            (FIXTURES / "amp.kicad_sch",),
            netlist_dir,
        )
    )
    assert netlist.exit_code == 0, netlist.stderr
    spice = netlist_dir / "netlist.cir"
    assert spice.is_file()
    assert spice.read_text(encoding="utf-8").strip().lower().endswith(".end")


def test_arduino_cli_compiles_real_fixture(tmp_path: Path) -> None:
    adapter = ArduinoAdapter(process_runner=RUNNER)
    _require_tool(adapter, "Arduino CLI")
    request = StageRequest(
        "real-arduino-project",
        "compile",
        (FIXTURES / "blink.ino",),
        tmp_path,
        params={"fqbn": "arduino:avr:uno"},
    )

    result = adapter.run_stage(request)

    compile_log = tmp_path / "arduino_compile.log"
    assert result.exit_code == 0, result.stderr
    assert result.outputs == (compile_log,)
    assert compile_log.is_file() and compile_log.stat().st_size > 0


def test_missing_tool_is_reported_without_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = LTspiceAdapter(process_runner=RUNNER)
    monkeypatch.setattr(
        adapter,
        "detect",
        lambda: (ToolInfo("ltspice", None, "missing", False),),
    )

    result = adapter.run_stage(
        StageRequest("missing-tool-project", "sim", (FIXTURES / "rc.asc",), tmp_path)
    )

    assert result.exit_code != 0
    assert not result.outputs
    assert "configure in launcher Settings" in result.stderr
