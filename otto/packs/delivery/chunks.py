"""Mechanical chunk classification and immutable chunk admission.

A *chunk* is one small, bounded piece of work: one repository, one lane, one
pull request. These helpers decide in one place whether a chunk is `routine`
or `complex`, bind an admission to the SHA-256 of the chunk's exact text, and
re-evaluate the real pull-request diff before merge.

The module is pure and workspace-neutral. It names no workspace, repository
or operator command, and it reads nothing: the caller supplies the
observations it already holds (the paths a chunk touches, the repositories
and lanes it names, its deletion count) and its own `protected_paths`. Every
answer is fail-closed - an unknown, empty or ambiguous input is `complex`,
never `routine`.

Wiring is a workspace reader, not a second mechanism. A workspace's
transition-rules module calls `classify_chunk` over the chunk record it read,
recomputes `chunk_sha256` over that record's text, and projects both under
the `templates/dispatch/chunk-admit.toml` declaration, whose guards
re-verify identity, class, SHA and receipt. A card that spans more than one
repository declares its scope per repository, and `recheck_pr_scope` proves
the actual diff against that declaration one repository at a time rather than
as a single flattened path set; `otto.packs.delivery.landing_scope` owns that proof. Path
matching reuses the single root-anchored glob in `otto.checks._matches`; this
module adds no matcher.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from hashlib import sha256
from pathlib import PurePosixPath

from ...core.documents import matches as _matches
from .landing_scope import ScopeError, prove_scope, resolve_scope

__all__ = [
    "CHUNK_CLASSES", "CHUNK_COMPLEX", "CHUNK_ROUTINE", "DEFAULT_PROTECTED_PATHS",
    "ROUTINE_DELETION_LIMIT", "canonical_chunk_text", "chunk_sha256",
    "classify_chunk", "matches_protected_path", "recheck_pr_diff",
    "recheck_pr_scope", "resolve_protected_paths", "verify_chunk_admission",
]

CHUNK_ROUTINE = "routine"
CHUNK_COMPLEX = "complex"
CHUNK_CLASSES = (CHUNK_ROUTINE, CHUNK_COMPLEX)

# Deleted lines a routine chunk may carry; more is a sense-checked deletion.
ROUTINE_DELETION_LIMIT = 100

# Paths whose change can move an organisation's authority, its published
# guidance or its shipped shapes. A workspace extends these, never shrinks
# them silently: see resolve_protected_paths.
DEFAULT_PROTECTED_PATHS = (
    "otto/**",
    "guidance/**",
    "templates/**",
    "otto.toml",
    ".otto/**",
    ".github/workflows/**",
    "deploy/**",
)

_DIGEST_DOMAIN = "otto-chunk-v1\n"
_ACCEPT = "ACCEPT"


def resolve_protected_paths(declared: Sequence[str] | None = None) -> tuple[str, ...]:
    """The workspace's declared protected paths, extended over the defaults.

    Core keeps the pattern defaults; a workspace configures its own on top.
    """
    paths = list(DEFAULT_PROTECTED_PATHS)
    for pattern in declared or ():
        if not isinstance(pattern, str) or not pattern.strip():
            raise ValueError("protected paths must be nonempty strings")
        pattern = pattern.strip()
        if pattern not in paths:
            paths.append(pattern)
    return tuple(paths)


def matches_protected_path(path: str, protected_paths: Sequence[str] = DEFAULT_PROTECTED_PATHS) -> str | None:
    """The first protected pattern ``path`` matches, or None."""
    if not isinstance(path, str) or not path.strip():
        return None
    candidate = PurePosixPath(path.strip())
    for pattern in protected_paths:
        if _matches(candidate, pattern):
            return pattern
    return None


def canonical_chunk_text(content: str) -> str:
    """The immutable text a chunk SHA is taken over.

    Line endings and trailing whitespace are normalized, so a cosmetic reflow
    does not invalidate a receipt while any material edit does.
    """
    if not isinstance(content, str) or not content.strip():
        raise ValueError("chunk text must be a nonempty string")
    text = content.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"


def chunk_sha256(content: str) -> str:
    """Canonical SHA-256 over a chunk's exact text.

    The text is the chunk record itself: its proposed `tasks.md` rows, target
    repository and `pr_base` included, so a receipt accepted for a chunk is
    accepted for exactly those rows, that repository and that base.
    """
    return sha256((_DIGEST_DOMAIN + canonical_chunk_text(content)).encode("utf-8")).hexdigest()


def classify_chunk(*, touched_paths, repos, lanes, deleted_lines: int = 0,
                   changes_authority_or_schema: bool = False, declared_scope=None,
                   protected_paths: Sequence[str] = DEFAULT_PROTECTED_PATHS) -> dict:
    """Classify one chunk mechanically.

    `routine` has to be proved on every count - exactly one repository,
    exactly one lane, a small deletion, no protected path and no change to
    authority or schema. Anything unknown, empty or ambiguous is `complex`.

    A card that lands across repositories supplies `declared_scope`, its
    repository-keyed declaration of the paths it may touch. The declaration
    must name exactly the repositories the chunk names, so a routine chunk
    declares its scope in exactly one repository; an unreadable or
    inconsistent declaration is `complex`, never routine.
    """
    reasons: list[str] = []
    paths = _names(touched_paths, "touched_paths", reasons)
    repo_names = _names(repos, "repos", reasons)
    lane_names = _names(lanes, "lanes", reasons)
    count = _count(deleted_lines, "deleted_lines", reasons)
    if not paths:
        reasons.append("touched_paths names no path: an unstated scope is complex")
    if len(repo_names) != 1:
        reasons.append(f"repos names {len(repo_names)} repositories; a routine chunk has exactly one")
    if len(lane_names) != 1:
        reasons.append(f"lanes names {len(lane_names)} lanes; a routine chunk has exactly one")
    if count is not None and count > ROUTINE_DELETION_LIMIT:
        reasons.append(f"deleted_lines {count} exceeds the routine limit of {ROUTINE_DELETION_LIMIT}")
    if changes_authority_or_schema is not False:
        reasons.append("a change to authority or schema is complex")
    for path in paths:
        pattern = matches_protected_path(path, protected_paths)
        if pattern is not None:
            reasons.append(f"protected path {path} matches {pattern}")
    scope = _declared_scope(declared_scope, repo_names, reasons)
    routine = not reasons
    if routine:
        reasons = [f"one repository, one lane, {count} deletions, no protected path, "
                   f"no authority or schema change"]
    return {"class": CHUNK_ROUTINE if routine else CHUNK_COMPLEX,
            "requires_sense_check": not routine,
            "declared_scope": scope,
            "reasons": reasons}


def verify_chunk_admission(chunk_text: str, *, classification, verdict_record=None) -> dict:
    """Whether a chunk may be admitted, from its exact text and its receipt.

    A `complex` chunk needs an `ACCEPT` receipt bound to `chunk_sha256` of
    the same text; a material edit after review therefore invalidates the
    acceptance. A receipt that is supplied must bind this text and read
    ACCEPT whatever the class: a stale or negative receipt is a conflict, not
    a licence to proceed.
    """
    digest = chunk_sha256(chunk_text)
    class_ = classification.get("class") if isinstance(classification, Mapping) else None
    if class_ not in CHUNK_CLASSES:
        return {"admitted": False, "class": None, "chunk_sha256": digest,
                "requires_receipt": True,
                "reasons": ["classification does not name routine or complex"]}
    requires = class_ == CHUNK_COMPLEX or classification.get("requires_sense_check") is not False
    reasons: list[str] = []
    if verdict_record is not None and not isinstance(verdict_record, Mapping):
        reasons.append("verdict_record must be a table naming verdict and chunk_sha256")
    elif verdict_record is None:
        if requires:
            reasons.append("a complex chunk needs an ACCEPT receipt bound to its chunk SHA")
    elif str(verdict_record.get("chunk_sha256") or "") != digest:
        reasons.append("the receipt binds different text: a material edit invalidates acceptance")
    elif str(verdict_record.get("verdict") or "") != _ACCEPT:
        reasons.append(f"the receipt verdict is {verdict_record.get('verdict')!r}, not ACCEPT")
    admitted = not reasons
    if admitted:
        reasons = [f"{class_} chunk admitted against {digest}" if requires
                   else f"{class_} chunk needs no receipt; admission is its classification"]
    return {"admitted": admitted, "class": class_, "chunk_sha256": digest,
            "requires_receipt": requires, "reasons": reasons}


def recheck_pr_diff(changed_paths, *, admitted_class: str, deleted_lines: int = 0,
                    protected_paths: Sequence[str] = DEFAULT_PROTECTED_PATHS) -> dict:
    """Re-evaluate the actual pull-request diff against a chunk's admission.

    A `routine` admission that turns out to touch a protected path or to
    delete more than the routine limit escalates to review before merge. The
    check is repeated here because the diff is known only now.
    """
    reasons: list[str] = []
    if admitted_class not in CHUNK_CLASSES:
        reasons.append(f"admitted_class {admitted_class!r} is neither routine nor complex")
    paths = _names(changed_paths, "changed_paths", reasons)
    count = _count(deleted_lines, "deleted_lines", reasons)
    if not paths:
        reasons.append("changed_paths names no path: a diff that cannot be read is not routine")
    if admitted_class == CHUNK_ROUTINE:
        for path in paths:
            pattern = matches_protected_path(path, protected_paths)
            if pattern is not None:
                reasons.append(f"routine admission touched protected path {path} matching {pattern}")
        if count is not None and count > ROUTINE_DELETION_LIMIT:
            reasons.append(f"routine admission deletes {count} lines, over the limit of "
                           f"{ROUTINE_DELETION_LIMIT}")
    return {"escalated": bool(reasons), "requires_review": bool(reasons), "reasons": reasons}


def recheck_pr_scope(changed_paths, *, declared_scope, admitted_class: str,
                     deleted_lines: int = 0,
                     protected_paths: Sequence[str] = DEFAULT_PROTECTED_PATHS) -> dict:
    """Re-evaluate an actual multi-repository pull-request diff against a card's scope.

    Extends `recheck_pr_diff` to a repository-keyed diff: every changed path is
    proved against its own repository's declaration, so a path outside the
    declaration in any one repository is refused at its line, naming the
    repository, and never passes because another repository declared it.

    A `routine` admission that touched a protected path or deleted past the
    routine limit still escalates, exactly as the single-repository recheck
    does; an unreadable diff or an unknown class escalates too.
    """
    reasons: list[str] = []
    if admitted_class not in CHUNK_CLASSES:
        reasons.append(f"admitted_class {admitted_class!r} is neither routine nor complex")
    proof = prove_scope(declared_scope, changed_paths)
    reasons.extend(proof["reasons"])
    count = _count(deleted_lines, "deleted_lines", reasons)
    if admitted_class == CHUNK_ROUTINE:
        for repo in sorted(proof["changed"]):
            for path in proof["changed"][repo]:
                pattern = matches_protected_path(path, protected_paths)
                if pattern is not None:
                    reasons.append(f"routine admission in {repo} touched protected path "
                                   f"{path} matching {pattern}")
        if count is not None and count > ROUTINE_DELETION_LIMIT:
            reasons.append(f"routine admission deletes {count} lines, over the limit of "
                           f"{ROUTINE_DELETION_LIMIT}")
    return {"escalated": bool(reasons), "requires_review": bool(reasons), "reasons": reasons}


def _declared_scope(declared, repo_names: Sequence[str], reasons: list[str]):
    """Read a repo-qualified declared scope, recording rather than raising."""
    if declared is None:
        return None
    try:
        scope = resolve_scope(declared)
    except ScopeError as error:
        reasons.append(f"declared_scope is unreadable: {error}")
        return None
    if sorted(scope) != sorted(set(repo_names)):
        reasons.append(f"declared_scope names {sorted(scope)}; "
                       f"repos names {sorted(set(repo_names))}")
    return scope


def _names(value, label: str, reasons: list[str]) -> list[str]:
    """Read a list of names, recording rather than raising on bad input."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        reasons.append(f"{label} must be a list of names, not {type(value).__name__}")
        return []
    names = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            reasons.append(f"{label} must not contain blank or non-string entries")
            continue
        names.append(item.strip())
    if len(set(names)) != len(names):
        reasons.append(f"{label} repeats a name")
    return names


def _count(value, label: str, reasons: list[str]) -> int | None:
    """Read a nonnegative whole number, recording rather than raising."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        reasons.append(f"{label} must be a nonnegative whole number, not {value!r}")
        return None
    return value
