# Proposal: Add development test and quality tools

Date: 2027-01-01

## What it does

Add pytest, pytest-cov/coverage, mypy, Ruff, and pre-commit to a `dev` optional dependency group so `scripts/setup-dev.ps1` can install the repository's test, coverage, strict typing, lint, and hook-runner tools on a clean checkout.

## Why the Python standard library is insufficient

The standard library has no pytest-compatible discovery/fixture runner, coverage collector/report gate, strict static type checker, Python lint/formatter matching the repository checks, or Git hook management tool. The existing source and tests already rely on these specific tools; reimplementing them would add more maintenance and reduce consistency.

## Maintenance burden

These are development-only tools and do not enter the packaged runtime. Keep minimum compatible versions in pyproject metadata, update them deliberately, and run the full test/check suite when updating. The setup script installs the `dev` extra in the project virtual environment. `scripts/verify.ps1` will enforce the specified global and subsystem coverage thresholds.

## License

pytest, pytest-cov, mypy, Ruff, and pre-commit publish under MIT-compatible permissive terms; coverage.py is Apache-2.0. Review the metadata of resolved distributions during dependency updates; this proposal does not change the application's distribution license.

## Security record

All tools are maintained public packages and run only in the development environment. This proposal does not claim a clean vulnerability history; review PyPI/OSV advisories before upgrades, avoid executing untrusted repository hooks, and keep pre-commit hook definitions local to this repository. These tools are not loaded by the installed application at runtime.

Package references:
- https://pypi.org/project/pytest/
- https://pypi.org/project/pytest-cov/
- https://pypi.org/project/coverage/
- https://pypi.org/project/mypy/
- https://pypi.org/project/ruff/
- https://pypi.org/project/pre-commit/
- https://osv.dev/

## Removal plan

Remove the `dev` extra and setup-script installation only if pytest/coverage/mypy/Ruff/pre-commit checks are removed or replaced by owner-approved equivalent tooling. Do not remove the acceptance checks themselves to simplify setup.
