"""The one Git ``subprocess`` transport (P3-R1.2).

Every Otto reader that shells out to Git reads its status, stdout and stderr
through this one helper.  It is a pure transport primitive -- the standard
library and nothing else -- so it lives in ``core``: the ``engine``'s template
reader (:mod:`otto.templates`) and the ``packs:runtime`` lead digest
(:mod:`otto.runtime.lead_digest`) reach it without a stratum edge, and the
``adapters``' Git reader (:mod:`otto.git`) imports it the same way.
"""
from __future__ import annotations

import subprocess
from pathlib import Path


def git_result(root: Path, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run Git in a repository and retain its status, stdout and stderr."""
    return subprocess.run(["git", *args], cwd=root, text=True, input=stdin,
                          capture_output=True, check=False)
