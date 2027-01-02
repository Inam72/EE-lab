# Proposal: use spicelib for LTspice RAW parsing

Date: 2027-01-02

## What it does

Add spicelib 1.6.6 or newer, below 2.0, to the optional `eda` dependency group. The parse stage will use `spicelib.RawRead` to read the real LTspice `.raw` artifact and serialize selected waveform arrays to `.npz`.

## Why the standard library is insufficient

The standard library has no LTspice RAW reader or NumPy archive writer. EE Lab has an existing parser for a subset of ASCII RAW data, but it does not cover LTspice's binary output or provide the required spicelib-backed parse stage.

## Maintenance burden

The dependency is an upstream-maintained SPICE toolchain with a public GitHub repository and active releases. It adds five declared dependencies in the 1.6.6 PyPI metadata (`clipin`, `matplotlib`, `numpy`, `psutil`, and `scipy`), so the full optional extra is materially larger than a RAW-only parser. Keep use isolated to the EDA parse stage and re-evaluate if this grows into a default install requirement.

## License

PyPI declares GPL-3.0. Distributing EE Lab together with this dependency may create copyleft obligations; keep it optional and do not bundle it into a standalone product without the project owner's license review.

## Security record and version constraint

GitHub published GHSA-2x85-3pjc-7c9w on 2027-01-01 for QSPICE `.qraw` alias evaluation through Python `eval`, affecting versions 1.5.0 through 1.6.5. The advisory's metadata says "Patched versions: None" while its remediation text says to update to 1.6.6 or higher. The 1.6.6 source imports `safe_eval` for alias formulas, but the advisory discrepancy remains a risk. Require at least 1.6.6, never parse QSPICE `.qraw` in this flow, and treat any untrusted waveform as untrusted input.

Sources:
- https://pypi.org/project/spicelib/1.6.6/
- https://github.com/nunobrum/spicelib/security/advisories/GHSA-2x85-3pjc-7c9w
- https://github.com/nunobrum/spicelib/releases/tag/1.6.6
- https://raw.githubusercontent.com/nunobrum/spicelib/1.6.6/spicelib/raw/plot_data.py

## Removal plan

Replace the EDA parse stage with a project-maintained binary LTspice RAW parser and `.npz` writer. Remove spicelib and its EDA-only dependency group, then retain the real-tool fixture flow as regression coverage.
