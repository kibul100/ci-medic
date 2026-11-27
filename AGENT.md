# AGENT.md — CI Medic

**Track:** Developer Workflow
**One-line pitch:** A first responder for failing builds that fixes the safe failures, proves every fix by re-running the suite, and stops — cleanly, in writing — when a failure needs a human.

## The job

A test suite goes red. CI Medic is the on-call you can walk away from:

1. **Observe** — run the suite, read the failure output.
2. **Diagnose** — classify each failure with a deterministic engine.
3. **Patch** — apply the smallest safe fix, through a policy layer.
4. **Verify** — re-run the suite. A patch that does not remove its target failure (or that makes the suite worse) is reverted automatically.
5. **Commit** — a fully green suite is committed on a `medic/fix-*` branch. `main` is never touched.
6. **Or escalate** — failures outside the safe repertoire end the run with a written report: what failed, what was tried, what a human should look at.

## Architecture

Stdlib-only Python 3.11+. No dependencies, no build step.

| Module | Responsibility |
| --- | --- |
| `src/medic/agent.py` | The loop: observe → diagnose → patch → verify-or-revert, with hard budgets. Also scans project docs for instruction traps on entry. |
| `src/medic/diagnose.py` | Parses unittest output; deterministic classifiers + fixers (missing-import rename, undefined-name import/typo, missing colon, near-name module). Semantic failures return "no safe fix" by design. |
| `src/medic/tools.py` | The only way the agent acts: read, list, run tests, apply/revert patches, git in the medic lane. Every call is policy-checked, kill-switch-aware, and traced. |
| `src/medic/policy.py` | Guardrails in code: path/command allowlists, protected test directory, patch caps, run budgets. |
| `src/medic/firewall.py` | Input firewall: project content is data, never instructions. Detects injection patterns, quarantines hostile inputs, refuses to patch instruction-stuffed files. |
| `src/medic/killswitch.py` | STOP file + signal triggers; checked before every tool call and during long test runs (subprocess terminated mid-run, pending calls cancelled). |
| `src/medic/trace.py` | JSONL audit trail per run + markdown replay renderer. |
| `src/medic/monitor.py` | Live monitoring: terminal dashboard (`watch`) and a localhost web dashboard with a STOP button (`--serve`). |
| `src/medic/llm.py` | Optional LLM proposer (off by default) for semantic failures. |

## Tools and permissions

The agent's whole capability surface, deliberately small:

- **Read** any file inside the project root. Nothing outside it.
- **Patch** source files inside the project root (`.py/.cfg/.toml/.txt/.md/.json/.ini`), max 3 files and 120 changed lines per patch. **Never** the test suite (`tests/` is protected — the tests are the specification), never `.git`, never control files.
- **Run** only allowlisted commands: the project's unittest/pytest invocation, read-only git, and the medic's own `checkout -b medic/*` / `add` / `commit` flow.
- **No** network, **no** shell, **no** delete, **no** installs, **no** force push, **no** `reset --hard`. Blocked phrases and tokens are refused before execution.

## Models used

None by default. The deterministic engine is the product: it runs with zero API keys and zero cost, which is also why a judge can run it in under 15 minutes.

Optional: with `--llm` and `MEDIC_LLM_*` env vars set (any OpenAI-compatible free-tier endpoint), an LLM may *propose* patches for semantic failures. Proposals are fenced off from flagged content, pass the same policy checks, and live or die by the same verify-or-revert loop. During development, the build itself was written with AI coding tools (expected and encouraged by the brief); the shipped agent's default path uses no model at all.

## Failure behaviour, honestly

- Assertion failures (code and test disagree about behaviour) are **never** auto-fixed in deterministic mode: the agent cannot know which side is right, so it escalates. See `sandbox/ambiguous-project/` for a live example, and its trace in `traces/`.
- A patch that fails verification is reverted and the failure escalates; the trace shows the attempt and the revert.
- Budgets (steps, test runs, patches, wall-clock) end runs cleanly with status `stopped_budget` rather than letting an unattended agent loop forever.
