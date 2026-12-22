"""Corpus loading: a repo-agnostic ``corpus.toml`` plus an isolated legacy adapter.

A corpus declares cases without knowing anything about the repository under test:
where each case's code comes from, which files a submission may touch, which
checks prove it, which configuration files must be restored clean, and what the
reviewer's rubric is.

Two loaders exist:

``_load_toml_corpus``
    The supported format.  :mod:`tomllib` (stdlib) reads ``corpus.toml``;
    runners, clean config files, per-case JSON specs and rubrics are declared by
    the corpus, never assumed by this module.
``_load_legacy_corpus``
    An adapter for the pre-subsystem layout (route directories of JSON case
    specs plus ``cases.json``, ``briefs/`` and ``rubrics.json``).  Every
    layout-specific noun lives in that one section; nothing else in this module
    (or the package) names a mid-2026 replay harness or its repositories.
"""
from __future__ import annotations

import hashlib
import json
import re
import tomllib
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence

from otto.calibration.models import (
    CaseSpec,
    CheckSpec,
    Corpus,
    RubricSpec,
    canonical_json,
)

# Re-exported from ``models`` (their single definition home) so callers can take
# the whole corpus vocabulary from one import.
__all__ = [
    "CORPUS_FILENAME",
    "CaseSpec",
    "CheckSpec",
    "Corpus",
    "RubricSpec",
    "load_corpus",
    "render_rubric_markdown",
]

CORPUS_FILENAME = "corpus.toml"

#: Top-level ``corpus.toml`` keys this loader understands.
_TOML_TOP_LEVEL = frozenset({"id", "description", "repos", "runners", "rubrics", "cases"})

#: Per-case keys the model names.  Anything else is preserved verbatim in
#: ``CaseSpec.extra`` rather than rejected, so a corpus may carry its own metadata.
_TOML_CASE_KEYS = frozenset(
    {
        "spec",
        "kind",
        "repo",
        "route",
        "base",
        "base_sha",
        "reference",
        "reference_sha",
        "brief",
        "brief_file",
        "brief_sha256",
        "writable",
        "context",
        "overlay",
        "clean_configs",
        "visible",
        "hidden",
        "rubric",
    }
)

_CHECK_KEYS = frozenset({"runner", "selectors", "command", "env_name"})


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #


def load_corpus(path: Path, route: str | None = None, *, legacy: bool | None = None) -> Corpus:
    """Load a corpus from ``path`` (a ``corpus.toml``, or a corpus directory).

    ``route`` restricts the loaded cases to a single declared route (``None``
    keeps every case).  ``legacy`` pins the loader, which matters while a corpus
    is mid-migration and both layouts sit side by side: ``True`` always uses the
    legacy adapter, ``False`` requires ``corpus.toml`` and fails without it, and
    ``None`` (the default) prefers ``corpus.toml`` and falls back to the legacy
    layout only when no ``corpus.toml`` is present.
    """
    root = Path(path)
    corpus_file = root if root.is_file() else root / CORPUS_FILENAME
    if legacy is not None:
        if root.is_file():
            raise ValueError(f"Load a corpus from its directory, not the file {root}")
        if not root.is_dir():
            raise ValueError(f"corpus path {root} is neither a directory nor a file")
        if legacy:
            return _load_legacy_corpus(root, route)
        if not corpus_file.is_file():
            raise ValueError(f"{root} declares no {CORPUS_FILENAME}")
    if corpus_file.is_file():
        return _load_toml_corpus(corpus_file.parent, corpus_file, route)
    if not root.is_dir():
        raise ValueError(f"corpus path {root} is neither a directory nor a file")
    if _looks_like_legacy_corpus(root):
        return _load_legacy_corpus(root, route)
    raise ValueError(
        f"{root} declares no {CORPUS_FILENAME} and no legacy corpus layout"
    )


