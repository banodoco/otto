"""P4-6b: the leaf's strict host-local authority config (``controller.toml``).

Machine bindings and host-local authority are **not** committed. They live in a
single operator-owned file — by default ``~/.config/otto/controller.toml`` — that
the leaf refuses to read unless it is a regular file at mode ``0600``. The load
is strict on purpose:

* an **unknown key** is fatal, so a typo is seen rather than silently ignored;
* a config that **git tracks** is refused outright, because an authority binding
  in version control is the credential-shaped mistake this file exists to avoid.

Every value is a path or an identity — never a credential. Shadow mode needs no
authority at all, so an absent file is an empty config, not an error.
"""

from __future__ import annotations

import os
import stat
import subprocess
import tomllib
from pathlib import Path
from typing import Any

from .cas import ControllerRefused

__all__ = ["CONFIG_ENV", "MODE", "KNOWN_KEYS", "default_config_path",
           "load_controller_config"]

#: The environment variable that overrides the config path, mirroring the
#: ``--config`` argument the entry point exposes.
CONFIG_ENV = "OTTO_CONTROLLER_CONFIG"

#: The one mode the leaf will read a host-local authority config at.
MODE = 0o600

#: The only top-level keys a ``controller.toml`` may carry. Everything the leaf
#: binds is a path or an identity; a key outside this set is a typo the operator
#: must see.
KNOWN_KEYS = frozenset({"holder", "workspace", "fence_repo", "schedules", "ledger"})


def default_config_path() -> Path:
    """``$XDG_CONFIG_HOME/otto/controller.toml`` (``~/.config`` when unset)."""
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "otto" / "controller.toml"


def _git_tracking_status(path: Path) -> bool | None:
    """Whether ``git`` tracks ``path``: ``True``, ``False``, or ``None`` (unknown).

    ``None`` is the one answer the caller may not read as "untracked": git is
    missing or unusable, or ``ls-files`` failed for a reason other than "no
    match". A file outside every work tree is genuinely untracked (``False``),
    so a host-local ``controller.toml`` under ``~/.config`` still loads; but an
    indeterminate answer must refuse rather than let a tracked authority binding
    through — the two are otherwise indistinguishable.
    """
    def run(*git_args: str) -> subprocess.CompletedProcess[str] | None:
        try:
            return subprocess.run(
                ["git", "-C", str(path.parent), *git_args],
                capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL)
        except OSError:
            return None

    inside = run("rev-parse", "--is-inside-work-tree")
    if inside is None:
        return None
    if inside.returncode != 0:
        # Not in a work tree: no repository can track this file.
        return False
    listed = run("ls-files", "--error-unmatch", "--", path.name)
    if listed is None:
        return None
    if listed.returncode == 0:
        return True
    if listed.returncode == 1:
        return False
    # Any other code (a corrupt or unreadable repository, a usage error) leaves
    # the answer unknown rather than proving the file is untracked.
    return None


def load_controller_config(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Read the host-local authority config, strictly.

    ``path`` defaults to ``$OTTO_CONTROLLER_CONFIG`` and then
    :func:`default_config_path`. A **missing** file is an empty config (shadow
    mode needs no authority); a file that **exists** must be a regular file at
    mode ``0600``, must not be tracked by git, and may carry only
    :data:`KNOWN_KEYS` — otherwise :class:`ControllerRefused` is raised.
    """
    resolved = (Path(path) if path is not None
                else Path(os.environ.get(CONFIG_ENV) or default_config_path()))
    if not resolved.exists():
        return {}
    if not resolved.is_file():
        raise ControllerRefused(f"controller config is not a regular file: {resolved}")
    # Follow an alias to the file that actually carries the authority values: a
    # symlink or relative alias must not mask a tracked real file behind an
    # untracked directory.
    real = resolved.resolve()
    mode = stat.S_IMODE(real.stat().st_mode)
    if mode != MODE:
        raise ControllerRefused(
            f"controller config must be mode 0600, not {mode:04o}: {resolved}")
    tracking = _git_tracking_status(real)
    if tracking is None:
        raise ControllerRefused(
            "cannot establish whether the controller config is tracked by git; "
            f"refusing host-local authority from an indeterminate file: {real}")
    if tracking:
        raise ControllerRefused(
            f"controller config is tracked by git; authority keys never live in git: {real}")
    try:
        data = tomllib.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ControllerRefused(f"cannot read controller config {resolved}: {exc}") from exc
    unknown = sorted(set(data) - KNOWN_KEYS)
    if unknown:
        raise ControllerRefused(
            f"unknown controller config keys in {resolved}: {', '.join(unknown)}")
    return data
