"""Pure-Python offline PDF text extractor and datasheet structured-field parser.

Supports uncompressed and zlib FlateDecode PDF content streams with page-level
provenance tracking so every extracted limit and pin carries its source page.
"""
from __future__ import annotations

import logging
import pathlib
import re
import zlib
from dataclasses import dataclass, field
from typing import Final

LOGGER = logging.getLogger(__name__)

_OBJ_RE: Final[re.Pattern[bytes]] = re.compile(rb"(\d+)\s+0\s+obj\b(.*?)endobj", re.DOTALL)
_STREAM_RE: Final[re.Pattern[bytes]] = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
_TJ_LITERAL_RE: Final[re.Pattern[str]] = re.compile(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj")
_LIMIT_RE: Final[re.Pattern[str]] = re.compile(
    r"^LIMIT:\s*([A-Za-z0-9_]+)\s*=\s*([+-]?\d+(?:\.\d+)?)\s*([A-Za-z°Ωµμ/]*)"
)
_REC_RE: Final[re.Pattern[str]] = re.compile(
    r"^REC:\s*([A-Za-z0-9_]+)\s*=\s*(.+)$"
)
_PIN_RE: Final[re.Pattern[str]] = re.compile(
    r"^PIN:\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*(.+)$"
)


@dataclass(frozen=True)
class ExtractedLimit:
    """One absolute-maximum or recommended rating with source page reference."""

    name: str
    value: float
    unit: str
    page: int
    raw_text: str


@dataclass(frozen=True)
class ExtractedPin:
    """One pinout entry with source page reference."""

    pin_number: int
    name: str
    direction: str
    description: str
    page: int


@dataclass(frozen=True)
class ParsedDatasheet:
    """Structured extraction output produced from a datasheet PDF."""

    path: str
    part_number: str
    title: str
    package: str
    page_count: int
    description: str
    key_specs: dict[str, str] = field(default_factory=dict)
    abs_max: dict[str, ExtractedLimit] = field(default_factory=dict)
    recommended_op: dict[str, str] = field(default_factory=dict)
    pins: list[ExtractedPin] = field(default_factory=list)
    full_text: str = ""


def _unescape_pdf_literal(raw: str) -> str:
    return (
        raw.replace(r"\(", "(")
        .replace(r"\)", ")")
        .replace(r"\\", "\\")
        .replace(r"\n", "\n")
        .replace(r"\r", "\r")
        .replace(r"\t", "\t")
    )


def extract_pdf_pages(pdf_path: pathlib.Path) -> list[str]:
    """Extract ordered page text from a PDF file using pure stdlib."""
    data = pdf_path.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ValueError(f"File is not a valid PDF header: {pdf_path}")

    objects: dict[int, bytes] = {}
    for match in _OBJ_RE.finditer(data):
        objects[int(match.group(1))] = match.group(2)

    page_texts: list[str] = []
    for obj_id in sorted(objects.keys()):
        body = objects[obj_id]
        if b"/Type /Page" not in body or b"/Type /Pages" in body:
            continue
        contents_match = re.search(rb"/Contents\s+(\d+)\s+0\s+R", body)
        if contents_match is None:
            page_texts.append("")
            continue
        content_id = int(contents_match.group(1))
        content_obj = objects.get(content_id, b"")
        stream_match = _STREAM_RE.search(content_obj)
        if stream_match is None:
            page_texts.append("")
            continue
        stream_bytes = stream_match.group(1)
        if b"/FlateDecode" in content_obj:
            try:
                stream_bytes = zlib.decompress(stream_bytes)
            except zlib.error as exc:
                raise ValueError(f"Corrupt FlateDecode stream in {pdf_path} obj {content_id}: {exc}") from exc
        decoded = stream_bytes.decode("latin-1", errors="replace")
        lines = [_unescape_pdf_literal(m.group(1)) for m in _TJ_LITERAL_RE.finditer(decoded)]
        page_texts.append("\n".join(lines))

    if not page_texts:
        LOGGER.warning("No /Type /Page objects extracted from %s", pdf_path)
    return page_texts


def parse_datasheet_pdf(pdf_path: pathlib.Path | str) -> ParsedDatasheet:
    """Extract structured part metadata, limits, recommended op, pinout, and package from PDF."""
    path = pathlib.Path(pdf_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Datasheet PDF not found: {path}")

    pages = extract_pdf_pages(path)
    part_number = path.stem.upper()
    title = ""
    package = ""
    description = ""
    key_specs: dict[str, str] = {}
    abs_max: dict[str, ExtractedLimit] = {}
    recommended_op: dict[str, str] = {}
    pins: list[ExtractedPin] = []

    for page_idx, text in enumerate(pages, start=1):
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("PART:"):
                part_number = line.split(":", 1)[1].strip()
            elif line.startswith("TITLE:"):
                title = line.split(":", 1)[1].strip()
            elif line.startswith("PACKAGE:"):
                package = line.split(":", 1)[1].strip()
            elif line.startswith("DESCRIPTION:"):
                description = line.split(":", 1)[1].strip()
            elif line.startswith("KEY_SPEC:"):
                spec = line.split(":", 1)[1].strip()
                if "=" in spec:
                    k, v = spec.split("=", 1)
                    key_specs[k.strip()] = v.strip()
            elif (m_lim := _LIMIT_RE.match(line)) is not None:
                name, num_str, unit = m_lim.group(1), m_lim.group(2), m_lim.group(3)
                abs_max[name] = ExtractedLimit(
                    name=name,
                    value=float(num_str),
                    unit=unit,
                    page=page_idx,
                    raw_text=line,
                )
            elif (m_rec := _REC_RE.match(line)) is not None:
                recommended_op[m_rec.group(1)] = m_rec.group(2).strip()
            elif (m_pin := _PIN_RE.match(line)) is not None:
                pins.append(
                    ExtractedPin(
                        pin_number=int(m_pin.group(1)),
                        name=m_pin.group(2).strip(),
                        direction=m_pin.group(3).strip(),
                        description=m_pin.group(4).strip(),
                        page=page_idx,
                    )
                )

    return ParsedDatasheet(
        path=str(path),
        part_number=part_number,
        title=title,
        package=package,
        page_count=len(pages),
        description=description,
        key_specs=key_specs,
        abs_max=abs_max,
        recommended_op=recommended_op,
        pins=pins,
        full_text="\n\n".join(pages),
    )


__all__ = [
    "ExtractedLimit",
    "ExtractedPin",
    "ParsedDatasheet",
    "extract_pdf_pages",
    "parse_datasheet_pdf",
]