def render_rubric_markdown(rubric: RubricSpec) -> str:
    """Deterministic reviewer-side markdown for ``rubric``.

    Rendered into a blind packet and read by the reviewer; it is never written
    into an author's brief.
    """
    lines = [f"# Rubric: {rubric.task_id}", ""]
    if rubric.tier:
        lines += [f"Tier: {rubric.tier}", ""]
    lines += ["## Summary", "", str(rubric.summary).strip(), "", "## Hard stuff to verify", ""]
    lines += [f"{index}. {item.strip()}" for index, item in enumerate(rubric.hard_stuff, 1)]
    lines += ["", "## Watch outs / superficial traps", ""]
    lines += [f"{index}. {item.strip()}" for index, item in enumerate(rubric.watch_outs, 1)]
    return "\n".join(lines).rstrip() + "\n"


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #


def _str_list(value: Any, *, what: str) -> list[str]:
    if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, Sequence):
        raise TypeError(f"{what} must be a sequence of strings, got {type(value).__name__}")
    return [str(item) for item in value]


def _string_map(value: Any, *, what: str) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(f"{what} must be a table of strings")
    return {str(key): str(item) for key, item in value.items()}


#: A case id becomes a directory name, a blind-packet key and a ledger column, so
#: it may never carry a path separator or a traversal segment.
_CASE_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _validate_case_id(case_id: str, *, what: str) -> str:
    """Reject any id that could escape its own directory when used as a name."""
    if case_id in (".", "..") or not _CASE_ID_RE.fullmatch(case_id):
        raise ValueError(
            f"{what}: id {case_id!r} must match {_CASE_ID_RE.pattern} "
            "(no separators and no traversal)"
        )
    return case_id


def _validate_rel_path(path: str, *, what: str) -> str:
    """Reject a corpus path that is empty, absolute or climbs out of its root."""
    text = str(path)
    if not text:
        raise ValueError(f"{what}: path must be a non-empty relative path")
    pure = PurePosixPath(text)
    if pure.is_absolute() or text.startswith("/") or ".." in pure.parts:
        raise ValueError(
            f"{what}: path {text!r} must be a relative path without '..' or a leading '/'"
        )
    return text


def _validate_case_paths(paths: Sequence[str], *, what: str) -> None:
    for path in paths:
        _validate_rel_path(path, what=what)


def _confine_case(case: CaseSpec, *, what: str) -> CaseSpec:
    """Enforce the id and relative-path invariants on one loaded case.

    Every ``CaseSpec`` either loader emits passes through here, so a corpus can
    never hand the rest of the harness a name or path that leaves the workspace:
    each declared path is relative, free of ``..`` segments, and the id is
    filename-safe.
    """
    _validate_case_id(case.id, what=what)
    for field in ("writable", "context", "overlay", "clean_configs"):
        values: Sequence[str] = getattr(case, field) or ()
        _validate_case_paths(values, what=f"{what}: {field}")
    return case


def _resolve(root: Path, value: Any, *, what: str) -> Path:
    candidate = Path(str(value))
    path = candidate if candidate.is_absolute() else root / candidate
    if not path.exists():
        raise ValueError(f"{what} points at missing path {path}")
    return path


def _canonical_kind(raw: Any) -> str:
    """Normalise a declared kind.  Only ``design`` and ``review`` are manual."""
    text = str(raw or "").strip() or "implementation"
    return text if text in ("design", "review") else "implementation"


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from error


def _case_digest_payload(case: CaseSpec) -> dict:
    payload = case.identity_payload()
    payload["context"] = list(case.context)
    payload["extra"] = dict(case.extra)
    payload["rubric"] = case.rubric.to_dict() if case.rubric is not None else None
    return payload


