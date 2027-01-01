# TASK: bit3-physics
STARTED: 2027-01-01T16:26:11Z
GOAL: Implement the deterministic, offline Bit 3 physics judgment layer under src/eelab/physics/ with TOML constants, 100+ cited equations across 14 domains, pattern recognition, lint rules, synthesis, datasheets.db FTS5 + PDF extractor, and cycle analyzer adhering strictly to agents.md and EE LAB Hard Rules v1.

## FILES TO TOUCH
1. docs/plans/bit3-physics.md — task plan
2. docs/plans/ACTIVE.txt — active plan pointer
3. tests/unit/physics/test_core.py — tests first for units, tolerance, evaluator
4. src/eelab/physics/__init__.py — public Python API exports
5. src/eelab/physics/units.py — SI dimensional analysis & engineering notation
6. src/eelab/physics/tolerance.py — tolerance parsing, E-series snapping, interval & RSS propagation
7. src/eelab/physics/evaluator.py — safe AST expression evaluator (no eval, no network)
8. src/eelab/physics/constants/*.toml & __init__.py — 6 constant tables
9. src/eelab/physics/equations/*.toml & __init__.py & verify.py — 118 cited equations across 14 domains + verifier
10. tests/unit/physics/equations/test_equations.py — forward, backward, domain, unit, citation tests
11. tests/unit/physics/patterns/test_patterns.py — recognizer tests (positive + negative)
12. src/eelab/physics/patterns/__init__.py — SPICE netlist parser + graph pattern matcher
13. tests/fixtures/datasheets/generate_fixtures.py & *.pdf — 3 valid PDF fixtures (LM358, NE555, 2N3904)
14. tests/unit/physics/datasheets/test_datasheets.py — PDF extraction, confirm/reject/correct, FTS5 tests
15. src/eelab/physics/datasheets/__init__.py, pdf_parser.py, db.py — offline PDF parser + datasheets.db
16. tests/unit/physics/lint/test_lint.py — pass, fail, boundary fixtures per rule
17. src/eelab/physics/lint/__init__.py, rules.py — lint engine & rule registry
18. tests/unit/physics/synth/test_synth.py — synthesis tests
19. src/eelab/physics/synth/__init__.py — reverse synthesis procedures
20. tests/fixtures/circuits/* — canonical netlists + sim outputs
21. tests/integration/physics/test_cycle_analyze.py — cross-validation & honesty rule tests
22. src/eelab/physics/cycle/__init__.py, sim_parser.py, analyze.py — offline sim parser & report orchestrator

## ORDER
Strictly sequential as numbered above. Tests before implementation for each sub-module. Every write atomic (.tmp -> rename). Update docs/STATE.txt after every file.

## TESTS
- python3 -m unittest discover -s tests/unit/physics -t . -v
- python3 -m unittest discover -s tests/integration/physics -t . -v
- python3 -m eelab.physics.equations.verify (sets verified=true and verified_at_commit)
- Offline guard test: verify zero network/print/sleep/except:pass patterns in src/eelab/physics/

## CONSTRAINTS & RISKS
- Environment runs Python 3.11.2 stdlib only (no pip/pytest/pint/sympy/scipy/spicelib/pdfplumber).
- All modules implemented with pure Python stdlib so every test executes and passes deterministically without adding dependencies (H2) or faking test results.
- Strictly touches only Bit 3 paths (src/eelab/physics/, tests/*/physics/, tests/fixtures/{circuits,datasheets}/, docs/). Does not modify web template files or protected H3 files.

## ROLLBACK
Delete src/eelab/physics/, tests/unit/physics/, tests/integration/physics/, tests/fixtures/circuits/, tests/fixtures/datasheets/, docs/plans/bit3-physics.md, docs/plans/ACTIVE.txt.
