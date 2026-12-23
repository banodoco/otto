"""``otto packs`` — the static pack verbs.

PK-3 lands the first verb, ``otto packs check``: validate one pack's
``pack.toml`` and tree through the pure data layer in
:mod:`otto.pack_manifest`, printing a one-line summary and exiting non-zero on
a refusal. The verbs are deliberately static — selection, vendoring and removal
are later cards — and live here, not in ``otto/cli.py``, so the pack surface
grows without touching the shared CLI.
"""
from __future__ import annotations

from pathlib import Path
import json
import sys

from .pack_manifest import PackRefused, load_pack, pack_digest

__all__ = ["add_arguments", "run"]


def add_arguments(parser) -> None:
    """Register the ``packs`` verbs on the shared top-level parser."""
    commands = parser.add_subparsers(dest="packs_command", required=True)
    check = commands.add_parser(
        "check", help="validate one pack's pack.toml and tree",
        description="Load and validate a pack's pack.toml and prove its tree "
                    "holds no symlink or escaping path.")
    check.add_argument(
        "path", nargs="?", default=".",
        help="pack directory or pack.toml, relative to the workspace root "
             "(default: the workspace root itself)")
    check.add_argument("--json", action="store_true",
                       help="emit the validated manifest as JSON")


def run(root: Path, args) -> int:
    """Dispatch a ``packs`` verb; return the process exit status."""
    if args.packs_command == "check":
        return _check(root, args)
    raise ValueError(f"unknown packs command: {args.packs_command}")


def _check(root: Path, args) -> int:
    path = Path(args.path)
    if not path.is_absolute():
        path = Path(root) / path
    try:
        manifest = load_pack(path)
        digest = pack_digest(manifest.root)
    except PackRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({
            "id": manifest.id,
            "version": manifest.version,
            "name": manifest.name,
            "applies_to": list(manifest.applies_to),
            "requires": {
                "capabilities": list(manifest.requires_capabilities),
                "packs": list(manifest.requires_packs),
                "rules": list(manifest.requires_rules),
            },
            "bindings": [binding.id for binding in manifest.bindings],
            "digest": digest,
        }, indent=2))
    else:
        print(f"{manifest.id} v{manifest.version}: ok ({digest[:12]})")
    return 0
