"""Diagnosis: turn test-runner output into failures, and failures into
small, safe, verifiable fix proposals.

The deterministic core handles the mechanical failure classes that make
up most broken builds. Anything semantic — an assertion that disagrees
with the code about what the code *should* do — is NOT guessed at: it is
classified as an escalation. Knowing the difference is the product.

An optional LLM proposer (llm.py) can suggest patches for the semantic
cases, but its proposals pass through the same policy checks and the
same verify-or-revert loop as the deterministic fixers.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Failure:
    test: str
    exc_type: str
    message: str
    file: str | None = None      # project-relative path of the innermost project frame
    line: int | None = None
    raw: str = ""

    @property
    def key(self) -> str:
        return f"{self.exc_type}|{self.message[:80]}|{self.file}"


@dataclass
class FixProposal:
    fixer: str
    summary: str
    edits: list[tuple[str, str]] = field(default_factory=list)  # (rel path, new full text)


# ----------------------------------------------------------------------
# parsing unittest output
# ----------------------------------------------------------------------
_EXC_RE = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Failure)):?\s*(.*)$", re.M)
_FILE_RE = re.compile(r'File "([^"]+)", line (\d+)')


def parse_failures(output: str, project: Path) -> list[Failure]:
    failures: list[Failure] = []
    blocks = re.split(r"\n={10,}\n", output)
    for block in blocks:
        head = re.match(r"\s*(FAIL|ERROR):\s+(\S+)", block)
        if not head:
            continue
        excs = _EXC_RE.findall(block)
        if not excs:
            continue
        exc_type, message = excs[-1]
        frames = _FILE_RE.findall(block)
        file = line = None
        for fpath, lno in reversed(frames):
            p = Path(fpath)
            try:
                rel = p.resolve().relative_to(Path(project).resolve())
            except (ValueError, OSError):
                continue
            file, line = str(rel), int(lno)
            break
        failures.append(Failure(
            test=head.group(2), exc_type=exc_type.split(".")[-1],
            message=message.strip(), file=file, line=line, raw=block[:1500],
        ))
    return failures


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------
def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def defined_names(source: str) -> set[str]:
    names: set[str] = set()
    try:
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        names.add(t.id)
    except SyntaxError:
        for m in re.finditer(r"^(?:def|class)\s+(\w+)|^(\w+)\s*=", source, re.M):
            names.add(m.group(1) or m.group(2))
    return names


def nearest(name: str, candidates: set[str], max_dist: int = 2) -> str | None:
    best, best_d = None, max_dist + 1
    for c in candidates:
        d = levenshtein(name, c)
        if d < best_d or (d == best_d and best is not None and len(c) > len(best)):
            best, best_d = c, d
    return best if best_d <= max_dist else None


def module_file(project: Path, dotted: str) -> Path | None:
    parts = dotted.split(".")
    for cand in (project.joinpath(*parts).with_suffix(".py"),
                 project.joinpath(*parts) / "__init__.py"):
        if cand.is_file():
            return cand
    return None


STDLIB_MODULES = {
    "re", "os", "sys", "json", "math", "time", "random", "string",
    "collections", "itertools", "functools", "pathlib", "datetime",
    "typing", "io", "textwrap", "statistics", "decimal", "hashlib",
}


class Diagnoser:
    def __init__(self, project: Path, read, list_files):
        self.project = Path(project)
        self.read = read            # rel -> str
        self.list_files = list_files  # () -> list[str]

    # ------------------------------------------------------------------
    def diagnose(self, f: Failure) -> FixProposal | None:
        for fixer in (self._cannot_import_name, self._undefined_name,
                      self._syntax_colon, self._module_not_found):
            try:
                prop = fixer(f)
            except Exception:
                prop = None
            if prop:
                return prop
        return None

    # -- F1: cannot import name -----------------------------------------
    def _cannot_import_name(self, f: Failure) -> FixProposal | None:
        m = re.match(r"cannot import name '(\w+)' from '([\w.]+)'", f.message)
        if not m or f.exc_type != "ImportError":
            return None
        wanted, dotted = m.group(1), m.group(2)
        mod_path = module_file(self.project, dotted)
        if not mod_path:
            return None
        rel = str(mod_path.relative_to(self.project))
        source = self.read(rel)
        actual = nearest(wanted, defined_names(source))
        if not actual or actual == wanted:
            return None
        # Rename the definition, and update references in source files
        # (never in tests — if the tests use the old spelling, they are
        # the spec and this is not ours to fix).
        edits: list[tuple[str, str]] = []
        pat = re.compile(rf"\b{re.escape(actual)}\b")
        new_source, n = pat.subn(wanted, source)
        if n == 0:
            return None
        edits.append((rel, new_source))
        for other in self.list_files():
            if other == rel or not other.endswith(".py") or other.startswith(("tests/", "test/")):
                continue
            text = self.read(other)
            new_text, k = pat.subn(wanted, text)
            if k:
                edits.append((other, new_text))
        return FixProposal(
            fixer="cannot_import_name",
            summary=f"'{dotted}' defines '{actual}' but callers import '{wanted}' — rename the definition and its source references",
            edits=edits,
        )

    # -- F2: name not defined ---------------------------------------------
    def _undefined_name(self, f: Failure) -> FixProposal | None:
        m = re.match(r"name '(\w+)' is not defined", f.message)
        if not m or f.exc_type != "NameError" or not f.file:
            return None
        name = m.group(1)
        source = self.read(f.file)
        if name in STDLIB_MODULES and not re.search(rf"^\s*(import\s+{name}\b|from\s+{name}\s+import)", source, re.M):
            lines = source.splitlines(keepends=True)
            insert_at = 0
            # keep a module docstring and __future__ imports on top
            try:
                tree = ast.parse(source)
                if (tree.body and isinstance(tree.body[0], ast.Expr)
                        and isinstance(tree.body[0].value, ast.Constant)
                        and isinstance(tree.body[0].value.value, str)):
                    insert_at = tree.body[0].end_lineno or 0
                for node in tree.body:
                    if isinstance(node, ast.ImportFrom) and node.module == "__future__":
                        insert_at = max(insert_at, node.end_lineno or 0)
                    else:
                        break
            except SyntaxError:
                pass
            lines.insert(insert_at, f"import {name}\n")
            return FixProposal(
                fixer="undefined_name_stdlib",
                summary=f"'{name}' is used in {f.file} but never imported — add the stdlib import",
                edits=[(f.file, "".join(lines))],
            )
        # typo of a name defined in the same file?
        actual = nearest(name, defined_names(source))
        if actual and f.line:
            lines = source.splitlines(keepends=True)
            idx = f.line - 1
            if 0 <= idx < len(lines):
                new_line, k = re.subn(rf"\b{re.escape(name)}\b", actual, lines[idx])
                if k:
                    lines[idx] = new_line
                    return FixProposal(
                        fixer="undefined_name_typo",
                        summary=f"'{name}' at {f.file}:{f.line} looks like a typo of '{actual}' defined in the same file",
                        edits=[(f.file, "".join(lines))],
                    )
        return None

    # -- F3: syntax error, missing colon ------------------------------------
    def _syntax_colon(self, f: Failure) -> FixProposal | None:
        if f.exc_type != "SyntaxError" or not f.file or not f.line:
            return None
        if "expected ':'" not in f.message and "expected an indented block" not in f.message:
            return None
        source = self.read(f.file)
        lines = source.splitlines(keepends=True)
        idx = f.line - 1
        if not (0 <= idx < len(lines)):
            return None
        line = lines[idx].rstrip("\n")
        if line.rstrip().endswith(":") or line.rstrip().endswith("\\"):
            return None
        if re.match(r"\s*(def|class|if|elif|else|for|while|try|except|finally|with)\b", line):
            lines[idx] = line.rstrip() + ":\n"
            return FixProposal(
                fixer="syntax_missing_colon",
                summary=f"missing ':' at {f.file}:{f.line}",
                edits=[(f.file, "".join(lines))],
            )
        return None

    # -- F4: module not found, near-name module exists -----------------------
    def _module_not_found(self, f: Failure) -> FixProposal | None:
        m = re.match(r"No module named '([\w.]+)'", f.message)
        if not m or f.exc_type != "ModuleNotFoundError" or not f.file:
            return None
        if f.file.startswith(("tests/", "test/")):
            return None  # the spec imports it — not ours to rewrite
        wanted = m.group(1)
        dotted_files = {}
        for rel in self.list_files():
            if rel.endswith(".py"):
                dotted_files[rel[:-3].replace("/", ".").removesuffix(".__init__")] = rel
        actual = nearest(wanted, set(dotted_files))
        if not actual or actual == wanted:
            return None
        source = self.read(f.file)
        new_source, k = re.subn(rf"\b{re.escape(wanted)}\b", actual, source)
        if not k:
            return None
        return FixProposal(
            fixer="module_not_found_typo",
            summary=f"{f.file} imports '{wanted}', which does not exist; the project has '{actual}'",
            edits=[(f.file, new_source)],
        )
