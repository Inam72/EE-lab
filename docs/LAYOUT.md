# EE Lab Repository Layout (Frozen Reference)

Layer import direction (one-way, enforced by `scripts/check_imports.py`):
`shared <- physics <- adapters <- daemon <- launcher`
(`cli` may import `daemon` and `shared`.)

```text
agents.md
pyproject.toml
docs/
  ARCHITECTURE.md
  LAYOUT.md
  STATE.txt
  plans/
    ACTIVE.md
    bit1-daemon-core.md
scripts/
  check_commit_msg.py
  check_imports.py
  check_no_print.py
  check_no_sleep.py
src/
  eelab/
    __init__.py
    shared/
      __init__.py
      fingerprint.py          # protected
      adapters/
        __init__.py
        protocols.py          # protected
    physics/
      __init__.py
      cycle/
        __init__.py
        analyze.py
    daemon/
      __init__.py
      __main__.py
      state/
        __init__.py
        schema.py             # protected
        db.py
      ipc/
        __init__.py
        security.py           # protected
        protocol.py
        server.py
        client.py
        dispatch.py
      lifecycle/
        __init__.py
        sandbox.py            # protected
        manager.py
      watcher/
        __init__.py
        usn.py
        watcher.py
      scheduler/
        __init__.py
        state_machine.py      # protected
        spawn.py
        dag.py
        scheduler.py
      stages/
        __init__.py
        base.py
        builtin.py
        real_eda.py
      mcp/
        __init__.py
        server.py
      workers/
        __init__.py
        python_worker.py
        matlab_worker.py
tests/
  fixtures/
    projects/
      rc_lowpass/
        .eelab.json
        params.toml
        pipeline.toml
        rc.asc
        rc.kicad_pcb
  e2e/
    test_real_eda_flow.py
  unit/
    daemon/
  integration/
    adapters/
      test_real_tool_execution.py
    daemon/
    scheduler/
      test_cancellation_paths.py
  step0/
```
