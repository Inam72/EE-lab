from pathlib import Path

from eelab.adapters.arduino.adapter import ArduinoAdapter
from eelab.adapters.gnuradio.adapter import GnuRadioAdapter
from eelab.adapters.kicad.adapter import KiCadAdapter
from eelab.adapters.ltspice.adapter import LTspiceAdapter
from eelab.adapters.matlab.adapter import MatlabAdapter
from eelab.adapters.python.adapter import PythonAdapter
from eelab.adapters.vscode.adapter import VSCodeAdapter
from eelab.shared.adapters.protocols import StageRequest

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def test_ltspice_full_adapter(tmp_path: Path) -> None:
    adapter = LTspiceAdapter()
    assert ".asc" in adapter.supported_extensions
    entities = adapter.parse_file(FIXTURES / "rc.asc")
    names = {e.name for e in entities}
    assert "R1" in names
    assert "C1" in names

    # Dynamic dep detection picks up .include
    req = StageRequest("p1", "sim", (FIXTURES / "rc.asc",), tmp_path)
    deps = adapter.get_dynamic_deps(req)
    assert any(p.name == "models.lib" for p in deps)
    assert "ltspice" in adapter.get_tool_identity().lower()

    # Validate output checks non-empty artifacts
    out = tmp_path / "rc.raw"
    out.write_text("Variables:\nValues:\n", encoding="utf-8")
    assert adapter.validate_output([out]).ok is True
    assert adapter.validate_output([]).ok is False


def test_kicad_full_adapter(tmp_path: Path) -> None:
    adapter = KiCadAdapter()
    assert ".kicad_sch" in adapter.supported_extensions
    assert ".kicad_pcb" in adapter.supported_extensions
    sch_entities = adapter.parse_file(FIXTURES / "amp.kicad_sch")
    assert any(e.name == "R1" for e in sch_entities)
    pcb_entities = adapter.parse_file(FIXTURES / "amp.kicad_pcb")
    assert any(e.entity_type == "footprint" for e in pcb_entities)
    assert "kicad" in adapter.get_tool_identity().lower()


def test_arduino_full_adapter() -> None:
    adapter = ArduinoAdapter()
    assert ".ino" in adapter.supported_extensions
    entities = adapter.parse_file(FIXTURES / "blink.ino")
    names = {e.name for e in entities}
    assert "setup" in names
    assert "loop" in names
    assert "arduino" in adapter.get_tool_identity().lower()


def test_other_builtin_adapters_discover() -> None:
    for cls in (MatlabAdapter, GnuRadioAdapter, VSCodeAdapter, PythonAdapter):
        adapter = cls()
        infos = adapter.detect()
        assert len(infos) == 1
        assert infos[0].name
