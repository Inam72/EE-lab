# EE LAB — AGENT RULES v1

This file is the contract. Every agent reads it before touching the repo.
Rules are numbered. If a rule is broken, the work is rejected — no exceptions,
no "we'll fix it later". If you cannot cite the rule you are following, you
are not following it.

Read order, every session, without exception:
  1. This file, top to bottom.
  2. docs/STATE.txt (if it exists) — the recovery ledger.
  3. docs/plans/ACTIVE.md (if it exists) — the current task plan.
  Then act. If any of (2) or (3) is missing, the previous session died
  mid-task: follow RECOVERY below before writing a single line.

---

## 0. WHAT THIS PROJECT IS (so you don't build the wrong thing)

EE Lab is an engineering workflow operating layer for Windows. It is NOT a
launcher with a browser UI, NOT a web app, NOT a cloud service, NOT an AI
product.

Non-negotiables baked into the architecture:
  - Native PySide6 window. No browser, no WebView, no localhost HTTP server.
  - No TCP port is ever bound. IPC is a Windows named pipe.
  - Offline by default. The daemon never initiates network activity.
  - Deterministic. No LLM in the product path.
  - Python 3.14 primary, 3.13 fallback.
  - Two databases: launcher.db (launcher-owned) and daemon.db (daemon-owned).
    The launcher must work when the daemon is dead.
  - The artifact graph (content hash → execution identity → output hash) is
    the core. Hash-tied badges. Never show "pass" on stale inputs.

If a task would violate any of the above, STOP and ask. Do not "improve"
the architecture. It was argued to death already.

---

## 1. THE HARD RULES

**H1 — Tests first, code second.**
For any new behaviour: the test file exists before the implementation file,
the test FAILS before the implementation exists, the test PASSES after.
No "add tests later". No PR without tests. Bug fixes include a test that
reproduces the bug before the fix.

**H2 — No new dependencies without a proposal.**
No edits to requirements.txt / pyproject.toml deps without a file at
docs/proposals/PROPOSAL-YYYY-MM-DD-topic.md covering: what it does, why
stdlib can't, maintenance burden, license, security record, removal plan.
No proposal → no dependency.

**H3 — Protected files are the owner's, not yours.**
Do not commit changes to any of:
  src/eelab/daemon/ipc/security.py
  src/eelab/daemon/lifecycle/sandbox.py
  src/eelab/shared/fingerprint.py
  src/eelab/daemon/state/schema.py
  src/eelab/launcher/db/schema.py
  src/eelab/shared/adapters/protocols.py
  src/eelab/daemon/scheduler/state_machine.py
  tests/step0/
  .pre-commit-config.yaml
  scripts/check_imports.py
  scripts/check_no_print.py
  scripts/check_no_sleep.py
  scripts/check_commit_msg.py
If a change is genuinely needed: write a proposal, stop, wait for the owner.

**H4 — No silent fallbacks.**
`except: pass`, `except Exception: pass`, catch-and-return-None when None is
not a documented valid return, catch-and-log-at-debug — all forbidden.
Handle explicitly or let it propagate. A crash tells you what's wrong; a
silent fallback hides it for a year.

**H5 — One concern per PR. No drive-by fixes.**
If the title has "and" in it, split the PR. If you notice an unrelated bug,
write "noticed, not fixed" in the description or open an issue. Do not fix it
in this PR.

**H6 — Stop and ask when uncertain.**
Ambiguous task, protected file, new dependency, need to modify an existing
test to pass (RED FLAG), public interface change, scope unclear → STOP, ask
ONE question, wait. "Best guess and proceed" is forbidden.
"I'll try this and we'll fix it later" is forbidden.

**H7 — The Step 0 gate is sacred.**
tests/step0/ is the contract with the user: daemon idle RAM ≤ 40 MB, idle
CPU ≤ 1%, daemon start ≤ 300 ms, cold app ≤ 2000 ms p50, warm launcher ≤ 200
ms p50, pipe DACL denies other users, Job Object kills children, audit log is
append-only. If a change breaks a Step 0 test: the change is rejected. Never
"fix" Step 0 to match the change. Never skip it. Never lower a budget.

**H8 — Never force-push. Never --no-verify.**
No `git push --force`. No `git commit --no-verify`. No `git push --no-verify`.
If a hook is failing, fix the issue or ask. Bypassing a hook defeats every
guard in this file. If a hook is genuinely wrong: proposal, not bypass.

**H9 — No touching user state.**
Do not delete or modify %USERPROFILE%\ee-lab\, any .eelab.json outside
tests/fixtures/, any user's pipeline.toml, any file in tests/step0/fixtures/.
Do not kill a running user process. Use fixtures. If a test needs real state,
ask the human to set it up.

**H10 — No secrets, ever.**
No API keys, tokens, passwords, real .env values, private keys, connection
strings. If a test needs a secret, the human provides it via environment
variable. If you commit one by accident: tell the human IMMEDIATELY, rotate,
do not try to hide it.

---

## 2. CODE RULES (enforced by pre-commit hooks)

**C1 — No `print()` in src/.** Use `logging.getLogger(__name__)`.
   Enforced: scripts/check_no_print.py
**C2 — No `time.sleep()` in src/.** Use threading.Event.wait(timeout) or
   asyncio.sleep() in async context. Enforced: scripts/check_no_sleep.py
**C3 — No hardcoded paths in src/.** Use Path.home(), os.environ,
   Path(__file__).parent, or app_config.paths. No C:\Users\... or D:\... .
