#!/usr/bin/env python3
"""P3-2 — mechanical inventory of the exit-code and output-emitter surfaces.

Records the card's remaining two owner-ordered mechanical steps:

* **one exit helper** (no mixed ``sys.exit`` / ``return 1`` / ``argparse.error``), and
* **one output emitter** for migrated CLI output (no bare ``print()``).

The flag half of the same card is recorded in ``p3-2-flag-map.md`` (slice 1) and
``p3-2-rename-blast-radius.md`` (slice 2); this artefact is the missing third
inventory, written before any code moves so the slice is reviewable in one pass.

Generated mechanically from the source tree at the stated base; regenerate with::

    python3 dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-2-exit-and-emitter-map.py

Do not hand-edit the inventory.
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]

#: The canonical codes the helper will name (POSIX shell convention, matching
#: what the shipped CLI already returns in practice).
CODES = (
    (0, "OK", "the command completed"),
    (1, "FAILURE", "a check, refusal or refusal-with-location failed"),
    (2, "USAGE", "the invocation itself was malformed (argparse's default)"),
)

#: The single exit helper's home (proposal — no code moves until ratified).
HELPER = "otto/exits.py"


def _iter_modules():
    """Every ``otto/**/*.py`` module, in stable order."""
    for path in sorted((REPO / "otto").rglob("*.py")):
        yield path


def _bash(*argv: str) -> str:
    return subprocess.run(argv, cwd=REPO, check=True, capture_output=True, text=True).stdout


def base_sha() -> str:
    return _bash("git", "rev-parse", "HEAD").strip()


def _site(path: Path, node: ast.AST, source: str) -> str:
    line = node.lineno
    text = source.splitlines()[line - 1].strip()
    return f"{path.relative_to(REPO)}:{line} — `{text}`"


def scan(path: Path) -> dict:
    """Exit and print sites in one module, by AST (strings/comments never count)."""
    source = path.read_text()
    tree = ast.parse(source, filename=str(path))
    exits: list[str] = []
    system_exits: list[str] = []
    prints: list[str] = []
    parser_errors: list[str] = []
    mains: list[int] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "exit" \
                    and isinstance(func.value, ast.Name) and func.value.id == "sys":
                exits.append(_site(path, node, source))
            if isinstance(func, ast.Name) and func.id == "print":
                prints.append(_site(path, node, source))
            if isinstance(func, ast.Attribute) and func.attr == "error" \
                    and isinstance(func.value, ast.Name) and func.value.id == "parser":
                parser_errors.append(_site(path, node, source))
        if isinstance(node, ast.Raise) and node.exc is not None:
            exc = node.exc
            if isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name) \
                    and exc.func.id == "SystemExit":
                system_exits.append(_site(path, node, source))
            elif isinstance(exc, ast.Name) and exc.id == "SystemExit":
                system_exits.append(_site(path, node, source))
        if isinstance(node, ast.FunctionDef) and node.name == "main":
            mains.append(node.lineno)

    #: integer-literal returns, bools excluded (``bool`` subclasses ``int``)
    returns: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Constant):
            value = node.value.value
            if isinstance(value, int) and not isinstance(value, bool):
                returns.append((value, node.lineno))

    return {
        "path": path.relative_to(REPO),
        "exits": exits,
        "system_exits": system_exits,
        "prints": prints,
        "parser_errors": parser_errors,
        "mains": mains,
        "returns": returns,
    }


def main() -> int:
    modules = [scan(p) for p in _iter_modules()]
    exit_rows = [m for m in modules if m["exits"] or m["system_exits"]]
    print_rows = [m for m in modules if m["prints"]]
    parser_rows = [m for m in modules if m["parser_errors"]]
    entry_rows = [m for m in modules if m["mains"]]

    total_exits = sum(len(m["exits"]) for m in modules)
    total_system = sum(len(m["system_exits"]) for m in modules)
    total_prints = sum(len(m["prints"]) for m in modules)
    total_parser = sum(len(m["parser_errors"]) for m in modules)
    cli = next(m for m in modules if str(m["path"]) == "otto/cli.py")
    codes = sorted({v for v, _ in cli["returns"]})
    str_exits = sum(1 for m in exit_rows for s in m["system_exits"]
                    if "SystemExit(" in s and '"' in s)

    out = sys.stdout
    print("<!-- Generated mechanically from the source tree at the stated base;", file=out)
    print("     regenerate with dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-2-exit-and-emitter-map.py.", file=out)
    print("     Do not hand-edit. -->", file=out)
    print(file=out)
    print("# P3-2 — exit-code and output-emitter map (CLI standardization, slice 3)", file=out)
    print(file=out)
    print("**Card:** P3-2 (CLI standardization & flag allowlist). This is the card's **third**", file=out)
    print("recorded artefact. Slice 1 (`p3-2-flag-map.md`) records the per-verb flag table;", file=out)
    print("slice 2 (`p3-2-rename-blast-radius.md`) records the synonym collapse. This slice", file=out)
    print("records the remaining two owner-ordered mechanical steps — **one exit helper**", file=out)
    print("(no mixed `sys.exit` / `return 1` / `argparse.error`) and **one output emitter**", file=out)
    print("(no bare `print()`) — before any code moves.", file=out)
    print(file=out)
    print(f"**Base:** `{base_sha()}`. **Modules scanned:** {len(modules)}.", file=out)
    print(file=out)
    print("## 1. Exit-path inventory", file=out)
    print(file=out)
    print(f"`sys.exit(...)` call sites: **{total_exits}**. `raise SystemExit(...)` sites: **{total_system}**.", file=out)
    print(f"The {total_exits + total_system - str_exits} epilogue sites already share the `... (main())`", file=out)
    print("shape but are **mixed** between `sys.exit(main())` and `raise SystemExit(main())`;", file=out)
    print(f"the remaining {str_exits} are inline usage refusals in `otto/calibration/_ns_proxy_bridge.py`.", file=out)
    print("No single helper owns the process status today.", file=out)
    print(file=out)
    print("| Module | `sys.exit` sites | `raise SystemExit` sites |", file=out)
    print("| --- | --- | --- |", file=out)
    for m in exit_rows:
        print(f"| `{m['path']}` | {len(m['exits'])} | {len(m['system_exits'])} |", file=out)
    print(file=out)
    print("### Sites", file=out)
    print(file=out)
    for m in exit_rows:
        print(f"**`{m['path']}`**", file=out)
        for site in m["exits"] + m["system_exits"]:
            print(f"- {site}", file=out)
        print(file=out)
    print("## 2. Handler return codes (`otto/cli.py`)", file=out)
    print(file=out)
    print(f"`otto/cli.py` returns an integer literal from **{len(cli['returns'])}** sites, spread", file=out)
    print(f"across its command handlers. The literals in use are **{', '.join(str(c) for c in codes)}**", file=out)
    print(f"— note `2`/`3`, not only `0`/`1` — so the values are unnamed and have no single", file=out)
    print("chokepoint, which is the state the card's “no mixed `sys.exit`/`return 1`/", file=out)
    print("`argparse.error`” clause names. (Bools are excluded: `bool` subclasses `int`.)", file=out)
    print(file=out)
    print("## 3. Argparse refusal sites", file=out)
    print(file=out)
    print(f"`parser.error(...)` calls: **{total_parser}**, in **{len(parser_rows)}** modules — not", file=out)
    print("only `otto/cli.py`. Argparse prints usage to stderr and exits **2** on its own,", file=out)
    print("bypassing both `main()`'s return and the helper.", file=out)
    print(file=out)
    for m in parser_rows:
        for site in m["parser_errors"]:
            print(f"- {site}", file=out)
    print(file=out)
    print("## 4. Output surface (bare `print()`)", file=out)
    print(file=out)
    print(f"`print(...)` call sites under `otto/`: **{total_prints}**, in **{len(print_rows)}** modules.", file=out)
    print("The migrated verbs must route through one emitter; the largest surfaces are the", file=out)
    print("CLI modules the per-noun split will move.", file=out)
    print(file=out)
    print("| Module | `print()` sites |", file=out)
    print("| --- | --- |", file=out)
    for m in sorted(print_rows, key=lambda m: -len(m["prints"])):
        print(f"| `{m['path']}` | {len(m['prints'])} |", file=out)
    print(file=out)
    print("## 5. Proposed single helper (for ratification — no code moves until then)", file=out)
    print(file=out)
    print(f"A new `{HELPER}` owns every process exit:", file=out)
    print(file=out)
    print("```python", file=out)
    print('"""The single process-exit helper (P3-2)."""', file=out)
    print("from __future__ import annotations", file=out)
    print(file=out)
    print("import sys", file=out)
    print("from typing import NoReturn", file=out)
    print(file=out)
    for value, name, note in CODES:
        print(f"{name} = {value}  # {note}", file=out)
    print(file=out)
    print("def run(main) -> NoReturn:", file=out)
    print('    """Run a command `main()` callable and exit with its status."""', file=out)
    print("    raise SystemExit(main())", file=out)
    print(file=out)
    print("def refuse(message: str, *, code: int = USAGE) -> NoReturn:", file=out)
    print('    """Print one actionable refusal to stderr and exit through the helper."""', file=out)
    print('    print(f"otto: {message}", file=sys.stderr)', file=out)
    print("    raise SystemExit(code)", file=out)
    print("```", file=out)
    print(file=out)
    print("Then each module epilogue becomes `exits.run(main)`, `otto/cli.py`'s two", file=out)
    print("`parser.error(...)` calls become `exits.refuse(...)`, and the `return 0`/`return 1`", file=out)
    print("sites name `exits.OK`/`exits.FAILURE` so the codes have one home.", file=out)
    print(file=out)
    print("## 6. Mechanical proof (test design)", file=out)
    print(file=out)
    print("One new test module asserts the surface rather than the behaviour:", file=out)
    print(file=out)
    print(f"1. no module under `otto/` except `{HELPER}` refers to `sys.exit` or `SystemExit`", file=out)
    print("   (AST walk, so strings and comments never count);", file=out)
    print("2. `otto/cli.py` reaches no `parser.error(...)`;", file=out)
    print("3. every integer-literal `return` in `otto/cli.py` is one of the canonical codes.", file=out)
    print(file=out)
    print("| Module (entry points) | `def main` at |", file=out)
    print("| --- | --- |", file=out)
    for m in entry_rows:
        print(f"| `{m['path']}` | {', '.join(str(l) for l in m['mains'])} |", file=out)
    print(file=out)
    print("## 7. Reproduction", file=out)
    print(file=out)
    print("```sh", file=out)
    print("python3 dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-2-exit-and-emitter-map.py", file=out)
    print("```", file=out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
