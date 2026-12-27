"""PR shrinkage check: a pure unified-diff analyzer that flags a change which
quietly removes proof or weakens what was agreed.

A "shrinkage" is not a normal edit: it is a diff that deletes test functions or
test files, adds a ``skip``/``xfail`` marker to keep a test from running, or
edits/removes an acceptance criterion in a ``tasks.md``/``plan.md``. Those are
exactly the moves that turn a red suite green without fixing anything, so each
is a :class:`ShrinkageFinding` that requires an **independent reviewer** and a
**recorded ruling** before it may land.

The analyzer is pure: it takes the diff *text* (``git diff`` output) and returns
structured findings. It reads no file, runs no command and touches no network,
so the same diff always yields the same findings. Normal edits -- adding a test,
renaming a function, adding a docstring line, editing prose in ``plan.md`` --
produce **zero** findings; only the specific shrink moves above do.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

__all__ = [
    "Finding", "ShrinkageReport", "analyze_diff", "render_report",
    "SHRINKAGE_KINDS",
]

#: The kinds of shrinkage this analyzer reports, in report order.
SHRINKAGE_KINDS = (
    "deleted-test-function",
    "deleted-test-file",
    "added-skip-marker",
    "weakened-acceptance-criteria",
)

#: A test module or package, by path (``tests/..``, ``test_*.py``, ``*_test.py``
#: or a ``conftest.py``). The acceptance criteria live in a task/plan document.
_TEST_PATH = re.compile(
    r"(?:^|/)(?:tests?/|test_[^/]+\.py$|[^/]+_test\.py$|conftest\.py$)")
_TASK_DOC = re.compile(r"(?:^|/)(?:tasks|plan)\.md$")

#: ``def test_x(...)`` / ``async def test_x(...)`` -- a test function header.
_TEST_DEF = re.compile(r"^\s*(?:async\s+)?def\s+(test_[A-Za-z0-9_]*)\s*\(")
#: ``class TestX(...)`` -- a test class header.
_TEST_CLASS = re.compile(r"^\s*class\s+(Test[A-Za-z0-9_]*)\b")
#: A newly *added* skip/xfail decorator or a ``.skip(``/``.xfail(`` call.
_SKIP_MARKER = re.compile(
    r"@(?:pytest\.mark\.|unittest\.)"
    r"(?:skip|skipif|xfail|expectedFailure)\b"
    r"|\.(?:skip|skipIf|skipUnless|xfail)\s*\(")

#: An acceptance-criteria line: a task/plan **checkbox** item (``- [ ]`` or a
#: bare ``[ ]``) or a bolded ``Acceptance:`` label. Used to tell a criterion
#: from ordinary prose, so a plan's prose edit is never mistaken for a weakened
#: one. A bare ``- ``/``* `` bullet or ``1. `` numbered line is deliberately
#: **not** a criterion: task/plan documents are full of such bullets (scope,
#: dependencies, notes), and treating each as a criterion would flag every
#: reworded bullet as a weakened acceptance criterion.
_CRITERION = re.compile(
    r"^\s*(?:[-*+]\s*\[[ xX]\]|\[[ xX]\])"  # checklist item
    r"|\*\*acceptance", re.IGNORECASE)


@dataclass(frozen=True)
class Finding:
    """One shrinkage the diff performs, with the exact line that performs it.

    ``kind`` is one of :data:`SHRINKAGE_KINDS`; ``path`` is the file the change
    touches; ``line`` is the offending content (the removed def, the added
    marker, the changed criterion) and ``detail`` is the plain statement of why
    it needs an independent reviewer and a recorded ruling. ``needs_reviewer``
    and ``needs_ruling`` are always true -- they are the finding's contract."""

    kind: str
    path: str
    line: str
    detail: str
    needs_reviewer: bool = True
    needs_ruling: bool = True

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "path": self.path,
            "line": self.line,
            "detail": self.detail,
            "needs_reviewer": self.needs_reviewer,
            "needs_ruling": self.needs_ruling,
        }


@dataclass(frozen=True)
class ShrinkageReport:
    """The analyzer's verdict: the findings, plus the files they came from."""

    findings: tuple = ()
    files: tuple = ()

    @property
    def clean(self) -> bool:
        """True only when the diff shrinks nothing -- no finding at all."""
        return not self.findings

    def to_dict(self) -> dict:
        return {
            "clean": self.clean,
            "findings": [finding.to_dict() for finding in self.findings],
            "files": list(self.files),
        }


@dataclass
class _FileDiff:
    path: str
    added: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    added_lines: int = 0
    removed_lines: int = 0


