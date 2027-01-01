from pathlib import Path

from eelab.shared.fingerprint import (
    compute_content_fingerprint,
    compute_execution_identity,
    compute_output_fingerprint,
    is_deterministic,
)


def test_content_fingerprint_stable_and_sensitive(tmp_path: Path) -> None:
    f = tmp_path / "design.kicad_sch"
    f.write_text("(kicad_sch v1)", encoding="utf-8")
    h1 = compute_content_fingerprint([f])
    h2 = compute_content_fingerprint([f])
    assert h1 == h2
    assert len(h1) == 64

    f.write_text("(kicad_sch v2)", encoding="utf-8")
    h3 = compute_content_fingerprint([f])
    assert h3 != h1


def test_content_fingerprint_order_independent(tmp_path: Path) -> None:
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("alpha", encoding="utf-8")
    b.write_text("beta", encoding="utf-8")
    assert compute_content_fingerprint([a, b]) == compute_content_fingerprint([b, a])


def test_execution_identity_changes_with_params() -> None:
    id1 = compute_execution_identity("erc", "1.0", "content1", {"strict": True})
    id2 = compute_execution_identity("erc", "1.0", "content1", {"strict": False})
    assert id1 != id2
    assert id1 == compute_execution_identity("erc", "1.0", "content1", {"strict": True})


def test_output_fingerprint_and_determinism(tmp_path: Path) -> None:
    run1 = tmp_path / "run1"
    run2 = tmp_path / "run2"
    run1.mkdir()
    run2.mkdir()
    out1 = run1 / "out.net"
    out2 = run2 / "out.net"
    out1.write_text("netlist-data", encoding="utf-8")
    out2.write_text("netlist-data", encoding="utf-8")
    fp1 = compute_output_fingerprint([out1])
    fp2 = compute_output_fingerprint([out2])
    assert fp1 == fp2
    assert is_deterministic(fp1, fp2)

    out2.write_text("netlist-data-drift", encoding="utf-8")
    fp3 = compute_output_fingerprint([out2])
    assert not is_deterministic(fp1, fp3)
