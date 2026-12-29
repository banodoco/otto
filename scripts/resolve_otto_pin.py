"""Resolve the immutability-checked Otto pin for the ``check (pinned)`` CI job.

Two pin forms are accepted, and each names an immutable reference:

* ``tag`` present -- the tag must point exactly at ``commit``, and the tag is
  the install ref. This is the released form and its verification is unchanged.
* ``tag`` absent -- ``commit`` must be a 40-character commit SHA that is
  reachable from the canonical ``banodoco/otto`` ``main`` or a release tag.
  A branch name, ``HEAD``, a short SHA, or a commit that exists only in a fork
  is refused, so the pin stays immutable and trusted.

Reachability is decided against ``https://github.com/banodoco/otto`` with
``git ls-remote`` (to enumerate the trusted refs) and a fetch into a scratch
repository (to prove ancestry). No other repository is consulted.

Usage: ``python scripts/resolve_otto_pin.py [PATH]`` prints the ref to install
-- a tag name or a full commit SHA -- on stdout, and fails loudly otherwise.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass

CANONICAL_REMOTE = "https://github.com/banodoco/otto"
TRUSTED_MAIN = "refs/heads/main"
RELEASE_TAGS = "refs/tags/v*"

_SHA = re.compile(r"[0-9a-f]{40}\Z")


class PinError(Exception):
    """The declared ``[otto]`` pin is not an immutable, trusted reference."""


@dataclass(frozen=True)
class Pin:
    """A resolved pin; ``ref`` is what ``pip install`` is given."""

    ref: str
    commit: str
    form: str  # "tag" or "commit"


def _git(args: list[str], cwd: str | None = None) -> subprocess.CompletedProcess:
    """Run git without raising: a non-zero exit is meaningful here."""
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)


def _detail(result: subprocess.CompletedProcess) -> str:
    return (result.stderr or result.stdout or "no output").strip().splitlines()[-1] if (
        result.stderr or result.stdout
    ) else "no output"


def _remote_refs(git, patterns: list[str]) -> dict[str, str]:
    """Map ref name to commit SHA for the requested refs of the canonical remote."""
    result = git(["git", "ls-remote", CANONICAL_REMOTE, *patterns], None)
    if result.returncode != 0:
        raise PinError(f"could not read refs from {CANONICAL_REMOTE}: {_detail(result)}")
    refs: dict[str, str] = {}
    for line in result.stdout.splitlines():
        sha, tab, ref = line.partition("\t")
        if not tab or not _SHA.match(sha):
            continue
        if ref.endswith("^{}"):
            refs[ref[:-3]] = sha  # peeled tag object: the commit it points to
        else:
            refs.setdefault(ref, sha)
    return refs


def _trusted_tips(git) -> tuple[str, dict[str, str]]:
    """The canonical main tip and the release-tag commits accepted as ancestry roots."""
    refs = _remote_refs(git, [TRUSTED_MAIN, RELEASE_TAGS])
    main = refs.get(TRUSTED_MAIN)
    if main is None:
        raise PinError(f"{CANONICAL_REMOTE} has no {TRUSTED_MAIN}: cannot prove trust")
    tags = {ref: sha for ref, sha in refs.items() if ref.startswith(RELEASE_TAGS[:-1])}
    return main, tags


def _prove_reachable(git, commit: str, main: str, tags: dict[str, str]) -> None:
    """Raise unless ``commit`` is an ancestor of canonical main or a release tag."""
    # A background commit-graph writer can outlive the fetch and race the scratch
    # cleanup (``OSError: Directory not empty``), so it is disabled and cleanup is
    # allowed to tolerate anything still touching the tree.
    with tempfile.TemporaryDirectory(
        prefix="otto-pin-", ignore_cleanup_errors=True
    ) as scratch:
        git(["git", "init", "--quiet"], scratch)
        refspecs = [f"+{TRUSTED_MAIN}:refs/remotes/canonical/main"]
        refspecs += [f"+{ref}:refs/remotes/canonical/{ref}" for ref in sorted(tags)]
        fetch = ["git", "-c", "fetch.writeCommitGraph=false",
                 "fetch", "--quiet", "--no-tags"]
        for extra in (["--filter=blob:none"], []):
            result = git([*fetch, *extra, CANONICAL_REMOTE, *refspecs], scratch)
            if result.returncode == 0:
                break
        else:
            raise PinError(f"could not fetch {CANONICAL_REMOTE}: {_detail(result)}")
        for tip in sorted({main, *tags.values()}):
            probe = git(["git", "merge-base", "--is-ancestor", commit, tip], scratch)
            if probe.returncode == 0:
                return
    raise PinError(
        f"commit {commit} is not reachable from {CANONICAL_REMOTE} {TRUSTED_MAIN} "
        "or a release tag; an arbitrary fork commit is not a trusted pin"
    )


def resolve_pin(pin: dict, *, git=_git) -> Pin:
    """Resolve one ``[otto]`` declaration or raise :class:`PinError`."""
    commit = pin.get("commit")
    if not isinstance(commit, str) or not commit.strip():
        raise PinError("[otto] declares no commit")
    commit = commit.strip()
    tag = pin.get("tag")

    if isinstance(tag, str) and tag.strip():
        tag = tag.strip()
        ref = f"refs/tags/{tag}"
        # The literal peeled ref must be asked for: an exact pattern never matches `^{}`.
        actual = _remote_refs(git, [ref, f"{ref}^{{}}"]).get(ref)
        if actual is None:
            raise PinError(f"{CANONICAL_REMOTE} has no tag {tag}")
        if actual != commit:
            raise PinError(f"[otto] pins {tag} at {commit}, but the tag points at {actual}")
        return Pin(ref=tag, commit=commit, form="tag")

    sha = commit.lower()
    if not _SHA.match(sha):
        raise PinError(
            f"[otto] commit {commit!r} is not a 40-character commit SHA; "
            "a branch name, HEAD or a short SHA is a mutable pin"
        )
    main, tags = _trusted_tips(git)
    _prove_reachable(git, sha, main, tags)
    return Pin(ref=sha, commit=sha, form="commit")


def resolve_pin_file(path: str, *, git=_git) -> Pin:
    """Resolve the pin declared by the ``[otto]`` table in ``path``."""
    with open(path, "rb") as handle:
        data = tomllib.load(handle)
    section = data.get("otto")
    if not isinstance(section, dict):
        raise PinError(f"{path} declares no [otto] table")
    return resolve_pin(section, git=git)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        pin = resolve_pin_file(args[0] if args else "otto.toml")
    except PinError as error:
        print(f"resolve_otto_pin: {error}", file=sys.stderr)
        return 1
    print(pin.ref)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
