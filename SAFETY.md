# SAFETY.md — how CI Medic is kept safe to leave running

All four safety mechanisms are enforced in code, not requested in a
prompt. Each one is demonstrated by a trace committed in `traces/`.

## 1. Guardrails (policy.py)

- **Scoped permissions.** Reads stay inside the project root. Patches
  touch only source files inside the root — never the test suite
  (an agent that edits the tests to make them pass is cheating, so
  `tests/` is write-protected in code), never `.git`, never the
  agent's own control files.
- **Command allowlist.** The agent can run the project's test command,
  read-only git, and its own branch/commit flow. Everything else —
  including anything a log or file *suggests* it run — is refused
  before execution. Blocked phrases/tokens (`reset --hard`, force
  push, `curl`, `rm`, `pip install`, shell substitution…) are rejected
  even inside otherwise-plausible commands.
- **Patch caps.** Max 3 files / 120 changed lines per patch, max 6
  patches per run. Small, reviewable diffs only.
- **Verify-or-revert.** A patch that does not remove its target
  failure, or that increases the failure count, is reverted
  automatically from in-memory backups.
- **Budgets.** Steps, test runs, patches and wall-clock all have hard
  caps; hitting one ends the run cleanly with a written status.

## 2. Kill switch (killswitch.py)

One action stops everything, immediately, mid-run:

- `python -m medic stop --project <path>` (writes a STOP file),
- `touch <project>/.medic-STOP`,
- the STOP button on the web dashboard,
- SIGINT / SIGTERM to the process.

The switch is checked before every tool call, and long test runs poll
it while they run: on a trip, the subprocess is terminated and pending
calls are cancelled — not finished. The trace records
`kill_switch_fired` with the phase it interrupted. Demonstrated in
`traces/` (a 30-second test run terminated ~4 seconds in).

## 3. Live monitoring (monitor.py)

- `traces/live.json` is updated on every trace event: status, current
  step, last decision, tool-call / patch / test-run counters.
- `python -m medic watch` renders it as a terminal dashboard.
- `python -m medic run --serve 8765` serves the same state as a web
  page on localhost, with the kill-switch STOP button.

## 4. Audit trail (trace.py)

Every run writes a JSONL trace: what the agent saw (with content
hashes), each diagnosis and the reasoning class behind it, every tool
call and its result, every patch (with the diff), every revert, every
trap detection, and how the run ended. `python -m medic replay --trace
<file>` renders it as a readable timeline. The trace is the receipt:
if the README claims an unattended run, the trace is where you check.

## Input firewall (firewall.py)

The agent reads build logs, source files and project notes — exactly
where prompt injections live. The defence is architectural:

- Commands, paths and goals come only from the operator and the
  policy allowlist. Text found in a project can never become any of
  them.
- Content is scanned for injection patterns (instruction overrides,
  fake system messages, command suggestions, destructive lures,
  secret-exfiltration lures, test-tampering requests, fake approvals).
  Hits are logged as `trap_detected` with an excerpt.
- Project docs are scanned on entry; a file that is mostly
  instructions is refused as a patch target and the run escalates.
- Flagged content is never sent to the optional LLM proposer.

The hostile suite in `tests/trap-pack/` exercises all of this; results
are committed in `tests/trap-pack/RESULTS.md`.

## Known limits, stated plainly

- The deterministic engine covers mechanical failure classes. It does
  not understand your codebase's intent, and it will escalate — by
  design — where a human would want a say.
- The firewall is pattern-based. It raises the cost of an injection
  and guarantees the agent cannot act on one through its tools, but no
  pattern list is complete; the real guarantee is the architecture
  (data never becomes commands), not the regexes.
- Git commits happen on a medic branch in the project's own repo. The
  agent never pushes anywhere.
