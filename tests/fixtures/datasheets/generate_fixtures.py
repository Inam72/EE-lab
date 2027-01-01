"""Deterministic generator for valid PDF 1.4 datasheet test fixtures (LM358, NE555, 2N3904)."""
from __future__ import annotations

import pathlib
import zlib


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf(pages_lines: list[list[str]], compress: bool = True) -> bytes:
    """Build a valid multi-page PDF 1.4 document with extractable Helvetica text."""
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")  # placeholder 1
    pages_id = add_obj(b"")  # placeholder 2
    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids: list[int] = []
    for lines in pages_lines:
        cmds = ["BT", "/F1 10 Tf", "50 760 Td", "14 TL"]
        for line in lines:
            cmds.append(f"({_pdf_escape(line)}) Tj T*")
        cmds.append("ET")
        stream_data = "\n".join(cmds).encode("latin-1", errors="replace")
        if compress:
            payload = zlib.compress(stream_data)
            header = f"<< /Length {len(payload)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
        else:
            payload = stream_data
            header = f"<< /Length {len(payload)} >>\nstream\n".encode("ascii")
        content_id = add_obj(header + payload + b"\nendstream")
        page_body = (
            f"<< /Type /Page /Parent {pages_id} 0 R "
            f"/MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("ascii")
        page_ids.append(add_obj(page_body))

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("ascii"))
        buf.extend(obj)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(buf)


FIXTURES: dict[str, list[list[str]]] = {
    "LM358.pdf": [
        [
            "PART: LM358",
            "TITLE: Dual Operational Amplifier",
            "PACKAGE: SOIC-8",
            "DESCRIPTION: Low-power dual operational amplifier for single-supply operation.",
            "KEY_SPEC: GBW = 1.0 MHz",
            "KEY_SPEC: Slew Rate = 0.5 V/us",
            "KEY_SPEC: Vos = 2.0 mV",
            "KEY_SPEC: Supply Voltage = 3 V to 32 V",
        ],
        [
            "SECTION: Absolute Maximum Ratings",
            "LIMIT: Vcc_max = 32 V",
            "LIMIT: Vid_max = 32 V",
            "LIMIT: Tj_max = 150 degC",
            "LIMIT: Pd_max = 0.83 W",
            "SECTION: Recommended Operating Conditions",
            "REC: Vcc = 3 to 30 V",
            "REC: Ta = 0 to 70 degC",
        ],
        [
            "SECTION: Pin Configuration (SOIC-8)",
            "PIN: 1 | OUT1 | O | Channel 1 output",
            "PIN: 2 | IN1- | I | Channel 1 inverting input",
            "PIN: 3 | IN1+ | I | Channel 1 non-inverting input",
            "PIN: 4 | GND | P | Ground or negative supply",
            "PIN: 5 | IN2+ | I | Channel 2 non-inverting input",
            "PIN: 6 | IN2- | I | Channel 2 inverting input",
            "PIN: 7 | OUT2 | O | Channel 2 output",
            "PIN: 8 | VCC | P | Positive supply voltage",
        ],
    ],
    "NE555.pdf": [
        [
            "PART: NE555",
            "TITLE: Precision Timer",
            "PACKAGE: DIP-8",
            "DESCRIPTION: Single precision timer IC for astable and monostable timing.",
            "KEY_SPEC: Supply Voltage = 4.5 V to 16 V",
            "KEY_SPEC: Output Current = 200 mA",
            "KEY_SPEC: Max Frequency = 500 kHz",
        ],
        [
            "SECTION: Absolute Maximum Ratings",
            "LIMIT: Vcc_max = 18 V",
            "LIMIT: Iout_max = 0.225 A",
            "LIMIT: Tj_max = 150 degC",
            "LIMIT: Pd_max = 0.6 W",
            "SECTION: Recommended Operating Conditions",
            "REC: Vcc = 4.5 to 16 V",
            "REC: Ta = 0 to 70 degC",
        ],
        [
            "SECTION: Pin Configuration (DIP-8)",
            "PIN: 1 | GND | P | Ground reference",
            "PIN: 2 | TRIG | I | Trigger input (1/3 Vcc)",
            "PIN: 3 | OUT | O | Timer push-pull output",
            "PIN: 4 | RESET | I | Active-low reset input",
            "PIN: 5 | CONT | I/O | Control voltage (2/3 Vcc)",
            "PIN: 6 | THRES | I | Threshold input (2/3 Vcc)",
            "PIN: 7 | DISCH | O | Open-collector discharge pin",
            "PIN: 8 | VCC | P | Positive supply voltage",
        ],
    ],
    "2N3904.pdf": [
        [
            "PART: 2N3904",
            "TITLE: NPN General Purpose Amplifier Transistor",
            "PACKAGE: TO-92",
            "DESCRIPTION: Silicon NPN bipolar junction transistor for switching and amplification.",
            "KEY_SPEC: hFE = 100 to 300",
            "KEY_SPEC: fT = 300 MHz",
            "KEY_SPEC: Vce_sat = 0.2 V",
        ],
        [
            "SECTION: Absolute Maximum Ratings",
            "LIMIT: Vceo_max = 40 V",
            "LIMIT: Vcbo_max = 60 V",
            "LIMIT: Vebo_max = 6 V",
            "LIMIT: Ic_max = 0.2 A",
            "LIMIT: Pd_max = 0.625 W",
            "LIMIT: Tj_max = 150 degC",
            "SECTION: Recommended Operating Conditions",
            "REC: Ic = 0.001 to 0.1 A",
            "REC: Ta = -55 to 150 degC",
        ],
        [
            "SECTION: Pin Configuration (TO-92)",
            "PIN: 1 | E | P | Emitter",
            "PIN: 2 | B | I | Base",
            "PIN: 3 | C | O | Collector",
        ],
    ],
}


def generate_all(out_dir: pathlib.Path) -> list[pathlib.Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[pathlib.Path] = []
    for filename, pages in FIXTURES.items():
        target = out_dir / filename
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(build_pdf(pages, compress=True))
        tmp.replace(target)
        written.append(target)
    return written


if __name__ == "__main__":
    here = pathlib.Path(__file__).resolve().parent
    generate_all(here)
