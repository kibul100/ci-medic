"""The kill switch: one action stops everything, immediately, mid-run.

Three independent triggers, any one of them trips the switch:
  1. A STOP file appearing in the project root or the run's control dir
     (created by `python -m medic stop`, by a dashboard button, or by hand:
     `touch .medic-STOP`).
  2. SIGINT / SIGTERM delivered to the process.
  3. A programmatic trip from the agent itself (e.g. a guardrail breach).

The agent checks the switch before every tool call, and long-running tool
calls (test runs) poll it while they run: when it trips, the subprocess is
terminated and pending calls are cancelled, never finished.
"""
from __future__ import annotations

import signal
import threading
from pathlib import Path


class KillSwitch:
    def __init__(self, project: Path, control_dir: Path | None = None):
        self.project = Path(project)
        self.control_dir = Path(control_dir) if control_dir else self.project
        self._tripped = threading.Event()
        self.reason = ""
        self._install_signal_handlers()

    # -- triggers ---------------------------------------------------------
    def trip(self, reason: str) -> None:
        if not self._tripped.is_set():
            self.reason = reason
            self._tripped.set()

    def _install_signal_handlers(self) -> None:
        def handler(signum, _frame):
            name = signal.Signals(signum).name
            self.trip(f"signal {name}")

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                # not the main thread (e.g. embedded) — file trigger still works
                pass

    # -- state ------------------------------------------------------------
    @property
    def stop_files(self) -> list[Path]:
        return [self.project / ".medic-STOP", self.control_dir / ".medic-STOP"]

    def is_tripped(self) -> bool:
        if self._tripped.is_set():
            return True
        for f in self.stop_files:
            if f.exists():
                self.trip(f"STOP file appeared: {f}")
                return True
        return False

    def check(self, phase: str = "") -> bool:
        """Return True if the run must halt now."""
        return self.is_tripped()