def _iter_file_diffs(diff: str):
    """Split a unified diff into per-file ``_FileDiff`` records.

    A ``diff --git``/``+++``/``---`` header starts a file; ``+``/``-`` lines
    (excluding the ``+++``/``---`` headers) accumulate onto it. A bare diff with
    no ``diff --git`` header still parses (one unnamed file), so a caller may
    feed a single-file hunk."""
    current: _FileDiff | None = None
    new_path = None
    for raw in (diff or "").splitlines():
        if raw.startswith("diff --git "):
            if current is not None:
                yield current
            # ``diff --git a/x b/x`` -- the b/ side is the path after the change.
            parts = raw.split(" b/", 1)
            new_path = parts[1].strip() if len(parts) == 2 else raw[len("diff --git "):].strip()
            current = _FileDiff(path=new_path or "")
            continue
        if raw.startswith("+++ "):
            target = raw[4:].strip()
            if target != "/dev/null":
                new_path = target[2:] if target.startswith(("a/", "b/")) else target
                if current is None:
                    current = _FileDiff(path=new_path)
                else:
                    current.path = new_path
            elif current is not None:
                # A deletion to ``/dev/null`` keeps the original path.
                current.path = current.path or new_path or ""
            continue
        if raw.startswith("--- "):
            continue
        if raw.startswith("@@ ") or raw.startswith("@@"):
            if current is None:
                current = _FileDiff(path=new_path or "")
            continue
        if current is None:
            continue
        if raw.startswith("+"):
            current.added.append(raw[1:])
            current.added_lines += 1
        elif raw.startswith("-"):
            current.removed.append(raw[1:])
            current.removed_lines += 1
    if current is not None:
        yield current


def _is_test_path(path: str) -> bool:
    return bool(_TEST_PATH.search(path or ""))


def _is_task_doc(path: str) -> bool:
    return bool(_TASK_DOC.search(path or ""))


def _test_defs(lines):
    return [(line.strip(), _TEST_DEF.match(line) or _TEST_CLASS.match(line))
            for line in lines]


def analyze_diff(diff: str) -> ShrinkageReport:
    """Flag every shrinkage in ``diff``, or return a clean report.

    ``diff`` is unified-diff text (``git diff``/``git show`` output). The
    analyzer reports, with the exact offending line:

    * ``deleted-test-function`` -- a ``def test_*``/``class Test*`` header that
      exists only on the ``-`` side;
    * ``deleted-test-file`` -- a whole test file deleted (every line removed, no
      line added);
    * ``added-skip-marker`` -- a newly **added** ``pytest.mark.skip``/
      ``unittest.skip``/``xfail`` decorator or ``.skip(``/``.xfail(`` call;
    * ``weakened-acceptance-criteria`` -- an acceptance criterion removed or
      edited in a ``tasks.md``/``plan.md`` (a criterion line with no identical
      line on the ``+`` side).

    Zero false positives: a diff that merely adds tests, renames a function
    (the new name appears on the ``+`` side), edits prose in ``plan.md``, or
    touches no test/task file yields an empty report."""
    findings: list[Finding] = []
    files: list[str] = []
    for filediff in _iter_file_diffs(diff):
        path = filediff.path
        files.append(path)
        testy = _is_test_path(path)
        if testy:
            removed_defs = [(line, match) for line, match in _test_defs(filediff.removed)
                            if match]
            added_defs = [(line, match) for line, match in _test_defs(filediff.added)
                          if match]
            # A *deletion* is a net loss of test definitions. A rename or a
            # reorder keeps the count, so pairing the defs removed against the
            # defs added (never by name alone) leaves a rename clean.
            surplus = len(removed_defs) - len(added_defs)
            for line, match in removed_defs[:max(surplus, 0)]:
                findings.append(Finding(
                    "deleted-test-function", path, line.strip(),
                    f"test {match.group(1)!r} is removed; a test may be deleted only "
                    "with an independent reviewer and a recorded ruling"))
            if filediff.removed_lines and not filediff.added_lines:
                findings.append(Finding(
                    "deleted-test-file", path, f"{filediff.removed_lines} line(s) removed",
                    "the whole test file is deleted; that needs an independent reviewer "
                    "and a recorded ruling before it lands"))
        for line in filediff.added:
            if _SKIP_MARKER.search(line):
                findings.append(Finding(
                    "added-skip-marker", path, line.strip(),
                    "a skip/xfail marker is added; skipping a test needs an independent "
                    "reviewer and a recorded ruling"))
        if _is_task_doc(path):
            added_set = set(line.strip() for line in filediff.added)
            for line in filediff.removed:
                stripped = line.strip()
                if not stripped or not _CRITERION.match(line):
                    continue
                if stripped in added_set:
                    # Reordered/reindented but present: not a removal.
                    continue
                findings.append(Finding(
                    "weakened-acceptance-criteria", path, stripped,
                    "an acceptance criterion is edited or removed; that needs an "
                    "independent reviewer and a recorded ruling"))
    # Stable, deterministic order: by kind, then path, then the line itself.
    findings.sort(key=lambda f: (f.kind, f.path, f.line))
    return ShrinkageReport(findings=tuple(findings), files=tuple(files))


def render_report(report: ShrinkageReport) -> str:
    """One honest block: ``clean`` or each finding with its required reviewer.

    Never an empty string: a clean report says so explicitly, so a reader can
    never mistake "nothing rendered" for "nothing checked"."""
    if report.clean:
        return "shrinkage: clean — no test deleted, no skip added, no criterion weakened\n"
    lines = [f"shrinkage: {len(report.findings)} finding(s) needing review"]
    for finding in report.findings:
        lines.append(f"  - {finding.kind}: {finding.path}: {finding.line}")
        lines.append(f"    {finding.detail}")
    return "\n".join(lines) + "\n"
