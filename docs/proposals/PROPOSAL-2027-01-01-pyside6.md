# Proposal: Add PySide6 for the native launcher

Date: 2027-01-01

## What it does

Add the official PySide6 Qt bindings as the launcher's runtime GUI dependency (`PySide6>=6.12.1,<7`). The joined branch imports PySide6 for its native Qt window, widgets, palette, and launcher tests; the untouched combined pytest baseline cannot collect those tests without it.

## Why the Python standard library is insufficient

The standard library has no native Qt widget toolkit or PySide-compatible signal/event-loop layer. Replacing this dependency would mean redesigning the UI and violate the project's frozen native PySide6 architecture.

## Maintenance burden

PySide6 includes large platform-specific Qt binaries, needs compatible Windows wheels for the supported Python versions, and requires routine Qt security-advisory review. Setup/CI must install from the official PyPI project and verify the interpreter/wheel combination; no Qt modules beyond the UI need be imported.

## License

PyPI identifies PySide6 as available under LGPLv3, GPLv2, GPLv3, or a commercial Qt license. Distribution must comply with the selected license; use of a PyPI wheel alone does not waive those obligations. Confirm the project's distribution model before shipping a bundled product.

## Security record and mitigation

The Qt security advisory list reports CVE-2026-149259 affecting Qt Framework 6.9.0 through 6.12.1, with fixes listed for 6.12.2 and 6.13.0. PyPI currently reports 6.12.1 as the latest release. This app is offline, does not create network listeners, and will not use Qt Remote Objects or Qt Interface Framework; that reduces exposure but does not remove the package-level advisory. Keep the lower bound current and update to the first patched PySide6 release as soon as PyPI publishes it; review the official advisory page before release.

Sources:
- https://pypi.org/project/PySide6/
- https://www.qt.io/security-advisories

## Removal plan

Remove PySide6 from `pyproject.toml` and delete the Qt launcher only if the owner approves replacing the native PySide6 UI with another architecture. Do not silently substitute a web UI or weaken the native-window contract.

## Decision

Proposed for this integration because the source and contract already require PySide6. The current known advisory is documented and the app does not use the affected remote-object/interface-framework features. Reassess before public distribution and upgrade as soon as the patched release is available.
