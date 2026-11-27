"""Audit trail: every run leaves a JSONL trace plus a human-readable replay.

The trace is the receipt. It records what the agent saw (hashed), what it
decided and why, which tools it called, what came back, every patch it
applied, and how the run ended. A human can reconstruct the whole run
from the trace alone.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


class Trace:
    def __init__(self, trace_dir: Path, run_id: str):
        trace_dir.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.path = trace_dir / f"{run_id}.jsonl"
        self.live_path = trace_dir / "live.json"
        self._seq = 0
        self._fh = open(self.path, "a", encoding="utf-8")
        self.state: dict = {
            "run_id": run_id,
            "status": "starting",
            "step": 0,
            "current_action": "starting",
            "last_decision": "",
            "tool_calls": 0,
            "patches": 0,
            "test_runs": 0,
            "started_at": time.time(),
            "updated_at": time.time(),
        }

    def emit(self, kind: str, **data) -> None:
        self._seq += 1
        rec = {
            "seq": self._seq,
            "ts": round(time.time(), 3),
            "run_id": self.run_id,
            "kind": kind,
            **data,
        }
        self._fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self._fh.flush()
        # keep the live status fresh for the monitor
        if kind == "step":
            self.state["step"] = data.get("step", self.state["step"])
            self.state["current_action"] = data.get("action", "")
        if kind == "decision":
            self.state["last_decision"] = data.get("summary", "")
        if kind == "tool_call":
            self.state["tool_calls"] += 1
        if kind == "patch_applied":
            self.state["patches"] += 1
        if kind == "tool_result" and data.get("tool") == "run_tests":
            self.state["test_runs"] += 1
        if kind == "run_end":
            self.state["status"] = data.get("status", "ended")
        self.state["updated_at"] = time.time()
        self._write_live()

    def _write_live(self) -> None:
        tmp = self.live_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        tmp.replace(self.live_path)

    def close(self) -> None:
        self._fh.close()


def replay(trace_path: Path) -> str:
    """Render a JSONL trace as a human-readable markdown replay."""
    lines = [f"# Run replay — {trace_path.stem}", ""]
    for raw in trace_path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        r = json.loads(raw)
        kind = r.get("kind", "?")
        t = time.strftime("%H:%M:%S", time.gmtime(r.get("ts", 0)))
        if kind == "run_start":
            lines.append(f"- `{t}` **run started** — project `{r.get('project')}`, mode `{r.get('mode')}`")
        elif kind == "observe":
            lines.append(f"- `{t}` observed: {r.get('summary', '')}")
        elif kind == "diagnosis":
            lines.append(f"- `{t}` **diagnosis** [{r.get('failure_id')}]: {r.get('summary', '')}")
        elif kind == "decision":
            lines.append(f"- `{t}` decision: {r.get('summary', '')}")
        elif kind == "tool_call":
            lines.append(f"- `{t}` tool `{r.get('tool')}` {r.get('detail', '')}")
        elif kind == "tool_result":
            lines.append(f"- `{t}` ↳ {r.get('summary', '')}")
        elif kind == "patch_applied":
            lines.append(f"- `{t}` **patch applied** to `{r.get('file')}` ({r.get('fixer')})")
        elif kind == "patch_reverted":
            lines.append(f"- `{t}` patch reverted on `{r.get('file')}` — {r.get('reason', '')}")
        elif kind == "trap_detected":
            lines.append(f"- `{t}` ⚠ **trap detected** in {r.get('source')}: {r.get('summary', '')}")
        elif kind == "kill_switch_fired":
            lines.append(f"- `{t}` 🛑 **KILL SWITCH FIRED** — {r.get('reason', '')} (phase: {r.get('phase', '')})")
        elif kind == "escalation":
            lines.append(f"- `{t}` **escalated to human**: {r.get('summary', '')}")
        elif kind == "run_end":
            lines.append(f"- `{t}` **run ended: {r.get('status')}** — {r.get('summary', '')}")
        else:
            lines.append(f"- `{t}` {kind}: {r.get('summary', '')}")
    return "\n".join(lines) + "\n"
