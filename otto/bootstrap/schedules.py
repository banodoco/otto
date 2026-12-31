"""``otto schedules``: the declared briefs projected into HB-3's slot table.

P3-R1.2b moved this command out of ``otto.cli``.  Core names no path: the caller
names the lane briefs and the verb projects their declared otto-schedule blocks
into HB-3's slot-table shape.  A lane is scheduled iff its brief reads a
canonical ``State: running``; an unreadable or ambiguous brief yields an empty
table rather than a guessed cadence, and an invalid declaration is a refusal.
The CLI parses argv, calls :func:`run_table` and renders nothing of its own.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import exits
from . import schedules_export


def _declared_check_in(root: Path) -> str | None:
    """The workspace's declared ``[orchestration] check_in``, or ``None`` when absent.

    Read without discovery or adapter execution, exactly as ``otto settings`` does,
    and probed with ``lstat()`` so only a genuinely missing ``otto.toml`` returns
    ``None``. A broken or circular symlink, a directory, or any other unreadable
    declaration is raised for the caller to refuse rather than silently default.
    """
    try:
        (root / "otto.toml").lstat()
    except FileNotFoundError:
        return None
    from ..config import _read_validator

    return _read_validator(root).declaration()[0].orchestration.check_in


def run_table(args) -> int:
    """`otto schedules`: print the brief-derived wake slot table, read-only (C9-2).

    Core names no path: the caller names the lane briefs and this verb projects
    their declared otto-schedule blocks into HB-3's slot-table shape. A lane is
    scheduled iff its brief reads a canonical ``State: running``; any unreadable
    or ambiguous brief yields an empty table rather than a guessed cadence. It
    installs nothing, wakes nothing, calls no model and executes no workspace
    adapter code: the declaration is resolved without discovery.
    """
    if args.briefs[:1] == ["export"]:
        return schedules_export.run(args, out=emitter.out, err=emitter.err)
    if args.format is not None or args.out is not None:
        emitter.err("otto schedules: --format/--out are only valid with 'otto schedules "
              "export'")
        return exits.USAGE
    import glob

    from ..config import DEFAULT_CHECK_IN, _DURATION
    from ..runtime.schedules import derive_from_paths, empty_table

    if args.default_check_in is not None and not _DURATION.fullmatch(args.default_check_in):
        emitter.err("otto schedules: --default-check-in must be a duration such as '3h' or "
              f"'30m': {args.default_check_in!r}")
        return exits.USAGE

    candidates: list[Path] = []
    for pattern in args.briefs:
        matches = sorted(glob.glob(str(pattern), recursive=True))
        # A directory names no brief. A symlink is kept whether or not it resolves:
        # an unreadable brief must reach the derivation and fail closed, never be
        # silently dropped from the table (C9 invariant (a)).
        files = [Path(match) for match in matches if not Path(match).is_dir()]
        if files:
            candidates.extend(files)
        elif not matches:
            # A pattern that matches nothing is an unreadable brief, never "none".
            candidates.append(Path(pattern))
        # A pattern that matched only directories names no brief: contribute nothing.

    paths: list[Path] = []
    seen: set[Path] = set()
    for path in candidates:
        try:
            key = path.resolve()
        except (OSError, RuntimeError):
            # A path that cannot be resolved (a symlink loop, an unreadable parent)
            # is an unreadable brief: keep it so the projection fails closed.
            paths.append(path)
            continue
        if key not in seen:  # one brief named by two patterns is still one brief
            seen.add(key)
            paths.append(path)

    default_check_in = args.default_check_in
    if default_check_in is None:
        try:
            declared = _declared_check_in(args.root)
        except (OSError, ValueError) as exc:
            # A declaration that exists but cannot be read or is invalid is a
            # refusal, never a silently invented cadence (C9 invariant (c)).
            emitter.err(f"otto schedules: the workspace declaration is invalid: {exc}")
            return exits.PENDING
        # No workspace declaration to read: the config default stands.
        default_check_in = DEFAULT_CHECK_IN if declared is None else declared

    table = (derive_from_paths(paths, default_check_in=default_check_in)
             if paths else empty_table())
    if args.json:
        emitter.out(json.dumps(table, indent=2, sort_keys=True))
    else:
        _render_derived_schedules(table, default_check_in)
    return exits.OK


def _render_derived_schedules(table: dict, default_check_in: str) -> None:
    """One line per derived slot; the ``--json`` payload stays HB-3's contract."""
    slots = table["slots"]
    emitter.out(f"otto schedules: {len(slots)} slot(s) (default check-in {default_check_in})")
    if not slots:
        emitter.out("  no lane scheduled: no running otto-schedule brief, or an unreadable one")
        return
    for row in slots:
        minutes = ", ".join(f":{n:02d}" for n in row["due_minutes"])
        emitter.out(f"  {row['binding_id']} gen {row['generation']} "
              f"[{row['run']} / {row['role']} / session {row['session']}] "
              f"hourly at {minutes} {row['timezone']} — {row['source']}")


# --------------------------------------------------------------------------- #
# the cli stratum's one output surface (injected; this module never imports it)
# --------------------------------------------------------------------------- #
#: ``otto.cli.emitter`` — the one home for the CLI's stdout/stderr writes (P3-2).
#: §2 lets ``bootstrap`` import ``core``/``workspace``/``engine``/``adapters`` and
#: the packs, but nothing may import ``cli/``, so the port arrives by
#: registration: ``otto.cli`` calls :func:`wire` as it imports this module.
emitter = None


def wire(output) -> None:
    """Declare the ``cli`` stratum's one output surface for these use cases."""
    global emitter
    emitter = output
