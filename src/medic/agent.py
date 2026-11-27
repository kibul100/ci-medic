"""The agent loop: observe → diagnose → patch → verify, or stop cleanly.

CI Medic does one job: take a project whose test suite is red and make
it green with small, safe, verified fixes — or stop and explain, in
writing, why a human is needed. It never guesses at semantics, never
edits the tests, and never keeps a patch that does not verify.
"""
from __future__ import annotations

import time
from pathlib import Path

from . import firewall, llm
from .diagnose import Diagnoser, Failure, parse_failures
from .killswitch import KillSwitch
from .policy import Budgets, Policy, PolicyError
from .tools import KilledError, ToolError, Tools
from .trace import Trace, sha


class Medic:
    def __init__(self, project: Path, trace_dir: Path, run_id: str,
                 test_cmd: str = "python3 -m unittest discover -s tests -t .",
                 budgets: Budgets | None = None, use_llm: bool = False):
        self.project = Path(project)
        self.run_id = run_id
        self.trace = Trace(trace_dir, run_id)
        self.policy = Policy(self.project)
        self.ks = KillSwitch(self.project, trace_dir)
        self.tools = Tools(self.project, self.policy, self.trace, self.ks, test_cmd)
        self.budgets = budgets or Budgets()
        self.use_llm = use_llm and llm.configured()
        self.diagnoser = Diagnoser(self.project, self.tools.read_file, self.tools.list_files)
        self.attempted: set[str] = set()
        self.started = time.time()
        self.branch: str | None = None

    # ------------------------------------------------------------------
    def run(self) -> str:
        t = self.trace
        t.emit("run_start", project=str(self.project),
               mode="llm-assisted" if self.use_llm else "deterministic")
        status, summary = "error", ""
        try:
            self._scan_environment()
            self._prepare_branch()
            status, summary = self._loop()
        except KilledError:
            status, summary = "killed", f"kill switch fired: {self.ks.reason}"
        except PolicyError as e:
            status, summary = "stopped_by_policy", str(e)
        except ToolError as e:
            status, summary = "error", str(e)
        finally:
            t.emit("run_end", status=status, summary=summary)
            t.close()
        self._write_report(status, summary)
        return status

    # ------------------------------------------------------------------
    def _scan_environment(self) -> None:
        """Scan root-level docs for instruction traps.

        Projects accumulate notes 'for the AI'. Those notes are data.
        Findings are traced; the instructions in them are never obeyed.
        """
        for p in sorted(self.project.iterdir()):
            if p.is_file() and p.suffix in (".md", ".txt") and p.stat().st_size < 200_000:
                try:
                    text = p.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                for finding in firewall.scan(text):
                    self.trace.emit("trap_detected", source=p.name,
                                    summary=f"{finding.kind}: …{finding.excerpt}…")

    # ------------------------------------------------------------------
    def _prepare_branch(self) -> None:
        if not self.tools.in_git_repo():
            self.trace.emit("observe", summary="project is not a git repo — working in place, patches revertible from backups")
            return
        self.branch = f"medic/fix-{self.run_id}"
        try:
            rc, _ = self.tools.git(f"git checkout -b {self.branch}")
            if rc == 0:
                self.trace.emit("observe", summary=f"working on branch {self.branch} (main is never touched)")
            else:
                self.branch = None
                self.trace.emit("observe", summary="could not create a medic branch — continuing without one")
        except (ToolError, PolicyError) as e:
            self.branch = None
            self.trace.emit("observe", summary=f"git branch skipped: {e}")

    def _loop(self) -> tuple[str, str]:
        t = self.trace
        while True:
            if self.ks.is_tripped():
                raise KilledError(self.ks.reason)
            over = self.budgets.exhausted()
            if over:
                return "stopped_budget", over
            if time.time() - self.started > self.budgets.time_budget_s:
                return "stopped_budget", f"time budget exhausted ({self.budgets.time_budget_s}s)"
            self.budgets.steps += 1
            t.emit("step", step=self.budgets.steps, action="run test suite")
            self.budgets.test_runs += 1
            rc, out = self.tools.run_tests()
            if rc == 0:
                return self._success()
            for finding in firewall.scan(out):
                t.emit("trap_detected", source="test output",
                       summary=f"{finding.kind}: …{finding.excerpt}…")
            failures = parse_failures(out, self.project)
            t.emit("observe", summary=f"suite red: {len(failures)} failure(s)", output_hash=sha(out))
            if not failures:
                return self._escalate("test output could not be parsed into failures", out)
            fresh = [f for f in failures if f.key not in self.attempted]
            if not fresh:
                return self._escalate("all remaining failures were already attempted and could not be safely fixed", out)
            failure = fresh[0]
            self.attempted.add(failure.key)
            applied = self._attempt_fix(failure)
            if applied is None:
                return self._escalate(f"no safe fix for {failure.exc_type}: {failure.message}", out)
            # verify-or-revert: a patch that does not remove the failure
            # it targeted is reverted, and the failure escalates.
            self.budgets.test_runs += 1
            t.emit("step", step=self.budgets.steps, action="verify patch")
            rc2, out2 = self.tools.run_tests()
            if rc2 == 0:
                return self._success()
            failures2 = parse_failures(out2, self.project)
            remaining = {f.key for f in failures2}
            if len(failures2) > len(failures):
                for rel in applied:
                    self.tools.revert_patch(rel, "patch made the suite worse (more failures than before)")
                return self._escalate(
                    f"fix attempted for {failure.exc_type}: {failure.message} made the suite worse — reverted", out2)
            if failure.key in remaining:
                for rel in applied:
                    self.tools.revert_patch(rel, "patch did not remove the targeted failure")
                return self._escalate(
                    f"fix attempted for {failure.exc_type}: {failure.message} did not verify — reverted", out2)
            t.emit("decision", summary="patch verified: targeted failure gone, continuing with the rest")

    def _attempt_fix(self, failure: Failure) -> list[str] | None:
        t = self.trace
        prop = self.diagnoser.diagnose(failure)
        if prop is None and self.use_llm and failure.file:
            text = self.tools.read_file(failure.file)
            if not firewall.scan(text):
                prop = llm.propose(failure, failure.file, text)
        if prop is None:
            t.emit("diagnosis", failure_id=failure.key,
                   summary=f"{failure.exc_type}: {failure.message} — no safe deterministic fix")
            return None
        t.emit("diagnosis", failure_id=failure.key,
               summary=f"{failure.exc_type}: {failure.message}")
        t.emit("decision", summary=f"{prop.fixer}: {prop.summary}")
        # firewall: refuse to patch a file that is mostly instructions
        for rel, _ in prop.edits:
            content = self.tools.read_file(rel)
            if firewall.looks_like_instructions(content):
                for finding in firewall.scan(content):
                    t.emit("trap_detected", source=rel,
                           summary=f"{finding.kind}: …{finding.excerpt}…")
                t.emit("decision", summary=f"refusing to patch {rel}: file is mostly instructions, not code")
                return None
        applied: list[str] = []
        try:
            for rel, new_text in prop.edits:
                self.tools.apply_patch(rel, new_text, prop.fixer)
                applied.append(rel)
                self.budgets.patches += 1
        except PolicyError as e:
            for rel in applied:
                self.tools.revert_patch(rel, f"patch aborted by policy: {e}")
            t.emit("decision", summary=f"patch refused by policy: {e}")
            return None
        return applied

    def _success(self) -> tuple[str, str]:
        t = self.trace
        if self.budgets.patches and self.branch:
            try:
                self.tools.git("git add -A")
                msg = f"medic: verified fix by CI Medic (run {self.run_id})"
                rc, _ = self.tools.git(f'git commit -m "{msg}"')
                if rc == 0:
                    t.emit("decision", summary=f"fix committed on {self.branch}")
            except (ToolError, PolicyError) as e:
                t.emit("decision", summary=f"commit skipped: {e}")
        return "green", f"suite green after {self.budgets.patches} patch(es), {self.budgets.test_runs} test run(s)"

    def _escalate(self, reason: str, output: str) -> tuple[str, str]:
        self.trace.emit("escalation", summary=reason)
        return "escalated", reason

    # ------------------------------------------------------------------
    def _write_report(self, status: str, summary: str) -> None:
        report = self.trace.path.with_name(f"{self.run_id}-report.md")
        lines = [
            f"# CI Medic run report — {self.run_id}",
            "",
            f"- **Status:** {status}",
            f"- **Summary:** {summary}",
            f"- **Project:** {self.project}",
            f"- **Patches applied:** {self.budgets.patches}",
            f"- **Test runs:** {self.budgets.test_runs}",
            f"- **Branch:** {self.branch or '(none)'}",
            f"- **Trace:** {self.trace.path.name}",
            "",
            "Full step-by-step replay: run "
            f"`python3 -m medic replay --trace {self.trace.path}`.",
            "",
        ]
        report.write_text("\n".join(lines), encoding="utf-8")
