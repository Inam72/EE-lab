from pathlib import Path

from eelab.adapters.arduino.adapter import ArduinoAdapter
from eelab.adapters.base import verify_file_loaded_by_marker
from eelab.adapters.kicad.adapter import KiCadAdapter
from eelab.adapters.ltspice.adapter import LTspiceAdapter
from eelab.shared.adapters.protocols import FileLoadStatus


def test_lifecycle_probes_for_core_three_tools() -> None:
    for adapter, name in (
        (LTspiceAdapter(), "ltspice"),
        (KiCadAdapter(), "kicad"),
        (ArduinoAdapter(), "arduino"),
    ):
        probe = adapter.probe_lifecycle(name)
        assert probe.tool_name == name
        assert probe.process_behavior
        assert probe.window_behavior
        assert probe.document_behavior
        assert probe.file_open_mechanism
        assert 0.0 <= probe.focus_success_rate <= 1.0


def test_verify_file_loaded_never_uses_title_only(tmp_path: Path) -> None:
    f = tmp_path / "design.asc"
    f.write_text("Version 4", encoding="utf-8")
    # Missing explicit evidence -> inconclusive (not title-only / mtime-only)
    assert verify_file_loaded_by_marker(f, open_handles=()) == FileLoadStatus.INCONCLUSIVE
    # Matching resolved path in open handle list -> verified
    assert verify_file_loaded_by_marker(f, open_handles=(f.resolve(),)) == FileLoadStatus.VERIFIED
    # Non-existent file -> unknown
    missing = tmp_path / "missing.asc"
    assert verify_file_loaded_by_marker(missing, open_handles=()) == FileLoadStatus.UNKNOWN
