#!/usr/bin/env python3
"""Portable configuration shared by the deterministic inventory pipeline scripts.

Every phase-0/1/3 script accepts the same five options::

    --config  <inventory.toml>   machine/run configuration (see ../schemas/inventory.example.toml)
    --src-dir <dir>              read-only source snapshots
    --work-dir <dir>             intermediate artifacts
    --out-dir <dir>              emitted dataset and exports
    --as-of   <YYYY-MM-DD>       UTC reference date (default: today, UTC)

Resolution order for every value is ``--flag`` > the config file > a neutral
default relative to the current working directory, so no machine-specific path
is ever compiled into a script. ``--as-of`` pins the reference clock so a run is
reproducible; the repository and consumer identities come from ``[target]`` and
``[[consumers]]`` in the config file.
"""

from __future__ import annotations

import argparse
import tomllib
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_SRC_DIRNAME = "otto-inventory-src"
DEFAULT_WORK_DIRNAME = "otto-inventory-work"

#: snapshot subdirectory, relative to ``--src-dir``, for each read-only source
SNAPSHOT_DIRS: dict[str, str] = {
    "otto": "otto",
    "astrid_dev": "astrid-dev",
    "mkt_main": "astrid-marketing-main",
    "mkt_adopt": "astrid-marketing-v05",
}

CONSUMER_ORDER: list[str] = [
    "astrid_dev",
    "mkt_main",
    "mkt_adopt",
    "otto_dev",
    "personal_relay",
    "second_rm",
]


class ConfigError(SystemExit):
    """Raised (as ``SystemExit(2)``) for a missing or malformed configuration."""


class Settings:
    """Resolved, machine-independent run configuration."""

    def __init__(
        self,
        *,
        src_dir: Path,
        work_dir: Path,
        out_dir: Path,
        as_of: datetime,
        target: dict[str, Any],
        consumers: list[dict[str, Any]],
    ) -> None:
        self.src_dir = src_dir
        self.work_dir = work_dir
        self.out_dir = out_dir
        self.as_of = as_of
        self.target = target
        self.consumers = consumers
        self._by_name = {c["name"]: c for c in consumers}

    @property
    def as_of_date(self) -> date:
        return self.as_of.date()

    def consumer(self, name: str) -> dict[str, Any] | None:
        return self._by_name.get(name)

    def snapshot(self, *parts: str) -> Path:
        return self.src_dir.joinpath(*parts)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the five shared options to ``parser``."""
    parser.add_argument(
        "--config",
        default=None,
        help="path to an inventory.toml run configuration (see schemas/inventory.example.toml)",
    )
    parser.add_argument("--src-dir", default=None, help="read-only source snapshot directory")
    parser.add_argument("--work-dir", default=None, help="intermediate artifact directory")
    parser.add_argument("--out-dir", default=None, help="emitted dataset / export directory")
    parser.add_argument(
        "--as-of",
        default=None,
        help="UTC reference date as YYYY-MM-DD (default: today, UTC)",
    )


def _as_path(value: Any) -> Path | None:
    if value is None or value == "":
        return None
    return Path(str(value)).expanduser()


def _parse_as_of(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    text = str(value).strip()
    try:
        if len(text) == 10:
            d = date.fromisoformat(text)
            return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ConfigError(f"--as-of is not an ISO date: {value!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def load(args: argparse.Namespace) -> Settings:
    """Resolve a :class:`Settings` from parsed ``args`` and an optional TOML file."""
    config: dict[str, Any] = {}
    config_path = _as_path(getattr(args, "config", None))
    if config_path is not None:
        if not config_path.is_file():
            raise ConfigError(f"config not found: {config_path}")
        with config_path.open("rb") as handle:
            config = tomllib.load(handle)

    paths = config.get("paths", {}) or {}
    run = config.get("run", {}) or {}
    target = dict(config.get("target", {}) or {})

    cwd = Path.cwd()
    src_dir = (
        _as_path(getattr(args, "src_dir", None))
        or _as_path(paths.get("src_dir"))
        or cwd / DEFAULT_SRC_DIRNAME
    )
    work_dir = (
        _as_path(getattr(args, "work_dir", None))
        or _as_path(paths.get("work_dir"))
        or cwd / DEFAULT_WORK_DIRNAME
    )
    out_dir = _as_path(getattr(args, "out_dir", None)) or _as_path(paths.get("out_dir")) or cwd

    as_of = _parse_as_of(getattr(args, "as_of", None) or run.get("as_of"))

    consumers: list[dict[str, Any]] = []
    for entry in config.get("consumers", []) or []:
        name = entry.get("name")
        if not name:
            raise ConfigError("each [[consumers]] entry needs a name")
        consumers.append(
            {
                "name": name,
                "repo": _as_path(entry.get("repo")),
                "ref": entry.get("ref"),
                "pin": entry.get("pin"),
                "role": entry.get("role"),
                "subdir": entry.get("subdir") or "",
            }
        )

    return Settings(
        src_dir=src_dir,
        work_dir=work_dir,
        out_dir=out_dir,
        as_of=as_of,
        target=target,
        consumers=consumers,
    )
