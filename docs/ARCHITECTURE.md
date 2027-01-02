# Runtime Architecture

EE Lab runs as a native Windows application with a daemon and a launcher. The
daemon owns stage execution and `daemon.db`; the launcher owns its own database
and consumes daemon status over the named pipe. The daemon does not bind a TCP
port.

## Stage execution and artifact state

The scheduler fingerprints stage inputs and execution parameters, creates a
run-scoped staging directory under `out/.gens`, and invokes an executor. A
successful run commits a generation with its run ID, input fingerprint,
execution identity, output fingerprint, and determinism flag. When configured
with an output root, the scheduler also atomically publishes each output to
`out/<stage>/` after successful execution.

The database schema names the generation reference `stage_generations.run_id`
and the stage status reference `stage_status.last_run_id`. A status with
`state = SUCCEEDED` and `stale = 0` is current while the daemon is online. The
launcher maps that successful current state to the green `fresh` badge. Its
read-only offline snapshot deliberately maps a previous success to `unknown`,
because inputs could have changed while the daemon was offline.

## Cancellation paths

Cancellation has two execution paths. Native subprocess stages and Python
warm-worker stages do not share a cancellation transport:

### Native subprocess stages

LTspice, KiCad, and Arduino run under the daemon's injected process runner.
The daemon records the process and Windows Job Object handles by run ID. A
cancel request marks the run `CANCELLED_REQUESTED`, then the daemon calls
`TerminateJobObject` directly in-process; it does not send a warm-worker pipe
message. It waits up to five seconds for the process handle, escalates to
`TerminateProcess` if needed, and waits again. The scheduler removes the
run-scoped staging directory only after cancellation completes.

### Python warm-worker stages

The persistent Python worker uses a line-oriented stdio protocol. The daemon
sends `{"cmd":"cancel","run_id":"..."}` to the worker's stdin. The worker
signals its active child and terminates that child's Job Object through its
own run-ID process registry. The daemon waits for the worker's stage result;
the worker remains alive and can run another stage. The scheduler then records
`CANCELLED` and removes that run's staging directory.

### Completion race

If a stage exits with code zero after cancellation was requested, completion
wins: the scheduler commits the generation and records `SUCCEEDED`. A
non-zero exit after the request records `CANCELLED`. This is the state-machine
contract; a cancellation request alone does not imply that the stage was
cancelled.

## Process and security boundary

All subprocess creation goes through `daemon/scheduler/spawn.py` with argv
arrays and shell interpretation disabled. Windows Job Objects are used to
terminate the stage process tree; they are not a security sandbox. Python
audit hooks are deterrence, not containment or authentication. Same-user
processes are not contained or authenticated, and audit records are not
tamper-proof evidence.
