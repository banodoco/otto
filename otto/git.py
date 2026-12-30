"""Generic Git record readers.

The one Git ``subprocess`` transport lives in ``core`` (§2 keeps ``engine`` and
``packs`` from importing an ``adapters`` module); this adapter imports it and
builds the record readers beside it on the same result.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from .core.git_result import git_result


def git_output(root: Path, *args: str) -> str:
    """Run Git with check_output-style failure behavior."""
    return subprocess.check_output(["git", *args], cwd=root, text=True)


def git_show(root: Path, revision: str, path: str, *, missing: str = "error") -> str | None:
    """Read a Git blob; `missing='none'` deliberately collapses every failed show."""
    result = git_result(root, "show", f"{revision}:{path}")
    if result.returncode:
        if missing == "none":
            return None
        if missing != "error":
            raise ValueError(f"unknown missing-git-blob policy: {missing}")
        raise ValueError(result.stderr.strip())
    return result.stdout
