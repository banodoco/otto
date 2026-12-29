"""Compare delivered files with a card's planning hints, per repository.

File differences are evidence for the existing reviewer. Repository authority
and the integrity of the supplied diff remain independent requirements.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import PurePosixPath

from ...core.documents import matches as _matches

__all__ = [
    "ScopeError",
    "matches_scope",
    "prove_scope",
    "resolve_changes",
    "resolve_scope",
]


class ScopeError(ValueError):
    """A scope or a diff that cannot be read as a repository-keyed mapping."""


def matches_scope(path: str, patterns: Sequence[str]) -> str | None:
    """The first declared pattern ``path`` matches, or None."""
    if not isinstance(path, str) or not path.strip():
        return None
    candidate = PurePosixPath(path.strip())
    for pattern in patterns or ():
        if isinstance(pattern, str) and pattern and _matches(candidate, pattern):
            return pattern
    return None


def _normalise(mapping, label: str) -> dict[str, tuple[str, ...]]:
    """Read a repository-keyed mapping of paths, refusing anything unreadable."""
    if not isinstance(mapping, Mapping):
        raise ScopeError(f"{label} must be a mapping of repository to paths, "
                         f"not {type(mapping).__name__}")
    normalised: dict[str, tuple[str, ...]] = {}
    for repo, values in mapping.items():
        if not isinstance(repo, str) or not repo.strip():
            raise ScopeError(f"{label} must key every entry on a nonempty repository "
                             f"name, not {repo!r}")
        name = repo.strip()
        if name in normalised:
            raise ScopeError(f"{label} names the repository {name} more than once")
        if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
            raise ScopeError(f"{label}[{name}] must be a list of paths, "
                             f"not {type(values).__name__}")
        paths: list[str] = []
        for value in values:
            if not isinstance(value, str) or not value.strip():
                raise ScopeError(f"{label}[{name}] must not contain blank or non-string paths")
            paths.append(value.strip())
        if len(set(paths)) != len(paths):
            raise ScopeError(f"{label}[{name}] repeats a path")
        normalised[name] = tuple(paths)
    return normalised


def resolve_scope(declared) -> dict[str, tuple[str, ...]]:
    """Normalise a card's declared scope: repository -> anticipated path patterns.

    Raises :class:`ScopeError` for anything that is not a repository-keyed
    mapping of nonempty path patterns.
    """
    return _normalise(declared, "declared scope")


def resolve_changes(changed) -> dict[str, tuple[str, ...]]:
    """Normalise a pull request's actual changed paths: repository -> changed paths.

    Raises :class:`ScopeError` for anything that is not a repository-keyed
    mapping of nonempty paths.
    """
    return _normalise(changed, "changed paths")


def prove_scope(declared, changed) -> dict:
    """Report exact coverage separately from reasons to refuse delivery.

    `in_scope` describes the match. Consumers use `reasons` for hard failures
    and show `advisories` alongside the diff at review. Never match across repos.
    """
    unproved = {"in_scope": False, "declared_repos": [], "changed_repos": [],
                "refusals": [], "advisories": [], "reasons": [], "declared": {}, "changed": {}}
    try:
        scope = resolve_scope(declared)
    except ScopeError as error:
        return {**unproved, "reasons": [f"the declaration is unreadable: {error}"]}
    try:
        changes = resolve_changes(changed)
    except ScopeError as error:
        return {**unproved, "reasons": [f"the diff is unreadable: {error}"]}
    refusals: list[dict] = []
    advisories: list[dict] = []
    reasons: list[str] = []
    if not any(changes.values()):
        reasons.append("the diff names no path: an empty diff cannot be proved in scope")
    for repo in sorted(changes):
        patterns = scope.get(repo)
        for line, path in enumerate(changes[repo], start=1):
            if patterns is None:
                reason = f"{repo} line {line}: {path} is in a repository the card does not declare"
            elif matches_scope(path, patterns) is None:
                advisories.append({"repo": repo, "path": path, "line": line,
                                   "reason": f"{repo} line {line}: {path} was not anticipated"})
                continue
            else:
                continue
            refusals.append({"repo": repo, "path": path, "line": line, "reason": reason})
            reasons.append(reason)
    return {"in_scope": not reasons and not advisories, "advisories": advisories,
            "declared_repos": sorted(scope),
            "changed_repos": sorted(changes), "refusals": refusals, "reasons": reasons,
            "declared": scope, "changed": changes}
