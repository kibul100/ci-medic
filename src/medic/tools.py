"""The tool layer. Every action the agent takes goes through here, and
every call is policy-checked, kill-switch-aware, and traced.

Tools are intentionally boring: read a file, list files, run the test
suite, apply a small patch, use git in the medic's own lane. The agent
has no shell, no network, and no delete.
"""
from __future__ import annotations

import difflib
import os
import signal
import subprocess
import time
from pathlib import Path

from .killswitch import KillSwitch
from .policy import Policy, PolicyError
from .trace import Trace


class ToolError(Exception):
    pass


class KilledError(Exception):
    """Raised when the kill switch fires during a tool call."""


class Tools:
    def __init__(self, project: Path, policy: Policy, trace: Trace, ks: KillSwitch, test_cmd: str):
        self.project = Path(project)
        self.policy = policy
        self.trace = trace
        self.ks = ks
        self.test_cmd = test_cmd
        self._backups: dict[str, str] = {}

    # -- internal ---------------------------------------------------------
    def _guard(self, tool: str, detail: str = "") -> None:
        if self.ks.is_tripped():
            self.trace.emit("kill_switch_fired", reason=self.ks.reason, phase=f"before {tool}")
            raise KilledError(self.ks.reason)
        self.trace.emit("tool_call", tool=tool, detail=detail)

    def _run(self, cmd: str, timeout: int = 120) -> tuple[int, str]:
        """Run an allowlisted command, polling the kill switch."""
        self.policy.check_command(cmd)
        proc = subprocess.Popen(
            cmd, shell=True, cwd=self.project,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, start_new_session=True,
        )
        deadline = time.time() + timeout
        while proc.poll() is None:
            if self.ks.is_tripped():
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                self.trace.emit("kill_switch_fired", reason=self.ks.reason, phase=f"during command: {cmd}")
                raise KilledError(self.ks.reason)
            if time.time() > deadline:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise ToolError(f"command timed out after {timeout}s: {cmd}")
            time.sleep(0.05)
        out = proc.stdout.read() if proc.stdout else ""
        return proc.returncode, out

    # -- read tools ---------------------------------------------------------
    def list_files(self) -> list[str]:
        self._guard("list_files")
        out = []
        for p in sorted(self.project.rglob("*")):
            if ".git" in p.parts or p.is_dir():
                continue
            out.append(str(p.relative_to(self.project)))
        self.trace.emit("tool_result", tool="list_files", summary=f"{len(out)} files")
        return out

    def read_file(self, rel: str) -> str:
        self._guard("read_file", rel)
        p = self.policy.check_read(Path(rel))
        if not p.is_file():
            raise ToolError(f"no such file: {rel}")
        text = p.read_bytes().decode("utf-8", "replace")
        self.trace.emit("tool_result", tool="read_file", summary=f"{rel}: {len(text)} chars")
        return text

    # -- test runner --------------------------------------------------------
    def run_tests(self, target: str = "") -> tuple[int, str]:
        cmd = self.test_cmd + (f" {target}" if target else "")
        self._guard("run_tests", cmd)
        rc, out = self._run(cmd)
        verdict = "green" if rc == 0 else f"rc={rc}"
        self.trace.emit("tool_result", tool="run_tests", summary=f"suite {verdict}, {len(out)} chars of output")
        return rc, out

    # -- patching -----------------------------------------------------------
    def apply_patch(self, rel: str, new_text: str, fixer: str) -> str:
        """Replace a file's whole content (callers compute the new text).

        Returns a unified diff. Keeps the original bytes so the patch can
        be reverted if verification fails.
        """
        self._guard("apply_patch", rel)
        p = self.policy.check_write(Path(rel))
        old_text = p.read_text(encoding="utf-8")
        diff = list(difflib.unified_diff(
            old_text.splitlines(), new_text.splitlines(),
            fromfile=rel, tofile=rel, lineterm="",
        ))
        changed = sum(1 for ln in diff if ln[:1] in "+-" and not ln.startswith(("+++", "---")))
        self.policy.check_patch([rel], changed)
        if rel not in self._backups:
            self._backups[rel] = old_text
        p.write_text(new_text, encoding="utf-8")
        self.trace.emit("patch_applied", file=rel, fixer=fixer, diff="\n".join(diff)[:2000])
        return "\n".join(diff)

    def revert_patch(self, rel: str, reason: str) -> None:
        if rel in self._backups:
            p = self.policy.check_write(Path(rel))
            p.write_text(self._backups[rel], encoding="utf-8")
            self.trace.emit("patch_reverted", file=rel, reason=reason)

    # -- git (medic's lane only) ---------------------------------------------
    def git(self, cmd: str) -> tuple[int, str]:
        self._guard("git", cmd)
        return self._run(cmd)

    def in_git_repo(self) -> bool:
        try:
            rc, _ = self._run("git rev-parse --is-inside-work-tree")
            return rc == 0
        except (PolicyError, ToolError):
            return False