def _digest_corpus(
    corpus_id: str,
    repos: Mapping[str, str],
    runners: Mapping[str, Mapping[str, Any]],
    cases: Mapping[str, CaseSpec],
) -> str:
    """Content digest of everything that defines the corpus.

    Hashes are used instead of prose (``brief_sha256``, not the brief text), so
    the digest is a stable integrity check rather than a second copy of the
    corpus.
    """
    payload = {
        "id": corpus_id,
        "repos": {key: repos[key] for key in sorted(repos)},
        "runners": {key: dict(runners[key]) for key in sorted(runners)},
        "cases": {key: _case_digest_payload(cases[key]) for key in sorted(cases)},
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _digest_rubrics(cases: Mapping[str, CaseSpec]) -> str:
    payload = {
        key: cases[key].rubric.to_dict()
        for key in sorted(cases)
        if cases[key].rubric is not None
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _filter_route(cases: dict[str, CaseSpec], route: str | None) -> dict[str, CaseSpec]:
    if route is None:
        return dict(cases)
    return {key: case for key, case in cases.items() if case.route == route}


# --------------------------------------------------------------------------- #
# corpus.toml
# --------------------------------------------------------------------------- #


def _load_toml_corpus(root: Path, corpus_file: Path, route: str | None) -> Corpus:
    try:
        data = tomllib.loads(corpus_file.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{corpus_file} is not valid TOML: {error}") from error
    if not isinstance(data, Mapping):
        raise ValueError(f"{corpus_file} must declare a table")
    unknown = sorted(set(data) - _TOML_TOP_LEVEL)
    if unknown:
        raise ValueError(f"{corpus_file} declares unknown top-level keys: {', '.join(unknown)}")

    corpus_id = str(data.get("id") or root.name)
    repos = _string_map(data.get("repos"), what=f"{corpus_file}: [repos]")
    runners = _runners(data.get("runners"), what=f"{corpus_file}: [runners]")

    sidecar_path: Path | None = None
    sidecar: Mapping[str, Any] = {}
    rubrics_block = data.get("rubrics")
    if rubrics_block is not None:
        if not isinstance(rubrics_block, Mapping):
            raise TypeError(f"{corpus_file}: [rubrics] must be a table")
        unknown_rubric_keys = sorted(set(rubrics_block) - {"path"})
        if unknown_rubric_keys:
            raise ValueError(
                f"{corpus_file}: [rubrics] declares unknown keys: {', '.join(unknown_rubric_keys)}"
            )
        if rubrics_block.get("path"):
            sidecar_path = _resolve(root, rubrics_block["path"], what=f"{corpus_file}: rubrics.path")
            loaded = _read_json(sidecar_path)
            if not isinstance(loaded, Mapping):
                raise TypeError(f"{sidecar_path} must map case ids to rubric tables")
            sidecar = loaded

    cases_block = data.get("cases")
    if not isinstance(cases_block, Mapping) or not cases_block:
        raise ValueError(f"{corpus_file} declares no [cases.<id>] tables")

    cases: dict[str, CaseSpec] = {}
    for raw_id, table in cases_block.items():
        case_id = str(raw_id)
        cases[case_id] = _case_from_table(root, case_id, table, sidecar)

    if sidecar_path is not None:
        rubrics_sha256 = hashlib.sha256(sidecar_path.read_bytes()).hexdigest()
    else:
        rubrics_sha256 = _digest_rubrics(cases)

    filtered = _filter_route(cases, route)
    return Corpus(
        id=corpus_id,
        root=root,
        repos=repos,
        runners=runners,
        cases=filtered,
        rubrics_sha256=rubrics_sha256,
        corpus_sha256=_digest_corpus(corpus_id, repos, runners, cases),
        legacy=False,
    )


def _case_from_table(
    root: Path, case_id: str, table: Any, sidecar: Mapping[str, Any]
) -> CaseSpec:
    if not isinstance(table, Mapping):
        raise TypeError(f"case {case_id!r} must be a table")
    data: dict[str, Any] = {}
    spec_ref = table.get("spec")
    if spec_ref is not None:
        spec_path = _resolve(root, spec_ref, what=f"case {case_id!r}: spec")
        loaded = _read_json(spec_path)
        if not isinstance(loaded, Mapping):
            raise TypeError(f"{spec_path} must be a table of case fields")
        data.update(loaded)
    data.update({key: value for key, value in table.items() if key != "spec"})

    brief, brief_sha256 = _resolve_brief(data, root=root, case_id=case_id)
    kind_raw = str(data.get("kind") or "").strip()
    kind = _canonical_kind(kind_raw)
    extra = {key: value for key, value in data.items() if key not in _TOML_CASE_KEYS}
    if kind_raw and kind_raw != kind:
        extra.setdefault("kind_raw", kind_raw)

    rubric = _rubric_from(
        data.get("rubric"), root=root, case_id=case_id, what=f"case {case_id!r}: rubric"
    )
    if rubric is None and case_id in sidecar:
        rubric = _rubric_from(
            sidecar[case_id], root=root, case_id=case_id, what=f"rubrics sidecar: {case_id!r}"
        )

    writable = data.get("writable")
    case = CaseSpec(
        id=case_id,
        route=str(data.get("route") or ""),
        kind=kind,
        repo=str(data.get("repo") or ""),
        base_sha=str(data.get("base_sha") or data.get("base") or ""),
        reference_sha=str(data.get("reference_sha") or data.get("reference") or ""),
        brief=brief,
        brief_sha256=brief_sha256,
        writable=None if writable is None else tuple(_str_list(writable, what=f"case {case_id!r}: writable")),
        context=tuple(_str_list(data.get("context") or [], what=f"case {case_id!r}: context")),
        overlay=tuple(_str_list(data.get("overlay") or [], what=f"case {case_id!r}: overlay")),
        visible=_check_from(data.get("visible"), what=f"case {case_id!r}: visible"),
        hidden=_check_from(data.get("hidden"), what=f"case {case_id!r}: hidden"),
        rubric=rubric,
        clean_configs=tuple(
            _str_list(data.get("clean_configs") or [], what=f"case {case_id!r}: clean_configs")
        ),
        extra=extra,
    )
    return _confine_case(case, what=f"{root / CORPUS_FILENAME}: case {case_id!r}")


def _resolve_brief(data: Mapping[str, Any], *, root: Path, case_id: str) -> tuple[str, str]:
    """Return ``(brief_text, sha256)``.

    ``brief_file`` is hashed as raw bytes; an inline ``brief`` as UTF-8.  A
    declared ``brief_sha256`` that disagrees with the brief actually loaded is
    drift, and loading fails rather than papering over it.
    """
    declared = data.get("brief_sha256")
    brief_file = data.get("brief_file")
    if brief_file is not None:
        path = _resolve(root, brief_file, what=f"case {case_id!r}: brief_file")
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
    elif data.get("brief") is not None:
        text = str(data["brief"])
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    else:
        return "", ("" if declared is None else str(declared))
    if declared is not None and str(declared) != digest:
        raise ValueError(
            f"case {case_id!r} brief drift: computed {digest} but declared {declared}"
        )
    return text, digest


def _runners(value: Any, *, what: str) -> dict[str, dict]:
    """Normalise the ``[runners.<name>]`` tables.

    Canonical keys are ``cmd`` (argv prefix), ``cwd`` and ``env``; any other key
    is preserved for the caller.  ``CheckSpec.argv(runners)`` appends selectors
    to ``cmd``.
    """
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(f"{what} must be a table of runner tables")
    runners: dict[str, dict] = {}
    for raw_name, table in value.items():
        name = str(raw_name)
        if not isinstance(table, Mapping):
            raise TypeError(f"{what}: runner {name!r} must be a table")
        declared: dict[str, Any] = {}
        cmd = table.get("cmd")
        if cmd is not None:
            declared["cmd"] = _str_list(cmd, what=f"{what}: runner {name!r}.cmd")
            if not declared["cmd"]:
                raise ValueError(f"{what}: runner {name!r}.cmd is empty")
        cwd = table.get("cwd")
        if cwd is not None:
            declared["cwd"] = str(cwd)
        else:
            declared["cwd"] = None
        env = table.get("env")
        declared["env"] = _string_map(env, what=f"{what}: runner {name!r}.env")
        declared.update({str(key): item for key, item in table.items() if key not in declared})
        runners[name] = declared
    return runners


def _check_from(value: Any, *, what: str) -> CheckSpec | None:
    """Build a :class:`CheckSpec`.

    Accepted spellings: a runner name, a full argv array, or a table with
    ``runner``/``selectors``/``command``/``env_name``.
    """
    if value is None:
        return None
    if isinstance(value, str):
        return CheckSpec(runner=value)
    if isinstance(value, Mapping):
        unknown = sorted(set(value) - _CHECK_KEYS)
        if unknown:
            raise ValueError(f"{what} declares unknown keys: {', '.join(unknown)}")
        command = value.get("command")
        argv = None if command is None else _str_list(command, what=f"{what}.command")
        runner = value.get("runner")
        if not runner and argv is None:
            raise ValueError(f"{what} declares neither a runner nor a command")
        env_name = value.get("env_name")
        return CheckSpec(
            runner=str(runner or "custom"),
            selectors=tuple(_str_list(value.get("selectors") or [], what=f"{what}.selectors")),
            command=None if argv is None else tuple(argv),
            env_name=None if env_name is None else str(env_name),
        )
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        argv = _str_list(value, what=what)
        if not argv:
            raise ValueError(f"{what} declares an empty argv")
        return CheckSpec(runner="custom", command=tuple(argv))
    raise TypeError(f"{what} must be a runner name, an argv array or a table")


def _rubric_from(value: Any, *, root: Path, case_id: str, what: str) -> RubricSpec | None:
    """Build a :class:`RubricSpec` from an inline table or a root-relative JSON path."""
    if value is None:
        return None
    if isinstance(value, str):
        path = _resolve(root, value, what=what)
        value = _read_json(path)
    if not isinstance(value, Mapping):
        raise TypeError(f"{what} must be a table or a path to a JSON table")
    unknown = sorted(set(value) - {"tier", "summary", "hard_stuff", "watch_outs"})
    if unknown:
        raise ValueError(f"{what} declares unknown keys: {', '.join(unknown)}")
    return RubricSpec(
        task_id=case_id,
        tier=str(value.get("tier") or ""),
        summary=str(value.get("summary") or ""),
        hard_stuff=tuple(_str_list(value.get("hard_stuff") or [], what=f"{what}.hard_stuff")),
        watch_outs=tuple(_str_list(value.get("watch_outs") or [], what=f"{what}.watch_outs")),
    )


# --------------------------------------------------------------------------- #
# Legacy adapter (layout-specific; keep every legacy noun inside this section)
# --------------------------------------------------------------------------- #

_LEGACY_CASES_FILENAME = "cases.json"
_LEGACY_RUBRICS_FILENAME = "rubrics.json"
_LEGACY_SPEC_DIRNAME = "corpus"
_LEGACY_BRIEFS_DIRNAME = "briefs"

#: The pre-subsystem harness derived a fetch URL from the repository file name
#: (``<name>.git`` -> ``https://github.com/<org>/<prefix>-<name>.git``).  A case
#: may override this with ``repo_url``; nothing outside this section knows it.
_LEGACY_REMOTE_TEMPLATE = "https://github.com/banodoco/astrid-{stem}.git"

_LEGACY_SPEC_CONSUMED = frozenset(
    {
        "id",
        "route",
        "kind",
        "repo",
        "base",
        "reference",
        "brief",
        "writable",
        "context",
        "overlay",
        "visible",
        "hidden",
        "clean_configs",
    }
)
_LEGACY_META_CONSUMED = frozenset({"task", "kind", "route", "repo", "base", "reference", "prompt_sha256"})


def _looks_like_legacy_corpus(root: Path) -> bool:
    if (root / _LEGACY_CASES_FILENAME).is_file() or (root / _LEGACY_RUBRICS_FILENAME).is_file():
        return True
    for base in (root / _LEGACY_SPEC_DIRNAME, root):
        if base.is_dir() and any(child.is_dir() and any(child.glob("*.json")) for child in base.iterdir()):
            return True
    return False


def _load_legacy_corpus(path: Path, route: str | None = None) -> Corpus:
    """Load the pre-subsystem layout into the same :class:`Corpus` model.

    ``prompt_sha256`` (the brief file digest), ``frozen_sha256`` (the input tree
    digest) and ``rubrics_sha256`` are read from the corpus and carried through
    verbatim -- none of them is recomputed from a hardcoded expectation, and a
    brief whose bytes no longer match its recorded ``prompt_sha256`` fails the
    load instead of silently judging a different task.
    """
    root = _legacy_root(Path(path))
    specs = _legacy_specs(root)
    meta = _legacy_json_map(root / _LEGACY_CASES_FILENAME)
    rubrics = _legacy_json_map(root / _LEGACY_RUBRICS_FILENAME)
    if not specs and not meta:
        raise ValueError(f"{root} contains no legacy case specifications")

    cases: dict[str, CaseSpec] = {}
    for case_id in sorted(set(specs) | set(meta)):
        spec, route_dir = specs.get(case_id, ({}, ""))
        cases[case_id] = _legacy_case(
            root,
            case_id,
            spec=spec,
            route_dir=route_dir,
            meta=meta.get(case_id, {}),
            rubric=rubrics.get(case_id),
        )

    repos: dict[str, str] = {}
    for case in cases.values():
        if not case.repo or case.repo in repos:
            continue
        declared = case.extra.get("repo_url") or case.extra.get("url")
        repos[case.repo] = (
            str(declared)
            if declared
            else _LEGACY_REMOTE_TEMPLATE.format(stem=Path(case.repo).stem)
        )

    rubrics_file = root / _LEGACY_RUBRICS_FILENAME
    rubrics_sha256 = (
        hashlib.sha256(rubrics_file.read_bytes()).hexdigest()
        if rubrics_file.is_file()
        else _digest_rubrics(cases)
    )

    corpus_id = root.name or "legacy"
    filtered = _filter_route(cases, route)
    return Corpus(
        id=corpus_id,
        root=root,
        repos=repos,
        runners={},
        cases=filtered,
        rubrics_sha256=rubrics_sha256,
        corpus_sha256=_digest_corpus(corpus_id, repos, {}, cases),
        legacy=True,
    )


def _legacy_root(path: Path) -> Path:
    """Resolve the directory that holds the legacy metadata files."""
    if (path / _LEGACY_CASES_FILENAME).is_file() or (path / _LEGACY_RUBRICS_FILENAME).is_file():
        return path
    if path.name == _LEGACY_SPEC_DIRNAME and path.parent.is_dir():
        return path.parent
    return path


def _legacy_json_map(path: Path) -> dict[str, dict]:
    if not path.is_file():
        return {}
    data = _read_json(path)
    if not isinstance(data, Mapping):
        raise TypeError(f"{path} must map case ids to records")
    return {str(key): dict(value) for key, value in data.items() if isinstance(value, Mapping)}


def _legacy_specs(root: Path) -> dict[str, tuple[dict, str]]:
    """Map case id -> (spec table, route hint taken from the directory name)."""
    base = root / _LEGACY_SPEC_DIRNAME if (root / _LEGACY_SPEC_DIRNAME).is_dir() else root
    found: dict[str, tuple[dict, str]] = {}
    if not base.is_dir():
        return found
    for child in sorted(item for item in base.iterdir() if item.is_dir()):
        for spec_file in sorted(child.glob("*.json")):
            data = _read_json(spec_file)
            if not isinstance(data, Mapping):
                raise TypeError(f"{spec_file} must be a table")
            case_id = str(data.get("id") or spec_file.stem)
            found[case_id] = (dict(data), child.name)
    return found


def _legacy_case(
    root: Path,
    case_id: str,
    *,
    spec: Mapping[str, Any],
    route_dir: str,
    meta: Mapping[str, Any],
    rubric: Mapping[str, Any] | None,
) -> CaseSpec:
    brief_file = root / _LEGACY_BRIEFS_DIRNAME / f"{case_id}.md"
    expected = meta.get("prompt_sha256")
    if brief_file.is_file():
        raw = brief_file.read_bytes()
        brief = raw.decode("utf-8")
        brief_sha256 = hashlib.sha256(raw).hexdigest()
        if expected is not None and str(expected) != brief_sha256:
            raise ValueError(
                f"{case_id} brief drift: computed {brief_sha256} but recorded {expected}"
            )
    elif spec.get("brief") is not None or meta.get("brief") is not None:
        brief = str(spec.get("brief") or meta.get("brief"))
        brief_sha256 = hashlib.sha256(brief.encode("utf-8")).hexdigest()
    else:
        brief = ""
        brief_sha256 = "" if expected is None else str(expected)

    kind_raw = str(meta.get("kind") or spec.get("kind") or "").strip()
    kind = _canonical_kind(kind_raw)

    extra: dict[str, Any] = {}
    for source, consumed in ((spec, _LEGACY_SPEC_CONSUMED), (meta, _LEGACY_META_CONSUMED)):
        for key, value in source.items():
            if key not in consumed:
                extra[str(key)] = value
    if kind_raw and kind_raw != kind:
        extra.setdefault("kind_raw", kind_raw)

    writable = spec.get("writable")
    case = CaseSpec(
        id=case_id,
        route=str(spec.get("route") or meta.get("route") or route_dir or ""),
        kind=kind,
        repo=str(meta.get("repo") or spec.get("repo") or ""),
        base_sha=str(spec.get("base") or meta.get("base") or ""),
        reference_sha=str(spec.get("reference") or meta.get("reference") or ""),
        brief=brief,
        brief_sha256=brief_sha256,
        writable=None if writable is None else tuple(str(item) for item in writable),
        context=tuple(str(item) for item in spec.get("context") or ()),
        overlay=tuple(str(item) for item in spec.get("overlay") or ()),
        visible=_legacy_check(spec.get("visible")),
        hidden=_legacy_check(spec.get("hidden")),
        rubric=_legacy_rubric(case_id, rubric),
        clean_configs=tuple(str(item) for item in spec.get("clean_configs") or ()),
        extra=extra,
    )
    return _confine_case(case, what=f"{root}: legacy case {case_id!r}")


def _legacy_check(value: Any) -> CheckSpec | None:
    """Legacy checks store a complete argv, so the command is authoritative."""
    if not value:
        return None
    if isinstance(value, (str, bytes, Mapping)):
        raise TypeError(f"legacy check must be an argv array, got {type(value).__name__}")
    argv = tuple(str(item) for item in value)
    return CheckSpec(runner="custom", command=argv) if argv else None


def _legacy_rubric(case_id: str, entry: Mapping[str, Any] | None) -> RubricSpec | None:
    if entry is None:
        return None
    return RubricSpec(
        task_id=case_id,
        tier=str(entry.get("tier") or ""),
        summary=str(entry.get("summary") or ""),
        hard_stuff=tuple(str(item) for item in entry.get("hard_stuff") or ()),
        watch_outs=tuple(str(item) for item in entry.get("watch_outs") or ()),
    )
