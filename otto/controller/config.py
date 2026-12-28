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


def _git_tracked(path: Path) -> bool:
    """True when ``git`` reports ``path`` as tracked in its own directory."""
    try:
        result = subprocess.run(
            ["git", "-C", str(path.parent), "ls-files", "--error-unmatch", "--", path.name],
            capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL)
    except OSError:
        return False
    return result.returncode == 0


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
    mode = stat.S_IMODE(resolved.stat().st_mode)
    if mode != MODE:
        raise ControllerRefused(
            f"controller config must be mode 0600, not {mode:04o}: {resolved}")
    if _git_tracked(resolved):
        raise ControllerRefused(
            f"controller config is tracked by git; authority keys never live in git: {resolved}")
    try:
        data = tomllib.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ControllerRefused(f"cannot read controller config {resolved}: {exc}") from exc
    unknown = sorted(set(data) - KNOWN_KEYS)
    if unknown:
        raise ControllerRefused(
            f"unknown controller config keys in {resolved}: {', '.join(unknown)}")
    return data
