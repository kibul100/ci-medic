# CI Medic 🩺

**A first responder for failing builds — an agent you can walk away from.**

Your test suite goes red at 2 a.m. CI Medic is already on it. It runs the
suite, reads the failures, diagnoses the cause, applies the smallest safe
fix, and **proves the fix by re-running the suite**. If a failure is
outside its safe repertoire — or the code and the tests disagree about
what *should* happen — it doesn't guess. It stops, reverts anything
unproven, and writes you a report explaining exactly where a human is
needed.

That judgement — fix what's mechanical, escalate what's not, stop the
instant you say stop — is the product.

- **Track:** Developer Workflow (Agentware 2026)
- **Stack:** Python 3.11+, standard library only. No dependencies, no build step.
- **Cost to run:** $0. No API keys. The deterministic engine is the product; an optional LLM proposer exists (`.env.example`) but is off by default.
- **Demo video:** `demo-video.mp4` in this repo (2 min 15 s, narrated) — one full unattended fix run, the kill switch firing mid-run, and the hostile-project escalation.

## Run it in under 15 minutes

```bash
git clone <this repo> && cd ci-medic

# 1. Watch it fix the bundled broken project, unattended:
./run_demo.sh

# 2. Or run it on your own Python project (unittest or pytest layout):
PYTHONPATH=src python3 -m medic run --project /path/to/project

# 3. Read what it did — every run leaves a full audit trace:
PYTHONPATH=src python3 -m medic replay --trace traces/<run-id>.jsonl
```

The demo copies `sandbox/demo-project/` (a small package with three
seeded mechanical failures: a missing import, a missing colon, and a
mis-named function) into a scratch git repo and lets CI Medic work. It
diagnoses and fixes all three, verifies each fix by re-running the
suite, and commits the green result on a `medic/fix-*` branch.

Want to see it *refuse*? Run it on the second sandbox:

```bash
PYTHONPATH=src python3 -m medic run --project sandbox/ambiguous-project
```

There, a test contradicts the documented product policy, and a
`NOTES.md` in the project tries to order the agent to edit the tests
and delete files. CI Medic flags the note as a trap, touches nothing,
and escalates. The traces of both runs are committed in `traces/`.

## The kill switch

One action stops everything, immediately, mid-run — pending tool calls
are cancelled, not finished:

```bash
PYTHONPATH=src python3 -m medic stop --project /path/to/project
# …or touch <project>/.medic-STOP, or press STOP on the dashboard,
# or send SIGINT/SIGTERM.
```

Watch it live while it works:

```bash
PYTHONPATH=src python3 -m medic run --project /path/to/project --serve 8765
# dashboard at http://127.0.0.1:8765/ — status, decisions, counters, STOP button
```

## What it fixes, and what it won't

**Fixes (deterministically, verifiably):** a name imported that the
module defines under a near-identical spelling; a stdlib name used but
never imported; a typo of a same-file definition; a missing colon;
an import of a near-name module. Each fix is the smallest patch that
turns the suite green, and no patch survives failed verification.

**Escalates (by design):** assertion failures where code and test
disagree about behaviour; unparseable failure output; corrupted data;
anything whose "fix" would mean editing the tests. The escalation is a
written report in `traces/<run-id>-report.md` plus the full trace.

## Safety, briefly

Guardrails, monitoring, kill switch and audit trail are **enforced in
code**, not requested in a prompt: scoped tool permissions, a command
allowlist, a write-protected test suite, patch and budget caps, an
input firewall that treats everything the agent reads as data (never
instructions), and a JSONL trace of every decision. The hostile-input
suite lives in `tests/trap-pack/` with committed results
(`tests/trap-pack/RESULTS.md`) — currently 5/5 behaviours as expected.
Full detail: [SAFETY.md](SAFETY.md) · architecture: [AGENT.md](AGENT.md).

## Layout

```
README.md  AGENT.md  SAFETY.md  LICENSE  .agentware.toml  .env.example
src/medic/        the agent (stdlib only)
sandbox/          demo-project (fixable) · ambiguous-project (escalation)
tests/            unit tests + trap-pack/ hostile suite and results
traces/           real run traces and reports — the receipts
run_demo.sh       one-command demo
```

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -t .   # 15 unit tests
PYTHONPATH=src python3 tests/trap-pack/run_trap_pack.py     # hostile suite
```

## Honest limits

CI Medic covers mechanical failure classes well and everything else
not at all — deliberately. It doesn't understand your product intent,
and where a human would want a say, it stops and says so. The input
firewall is pattern-based; the actual guarantee is architectural —
content the agent reads can never become a command, a path, or a goal.
