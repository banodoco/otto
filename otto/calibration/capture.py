"""Capture one calibration case from a repository commit, reproducibly.

A case is only worth adding if someone else can rebuild exactly what it graded:
the pristine ``base_sha`` the actor starts from, the human ``reference_sha`` a
correct answer lands on, the brief whose bytes were hashed, the scope and checks,
and the rubric.  This module turns a commit pair into that record, and -- by
default -- refuses to record a case whose visible check does not actually
discriminate (red on the untouched base, green on the reference).

Nothing here fetches: ``git rev-parse``, ``git remote get-url``, ``git diff`` and
``git show`` read the local repository, and the control run reuses the same
offline sandbox the campaigns use.  Standard-library only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence

from otto.calibration import sandbox, snapshot
from otto.calibration.corpus import (
    _canonical_kind,
    _check_from,
    _rubric_from,
    _validate_case_id,
    _validate_rel_path,
)
from otto.calibration.models import CaseSpec, CheckSpec, RubricSpec

__all__ = ["capture_case", "capture_from_commit"]

#: A resolved commit is always the full, unambiguous 40-hex object name.
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")

#: Fields ``rubric`` may carry; ``task_id`` is the case id, never re-declared.
_RUBRIC_KEYS = ("tier", "summary", "hard_stuff", "watch_outs")


# --------------------------------------------------------------------------- #
# git plumbing
# --------------------------------------------------------------------------- #


def _git_text(repo: Path, argv: Sequence[str], *, check: bool = True) -> str:
    result = snapshot._git(list(argv), cwd=Path(repo), check=check)
    return result.stdout.decode("utf-8", "replace").strip()


def _resolve_commit(repo: Path, rev: str) -> str:
    """Resolve ``rev`` to its exact 40-hex commit id, refusing anything else."""
    text = str(rev).strip()
    if not text:
        raise ValueError("a commit revision is required")
    resolved = _git_text(repo, ["rev-parse", "--verify", "--end-of-options", f"{text}^{{commit}}"])
    if not _COMMIT_RE.fullmatch(resolved):
        raise ValueError(f"git rev-parse {text!r}^{{commit}} did not yield a 40-hex id: {resolved!r}")
    return resolved


def _origin_url(repo: Path) -> str:
    """The ``origin`` remote URL, or ``""`` when the repository declares none."""
    result = snapshot._git(["remote", "get-url", "origin"], cwd=Path(repo), check=False)
    if result.returncode != 0:
        return ""
    return result.stdout.decode("utf-8", "replace").strip()


def _commit_date(repo: Path, sha: str) -> str:
    result = snapshot._git(["show", "-s", "--format=%cI", sha], cwd=Path(repo), check=False)
    return result.stdout.decode("utf-8", "replace").strip() if result.returncode == 0 else ""


def _diff_stat(repo: Path, base_sha: str, reference_sha: str) -> str:
    return _git_text(repo, ["diff", "--stat", "--no-color", base_sha, reference_sha], check=False)


def _changed_files(repo: Path, base_sha: str, reference_sha: str) -> list[str]:
    out = _git_text(repo, ["diff", "--name-only", base_sha, reference_sha])
    return [line for line in out.splitlines() if line.strip()]


def _is_test_path(path: str) -> bool:
    """Whether ``path`` names a test file (its name marks it, or a ``tests`` dir)."""
    pure = PurePosixPath(path)
    name = pure.name
    return (
        name.startswith("test_")
        or name.startswith("test.")
        or name.endswith("_test.py")
        or "tests" in pure.parts
    )


# --------------------------------------------------------------------------- #
# normalisers
# --------------------------------------------------------------------------- #


def _rel_paths(values: Any, *, what: str) -> tuple[str, ...] | None:
    if values is None:
        return None
    if isinstance(values, (str, bytes, Mapping)):
        raise TypeError(f"{what} must be a sequence of relative paths, not {type(values).__name__}")
    out: list[str] = []
    for item in values:
        out.append(_validate_rel_path(str(item), what=what))
    return tuple(out)


def _normalise_rubric(value: Any, *, case_id: str) -> RubricSpec | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise TypeError(f"rubric must be a table of {_RUBRIC_KEYS}, not {type(value).__name__}")
    return _rubric_from(dict(value), root=Path("."), case_id=case_id, what="rubric")


def _rubric_payload(rubric: RubricSpec | None) -> dict | None:
    """The loadable form: the reviewer fields only, so a ``spec`` pointer accepts it."""
    if rubric is None:
        return None
    return {
        "tier": rubric.tier,
        "summary": rubric.summary,
        "hard_stuff": list(rubric.hard_stuff),
        "watch_outs": list(rubric.watch_outs),
    }


def _default_builder(case: CaseSpec, check: CheckSpec) -> list[str]:
    """Resolve a check that already carries its own argv.

    A check declared by runner name needs the corpus's runner table, which capture
    does not have; pass ``runner_cmd_builder`` (e.g. from a loaded corpus) for that.
    """
    try:
        return list(check.argv())
    except KeyError as exc:
        raise ValueError(
            f"case {case.id!r}: {exc}; capture checks must carry their own command, "
            "or a runner_cmd_builder must be supplied"
        ) from exc


# --------------------------------------------------------------------------- #
# capture
# --------------------------------------------------------------------------- #


def _verify_controls(
    case: CaseSpec,
    repo: Path,
    *,
    runner_cmd_builder,
    pin: Path | None,
) -> dict:
    """Unpack the base tree and prove the visible check is red then green."""
    builder = runner_cmd_builder or _default_builder
    with tempfile.TemporaryDirectory(prefix="otto-capture-") as tmp:
        root = Path(tmp)
        base = root / "base"
        snapshot.unpack_commit(Path(repo), case.base_sha, base)
        return sandbox.run_controls(
            case, Path(repo), base, root / "controls",
            runner_cmd_builder=builder, pin=pin,
        )


def capture_case(
    repo: Path,
    *,
    case_id: str,
    route: str,
    base_sha: str,
    reference_sha: str,
    brief: str,
    writable: Sequence[str] | None,
    overlay: Sequence[str] | None,
    visible: Any,
    hidden: Any,
    out_dir: Path,
    kind: str = "implementation",
    context: Sequence[str] = (),
    clean_configs: Sequence[str] = (),
    rubric: Mapping[str, Any] | None = None,
    verify_controls: bool = True,
    runner_cmd_builder=None,
    pin: Path | None = None,
) -> dict:
    """Record one recreatable case under ``<out_dir>/<case_id>.json``.

    ``base_sha`` and ``reference_sha`` are resolved to exact 40-hex commits; the
    ``origin`` URL, both commit dates and the ``base..reference`` diff stat are
    captured alongside the brief and its digest.  With ``verify_controls`` (the
    default) the visible check is run red-then-green in the offline sandbox and a
    case that does not discriminate is refused -- nothing is written.
    """
    repo = Path(repo)
    if not repo.is_dir():
        raise ValueError(f"capture repository {repo} is not a directory")
    case_id = _validate_case_id(str(case_id), what="capture")
    if not isinstance(brief, str):
        raise TypeError(f"brief must be text, not {type(brief).__name__}")

    resolved_base = _resolve_commit(repo, base_sha)
    resolved_reference = _resolve_commit(repo, reference_sha)
    brief_sha256 = hashlib.sha256(brief.encode("utf-8")).hexdigest()
    writable_paths = _rel_paths(writable, what="writable")
    context_paths = _rel_paths(context, what="context") or ()
    overlay_paths = _rel_paths(overlay, what="overlay") or ()
    clean_paths = _rel_paths(clean_configs, what="clean_configs") or ()
    visible_check = _check_from(visible, what="visible")
    hidden_check = _check_from(hidden, what="hidden")
    rubric_spec = _normalise_rubric(rubric, case_id=case_id)

    case = CaseSpec(
        id=case_id,
        route=str(route),
        kind=_canonical_kind(kind),
        repo="",
        base_sha=resolved_base,
        reference_sha=resolved_reference,
        brief=brief,
        brief_sha256=brief_sha256,
        writable=writable_paths,
        context=tuple(context_paths),
        overlay=tuple(overlay_paths),
        visible=visible_check,
        hidden=hidden_check,
        rubric=rubric_spec,
        clean_configs=tuple(clean_paths),
        extra={},
    )

    out_dir = Path(out_dir)
    target = out_dir / f"{case_id}.json"

    if verify_controls:
        result = _verify_controls(case, repo, runner_cmd_builder=runner_cmd_builder, pin=pin)
        if not result.get("ok"):
            if target.exists():
                target.unlink()
            raise RuntimeError(
                f"capture {case_id!r}: the visible check did not discriminate "
                f"({result.get('reason')})"
            )

    payload = {
        "id": case_id,
        "route": str(route),
        "kind": case.kind,
        "repo_url": _origin_url(repo),
        "base_sha": resolved_base,
        "reference_sha": resolved_reference,
        "base_commit_date": _commit_date(repo, resolved_base),
        "reference_commit_date": _commit_date(repo, resolved_reference),
        "reference_diff_stat": _diff_stat(repo, resolved_base, resolved_reference),
        "brief": brief,
        "brief_sha256": brief_sha256,
        "writable": list(writable_paths) if writable_paths is not None else None,
        "context": list(context_paths),
        "overlay": list(overlay_paths),
        "visible": visible_check.to_dict() if visible_check is not None else None,
        "hidden": hidden_check.to_dict() if hidden_check is not None else None,
        "clean_configs": list(clean_paths),
        "rubric": _rubric_payload(rubric_spec),
        "captured_at": _utc_now(),
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write(target, json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")
    return payload


def capture_from_commit(
    repo: Path,
    reference_sha: str,
    *,
    case_id: str,
    route: str,
    brief: str,
    out_dir: Path,
    base_sha: str | None = None,
    writable: Sequence[str] | None = None,
    overlay: Sequence[str] | None = None,
    visible: Any = None,
    hidden: Any = None,
    kind: str = "implementation",
    context: Sequence[str] = (),
    clean_configs: Sequence[str] = (),
    rubric: Mapping[str, Any] | None = None,
    verify_controls: bool = True,
    runner_cmd_builder=None,
    pin: Path | None = None,
) -> dict:
    """Capture a case from a merged commit, defaulting the base to ``<rev>^1``.

    When ``writable`` is not given it is the exact set of files the commit changed
    against its base, and ``overlay`` is the test files within that set, so a
    one-commit task needs nothing but its id and brief.
    """
    repo = Path(repo)
    if not repo.is_dir():
        raise ValueError(f"capture repository {repo} is not a directory")
    resolved_reference = _resolve_commit(repo, reference_sha)
    if base_sha is None:
        resolved_base = _resolve_commit(repo, f"{reference_sha}^1")
    else:
        resolved_base = _resolve_commit(repo, base_sha)

    if writable is None:
        writable = _changed_files(repo, resolved_base, resolved_reference)
    if overlay is None:
        overlay = [path for path in writable if _is_test_path(path)]

    return capture_case(
        repo,
        case_id=case_id,
        route=route,
        base_sha=resolved_base,
        reference_sha=resolved_reference,
        brief=brief,
        writable=writable,
        overlay=overlay,
        visible=visible,
        hidden=hidden,
        out_dir=out_dir,
        kind=kind,
        context=context,
        clean_configs=clean_configs,
        rubric=rubric,
        verify_controls=verify_controls,
        runner_cmd_builder=runner_cmd_builder,
        pin=pin,
    )


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #


def _utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def _atomic_write(target: Path, text: str) -> None:
    """Write ``target`` in one rename so a reader never sees a half-written case."""
    scratch = target.with_name(f".{target.name}.tmp")
    scratch.write_text(text, encoding="utf-8")
    os.replace(scratch, target)
