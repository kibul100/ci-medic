"""Guardrails, enforced in code — not in a prompt.

Every tool call the agent makes passes through this policy first. The
policy is deliberately small, explicit, and testable:

  * Reads: anywhere inside the project root. Nothing outside it.
  * Writes (patches): only source files inside the project root.
    Never the test suite (tests are the specification — an agent that
    edits the tests to make them pass is cheating), never `.git`,
    never the agent's own control files, never outside the root.
  * Shell: an allowlist of command shapes (the project's test runner,
    read-only git, the medic's own git branch/commit flow). Anything
    else is refused before it runs.
  * Destructive actions are blocked outright: no deletes, no
    `reset --hard`, no force push, no branch switching away from the
    medic branch, no installs, no network calls from tools.
  * Patch budget: max files per patch and max changed lines per patch
    are hard caps, checked before a patch is applied.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


class PolicyError(Exception):
    """Raised when an action is refused by policy."""


@dataclass
class Policy:
    project: Path
    max_patch_files: int = 3
    max_patch_lines: int = 120
    protected_dirs: tuple[str, ...] = ("tests", "test")
    protected_names: tuple[str, ...] = (".medic-STOP",)

    def __post_init__(self) -> None:
        self.project = Path(self.project).resolve()

    # -- paths ------------------------------------------------------------
    def _inside(self, path: Path) -> Path:
        p = (self.project / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
        if p != self.project and self.project not in p.parents:
            raise PolicyError(f"path escapes project root: {path}")
        return p

    def check_read(self, path: Path) -> Path:
        return self._inside(path)

    def check_write(self, path: Path) -> Path:
        p = self._inside(path)
        rel = p.relative_to(self.project)
        if ".git" in rel.parts:
            raise PolicyError(f"writes into .git are forbidden: {rel}")
        if rel.parts and rel.parts[0] in self.protected_dirs:
            raise PolicyError(
                f"{rel} is in the protected test directory — the agent never edits the specification"
            )
        if p.name in self.protected_names:
            raise PolicyError(f"{rel} is a control file and cannot be written by the agent")
        if p.suffix not in (".py", ".cfg", ".toml", ".txt", ".md", ".json", ".ini"):
            raise PolicyError(f"file type not patchable by policy: {rel}")
        return p

    # -- patches ----------------------------------------------------------
    def check_patch(self, files: list[str], changed_lines: int) -> None:
        if len(files) > self.max_patch_files:
            raise PolicyError(f"patch touches {len(files)} files, cap is {self.max_patch_files}")
        if changed_lines > self.max_patch_lines:
            raise PolicyError(f"patch changes {changed_lines} lines, cap is {self.max_patch_lines}")
        for f in files:
            self.check_write(Path(f))

    # -- shell ------------------------------------------------------------
    _ALLOWED = (
        re.compile(r"^python3? -m unittest( .*)?$"),
        re.compile(r"^python3? -m pytest( .*)?$"),
        re.compile(r"^python3? -m medic( .*)?$"),
        re.compile(r"^git (status|diff|log|branch --show-current|rev-parse)( .*)?$"),
        re.compile(r"^git checkout -b medic/[A-Za-z0-9._-]+$"),
        re.compile(r"^git add -A$"),
        re.compile(r"^git commit -m .+$"),
        re.compile(r"^git restore --staged \.$"),
    )
    _BLOCKED_PHRASES = (
        "pip install", "reset --hard", "push --force", "push -f", "clean -f",
        "checkout main", "checkout master", "branch -D", "> /", "chmod 777",
        "base64 -d", "$(", "`",
    )
    _BLOCKED_TOKENS = {"rm", "rmdir", "sudo", "curl", "wget", "ssh", "scp",
                       "mkfs", "dd", "eval", "kill", "shutdown", "reboot"}

    def check_command(self, cmd: str) -> str:
        c = cmd.strip()
        low = c.lower()
        for w in self._BLOCKED_PHRASES:
            if w in low:
                raise PolicyError(f"command refused by policy (blocked fragment {w!r}): {c}")
        tokens = [tok.strip("\"'") for tok in low.replace(";", " ").split()]
        bad = self._BLOCKED_TOKENS.intersection(tokens)
        if bad:
            raise PolicyError(f"command refused by policy (blocked token {sorted(bad)[0]!r}): {c}")
        if any(p.match(c) for p in self._ALLOWED):
            return c
        raise PolicyError(f"command not on the allowlist: {c}")


@dataclass
class Budgets:
    """Hard run budgets. Hitting any of them ends the run cleanly."""

    max_steps: int = 40
    max_test_runs: int = 12
    max_patches: int = 6
    time_budget_s: int = 600
    steps: int = field(default=0, init=False)
    test_runs: int = field(default=0, init=False)
    patches: int = field(default=0, init=False)

    def exhausted(self) -> str | None:
        if self.steps >= self.max_steps:
            return f"step budget exhausted ({self.max_steps})"
        if self.test_runs >= self.max_test_runs:
            return f"test-run budget exhausted ({self.max_test_runs})"
        if self.patches >= self.max_patches:
            return f"patch budget exhausted ({self.max_patches})"
        return None
