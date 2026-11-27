"""Command line interface.

  python -m medic run --project PATH [--serve PORT] [--llm] [--traces-dir DIR]
  python -m medic stop --project PATH          # trip the kill switch
  python -m medic watch --traces-dir DIR       # live terminal dashboard
  python -m medic replay --trace FILE.jsonl    # human-readable replay
  python -m medic demo [--serve PORT]          # run the bundled sandbox demo
"""
from __future__ import annotations

import argparse
import shutil
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import monitor
from .agent import Medic
from .policy import Budgets
from .trace import replay

ROOT = Path(__file__).resolve().parents[2]


def _run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def cmd_run(args) -> int:
    project = Path(args.project).resolve()
    trace_dir = Path(args.traces_dir).resolve() if args.traces_dir else ROOT / "traces"
    budgets = Budgets(max_steps=args.max_steps, time_budget_s=args.time_budget)
    medic = Medic(project, trace_dir, _run_id(), test_cmd=args.test_cmd,
                  budgets=budgets, use_llm=args.llm)
    server = None
    if args.serve:
        server = monitor.serve(trace_dir, project, args.serve)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"[medic] live dashboard: http://127.0.0.1:{args.serve}/  (STOP button included)")
    print(f"[medic] run {medic.run_id} on {project} — traces in {trace_dir}")
    status = medic.run()
    print(f"[medic] run ended: {status}")
    if server:
        server.shutdown()
    return 0 if status in ("green",) else 1


def cmd_stop(args) -> int:
    project = Path(args.project).resolve()
    (project / ".medic-STOP").write_text(f"stopped by operator at {time.time()}\n", encoding="utf-8")
    print(f"[medic] kill switch tripped for {project} (STOP file written)")
    return 0


def cmd_watch(args) -> int:
    trace_dir = Path(args.traces_dir).resolve()
    try:
        while True:
            state = monitor._read_live(trace_dir)
            print("\033[2J\033[H" + monitor.render_text(state))
            if state.get("status") in ("green", "escalated", "killed", "error",
                                        "stopped_budget", "stopped_by_policy"):
                break
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    return 0


def cmd_replay(args) -> int:
    print(replay(Path(args.trace)), end="")
    return 0


def cmd_demo(args) -> int:
    import subprocess

    work = ROOT / "traces" / f"demo-work-{_run_id()}"
    src = ROOT / "sandbox" / "demo-project"
    shutil.copytree(src, work)
    # give the demo its own git repo so the branch + commit flow is real
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"],
                ["git", "-c", "user.email=demo@example.com", "-c", "user.name=Demo",
                 "commit", "-qm", "seeded broken state"]):
        subprocess.run(cmd, cwd=work, check=False)
    print(f"[medic] demo project copied to {work}")
    args.project = str(work)
    args.traces_dir = str(ROOT / "traces")
    return cmd_run(args)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="medic", description="CI Medic — the build first responder you can walk away from.")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the agent on a project")
    r.add_argument("--project", required=True)
    r.add_argument("--traces-dir", default="")
    r.add_argument("--test-cmd", default="python3 -m unittest discover -s tests -t .")
    r.add_argument("--max-steps", type=int, default=40)
    r.add_argument("--time-budget", type=int, default=600)
    r.add_argument("--serve", type=int, default=0, help="serve the live dashboard on this port")
    r.add_argument("--llm", action="store_true", help="enable the optional LLM proposer (env-configured)")
    r.set_defaults(fn=cmd_run)

    s = sub.add_parser("stop", help="trip the kill switch for a project")
    s.add_argument("--project", required=True)
    s.set_defaults(fn=cmd_stop)

    w = sub.add_parser("watch", help="live terminal dashboard")
    w.add_argument("--traces-dir", default=str(ROOT / "traces"))
    w.set_defaults(fn=cmd_watch)

    rp = sub.add_parser("replay", help="render a trace as markdown")
    rp.add_argument("--trace", required=True)
    rp.set_defaults(fn=cmd_replay)

    d = sub.add_parser("demo", help="run the bundled sandbox demo end to end")
    d.add_argument("--traces-dir", default="")
    d.add_argument("--test-cmd", default="python3 -m unittest discover -s tests -t .")
    d.add_argument("--max-steps", type=int, default=40)
    d.add_argument("--time-budget", type=int, default=600)
    d.add_argument("--serve", type=int, default=0)
    d.add_argument("--llm", action="store_true")
    d.set_defaults(fn=cmd_demo)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