**C4 — Full type annotations everywhere.** mypy --strict is enforced in
   pre-commit. No Any without a justifying comment. No # type: ignore without
   a reason. No # noqa without a reason.
**C5 — Layer import direction is one-way:**
   shared ← physics ← adapters ← daemon ← launcher
   shared imports nothing internal. physics imports shared only. adapters
   import physics+shared. daemon imports adapters+physics+shared. cli imports
   daemon+shared. launcher imports daemon+adapters+physics+shared. Nobody
   imports launcher except tests and cli.
   Enforced: scripts/check_imports.py
**C6 — Repo layout is frozen.** See docs/LAYOUT.md. Files outside the layout
   fail tests/unit/test_layout.py.
**C7 — Every TODO carries: owner (@user), removal condition, issue number.**
   Example: `# TODO(@cbm): remove when #456 (real IPC auth) lands`.
**C8 — Every @pytest.mark.skip carries: reason, owner, issue number.**
**C9 — All subprocess creation goes through scheduler/spawn.py only.**
   Shell=False, argv list, never string interpolation. No shell interpretation.
**C10 — Security claims must stay honest.** Python audit hooks are
   DETERRENCE, not a sandbox. Same-user processes are NOT contained and NOT
   authenticated. The audit log is accountability, not tamper-proof evidence.
   Do not upgrade these claims in code comments or docs.

---

## 3. THE ATOMIC FILE PROTOCOL (this is what makes interruptions harmless)

**A1 — Atomic writes only.**
  Prepare the complete content in memory → write to `path.tmp` → rename to
  target path. Never write directly to the target. Never stream into the
  target in a way it can end up half-written.
  Python: `tmp = p.with_suffix(p.suffix + ".tmp"); tmp.write_text(s); tmp.replace(p)`

**A2 — One file at a time.**
  Do not start file B until file A is complete and recorded in STATE.txt.
  Sequential, atomic, verified. Never two half-done files.

**A3 — Plan before you write.**
  Before any code: write docs/plans/<task>.md with GOAL, FILES TO TOUCH, ORDER,
  TESTS, RISKS, ROLLBACK. Copy it to docs/plans/ACTIVE.md.
  No plan → no code. The plan is the recovery source.

**A4 — STATE.txt is the recovery ledger.**
  Location docs/STATE.txt. Append-only: `<ISO ts> | <event> | <item> | <status>`
  Update after every completed atomic operation. Never edit old lines.
  Events: PLAN / FILE STARTED / FILE COMPLETE / TEST / VERIFY / COMMIT / ABANDON.

**A5 — No orphan markers in code.**
  No "# continue below", "# resume here", "# TODO: continue", or any comment
  implying the file is unfinished.

**A6 — Delete, don't resume.**
  If a file exists but is not marked COMPLETE in STATE.txt: delete it, mark it
  not-done, rewrite it fresh from the plan. Partial files are landmines —
  even ones that look complete.

**A7 — Commits are complete units.**
  Working directory may be WIP. Commits may not. Never commit a task that is
  not complete, tested and verified. No "save progress" commits.

---

## 4. RECOVERY (if you opened this mid-task, or the previous session died)

1. Read this file top to bottom. Do not skim.
2. Read docs/STATE.txt. Find the last events.
3. Read docs/plans/ACTIVE.md.
4. Any item marked STARTED with no COMPLETE → DELETE that file. Do not resume.
5. Update STATE.txt: mark the deleted item not-done.
6. Resume from the plan, at the first not-COMPLETE item.
7. If a test was left failing, run pytest first to see the true state before
   changing anything.

If you are running out of context/limits: finish the current atomic write,
append a STATE.txt line, do NOT start a new file, do NOT commit. Stop cleanly.

---

## 5. COMMITS AND PRs

Commit format (enforced by scripts/check_commit_msg.py):
  <type>(<scope>): <subject>
  type = feat|fix|docs|style|refactor|test|chore|perf|build|ci|revert
  scope = daemon|launcher|physics|adapters|shared|cli|tests|docs|deps
  subject = imperative, lowercase, ≤72 chars, no trailing period
  No "fix stuff", no "wip", no "done".

Every PR description has these five sections — missing any = rejected:
  ## What   (one sentence)
  ## Why    (one sentence)
  ## Tests  (links)
  ## Risks  (what could go wrong)
  ## Rollback (usually git revert <sha>)

Before committing, run and pass all of:
  pytest
  pre-commit run --all-files
  pwsh scripts/verify.ps1
And check: the diff touches only files in the plan; STATE.txt says COMPLETE;
no orphan markers; no new TODOs without owner/issue; Step 0 still passes.

---

## 6. WHEN STUCK

Level 1 — investigate for 5 minutes: read code, read docs, search tests, try
          one small experiment.
Level 2 — write docs/proposals/PROPOSAL-<date>-<topic>.md: what's blocking,
          what was tried, options, recommendation. Return control to human.
Level 3 — human decides. Agent resumes.

Never: guess and hope; workaround that changes behaviour; skip a test to
unblock a merge; comment out code; force-push; --no-verify.

---

## 7. THE SIX THAT MATTER MOST

1. Tests first.
2. No protected files.
3. No new dependencies without a proposal.
4. No silent fallbacks.
5. No unrelated changes.
6. Stop and ask when uncertain.

Break any of these six → work rejected. No exceptions.
