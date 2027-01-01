"""Theme, DPI, high-contrast, and animation timing constants for eelab-ui."""

from __future__ import annotations

import logging
import os

from eelab.launcher.contracts import BadgeState, ThemeMode

logger = logging.getLogger(__name__)

# UI contract: 150ms hover fade, 200ms toast slide. Nothing else. No sound.
HOVER_FADE_MS: int = 150
TOAST_SLIDE_MS: int = 200

BADGE_COLORS: dict[BadgeState, str] = {
    "fresh": "#22c55e",    # green
    "stale": "#eab308",    # yellow
    "failed": "#ef4444",   # red
    "never": "#9ca3af",    # grey
    "unknown": "#6b7280",  # muted grey
}


def is_windows_high_contrast() -> bool:
    """Detect Windows high-contrast mode via SPI_GETHIGHCONTRAST when on Windows."""
    if os.name != "nt":
        return False
    import ctypes

    class _HighContrast(ctypes.Structure):
        _fields_ = [
            ("cbSize", ctypes.c_uint),
            ("dwFlags", ctypes.c_uint),
            ("lpszDefaultScheme", ctypes.c_wchar_p),
        ]

    spi_gethighcontrast = 0x0042
    hcf_highcontraston = 0x00000001
    hc = _HighContrast()
    hc.cbSize = ctypes.sizeof(_HighContrast)
    ok = ctypes.windll.user32.SystemParametersInfoW(  # type: ignore[attr-defined]  # Windows-only branch
        spi_gethighcontrast, hc.cbSize, ctypes.byref(hc), 0
    )
    if not ok:
        logger.warning("SystemParametersInfoW(SPI_GETHIGHCONTRAST) returned false")
        return False
    return bool(hc.dwFlags & hcf_highcontraston)


def dpi_scale_px(base_px: int, scale_factor: float) -> int:
    """Scale a pixel metric safely for 100%/150%/200% DPI factors."""
    clamped = max(1.0, scale_factor)
    return max(1, round(base_px * clamped))


def build_palette_stylesheet(theme: ThemeMode = "dark", *, high_contrast: bool = False) -> str:
    """Return the QSS stylesheet for dark (default), light, or high-contrast mode."""
    if high_contrast:
        bg = "#000000"
        surface = "#000000"
        fg = "#ffffff"
        muted = "#ffff00"
        border = "#ffffff"
        accent = "#1aebff"
        accent_fg = "#000000"
    elif theme == "light":
        bg = "#f8fafc"
        surface = "#ffffff"
        fg = "#0f172a"
        muted = "#475569"
        border = "#cbd5e1"
        accent = "#2563eb"
        accent_fg = "#ffffff"
    else:
        bg = "#0f1115"
        surface = "#181b22"
        fg = "#e5e7eb"
        muted = "#9ca3af"
        border = "#2d3340"
        accent = "#3b82f6"
        accent_fg = "#ffffff"

    return f"""
    QMainWindow, QWidget {{
        background-color: {bg};
        color: {fg};
        font-family: "Segoe UI", "Inter", sans-serif;
        font-size: 13px;
    }}
    QLineEdit#searchInput, QLineEdit#paletteInput {{
        background-color: {surface};
        color: {fg};
        border: 1px solid {border};
        border-radius: 6px;
        padding: 8px 12px;
        font-size: 14px;
    }}
    QLineEdit#searchInput:focus, QLineEdit#paletteInput:focus {{
        border: 1px solid {accent};
    }}
    QFrame#toolTile, QFrame#projectCard, QFrame#inlinePanel, QFrame#actionStrip, QFrame#settingsPanel {{
        background-color: {surface};
        border: 1px solid {border};
        border-radius: 8px;
    }}
    QLabel#sectionHeader {{
        color: {muted};
        font-weight: 600;
        font-size: 11px;
        letter-spacing: 0.06em;
    }}
    QPushButton {{
        background-color: {surface};
        color: {fg};
        border: 1px solid {border};
        border-radius: 5px;
        padding: 5px 10px;
    }}
    QPushButton:hover {{
        border-color: {accent};
    }}
    QPushButton:disabled {{
        color: {muted};
        border-style: dashed;
    }}
    QPushButton#primaryButton {{
        background-color: {accent};
        color: {accent_fg};
        border-color: {accent};
        font-weight: 600;
    }}
    QFrame#toastBanner {{
        background-color: {surface};
        border: 1px solid {accent};
        border-radius: 6px;
    }}
    QFrame#contextualPill {{
        background-color: {surface};
        border: 1px solid {accent};
        border-radius: 12px;
    }}
    """
