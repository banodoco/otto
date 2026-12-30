"""``otto docs`` — print, regenerate or verify the generated grammar tables.

Split out of ``otto.cli`` (P3-2). The handler is a move: the declaration engine,
the one output emitter and the one status home (``otto.exits``) are injected by
the facade, so this module imports nothing from ``otto`` and the strata DAG is
unchanged.

``grammar`` prints the delimited block for the ``otto.toml`` workspace grammar;
``--write`` rewrites it in the contract document and ``--check`` exits ``0`` only
when the committed block is already current, so the generated document is never
hand-edited.
"""
from __future__ import annotations

from typing import Any, Callable


def run(args: Any, *, out: Callable[..., None], err: Callable[[str], None],
        declarations: Any, exits: Any) -> int:
    """Run ``otto docs grammar`` and return its exit status.

    ``exits`` is the one status home (``otto.exits``), injected by the facade so
    the code is named once rather than re-decided here.
    """
    begin = declarations.GRAMMAR_BLOCK_BEGIN
    end_marker = declarations.GRAMMAR_BLOCK_END
    block = declarations.grammar_tables_markdown()
    if not args.check and not args.write:
        out(block, end="")
        return exits.OK
    try:
        text = args.path.read_text(encoding="utf-8")
    except OSError as exc:
        err(f"otto docs grammar: cannot read {args.path}: {exc}")
        return exits.USAGE
    start = text.find(begin)
    end = text.find(end_marker)
    if start == -1 or end == -1 or end < start:
        err(f"otto docs grammar: no grammar block in {args.path}")
        return exits.USAGE
    if args.write:
        updated = (text[:start] + block + "\n"
                   + text[end + len(end_marker):].lstrip("\n"))
        args.path.write_text(updated, encoding="utf-8")
        out(f"otto docs grammar: wrote {args.path}")
        return exits.OK
    if text[start:end + len(end_marker)] + "\n" == block:
        out("otto docs grammar: generated tables are current")
        return exits.OK
    err(f"otto docs grammar: {args.path} is not regenerated; run "
        "'otto docs grammar --write'")
    return exits.FAILURE
