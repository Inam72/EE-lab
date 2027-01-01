"""Windows shell integration specs (context menu, eelab:// protocol, SendTo)."""

from __future__ import annotations

from pathlib import Path


def build_shell_registry_entries(cli_executable: Path) -> list[dict[str, str]]:
    """Return registry entry specifications for OpenWithEELab and eelab:// handler."""
    exe = str(cli_executable)
    return [
        {
            "key": r"HKCR\*\shell\OpenWithEELab",
            "value_name": "",
            "value": "Open with EE Lab",
        },
        {
            "key": r"HKCR\*\shell\OpenWithEELab\command",
            "value_name": "",
            "value": f'"{exe}" open "%1"',
        },
        {
            "key": r"HKCR\eelab",
            "value_name": "URL Protocol",
            "value": "",
        },
        {
            "key": r"HKCR\eelab\shell\open\command",
            "value_name": "",
            "value": f'"{exe}" uri "%1"',
        },
    ]
