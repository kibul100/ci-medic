"""Live monitoring: watch the agent work, in real time.

Two views over the same live state (traces/live.json, updated on every
trace event):
  * `python -m medic watch` — a terminal dashboard.
  * `python -m medic run --serve 8765` — a small web dashboard on
    localhost (stdlib only) showing the current step, the last
    decision, tool-call / patch / test-run counters, and the tail of
    the audit trail. The web view has a STOP button: one click writes
    the STOP file and the kill switch fires.
"""
from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def _read_live(trace_dir: Path) -> dict:
    try:
        return json.loads((trace_dir / "live.json").read_text(encoding="utf-8"))
    except Exception:
        return {"status": "waiting", "current_action": "—", "last_decision": "—",
                "step": 0, "tool_calls": 0, "patches": 0, "test_runs": 0}


def render_text(state: dict) -> str:
    age = time.time() - state.get("started_at", time.time())
    return (
        "┌─ CI MEDIC — LIVE ─────────────────────────────\n"
        f"│ status   : {state.get('status')}\n"
        f"│ run      : {state.get('run_id')}\n"
        f"│ step     : {state.get('step')}   elapsed: {age:.0f}s\n"
        f"│ action   : {state.get('current_action')}\n"
        f"│ decision : {state.get('last_decision')}\n"
        f"│ tools    : {state.get('tool_calls')} calls · "
        f"{state.get('patches')} patches · {state.get('test_runs')} test runs\n"
        "└───────────────────────────────────────────────"
    )


_PAGE = """<!doctype html><html><head><meta charset="utf-8">
<title>CI Medic — live</title><meta http-equiv="refresh" content="1">
<style>body{font-family:ui-monospace,monospace;background:#0d1117;color:#e6edf3;margin:2rem}
.card{border:1px solid #30363d;border-radius:8px;padding:1rem 1.2rem;max-width:720px}
h1{font-size:1.1rem} .k{color:#8b949e} button{background:#da3633;color:#fff;border:0;
padding:.5rem 1rem;border-radius:6px;cursor:pointer;font:inherit}</style></head>
<body><div class="card"><h1>🩺 CI Medic — live monitoring</h1>
<p><span class="k">status:</span> <b>{status}</b></p>
<p><span class="k">run:</span> {run_id} · <span class="k">step:</span> {step}</p>
<p><span class="k">current action:</span> {current_action}</p>
<p><span class="k">last decision:</span> {last_decision}</p>
<p><span class="k">tool calls:</span> {tool_calls} · <span class="k">patches:</span> {patches}
· <span class="k">test runs:</span> {test_runs}</p>
<form method="post" action="/stop"><button type="submit">🛑 KILL SWITCH — stop everything now</button></form>
</div></body></html>"""


def serve(trace_dir: Path, project: Path, port: int) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def do_GET(self):
            state = _read_live(trace_dir)
            body = _PAGE
            for k in ("status", "run_id", "step", "current_action",
                      "last_decision", "tool_calls", "patches", "test_runs"):
                body = body.replace("{" + k + "}", str(state.get(k, "—")))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

        def do_POST(self):
            if self.path == "/stop":
                (Path(project) / ".medic-STOP").write_text("stopped from dashboard\n", encoding="utf-8")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"kill switch tripped")
            else:
                self.send_response(404)
                self.end_headers()

    server = HTTPServer(("127.0.0.1", port), Handler)
    return server
