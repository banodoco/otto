#!/usr/bin/env python3
"""P3-2 — mechanical rename blast radius for the four CLI synonym clusters.

Reads the shipped parser (`otto.cli._parser()`) and the parser's own source, then
reports, for each owner-ordered synonym cluster, exactly which verbs carry each
spelling and where in `otto/cli.py` the spelling is declared. It also scans the
repository for the soon-to-collapse spellings in invocation contexts, so the
collapse's consumer-replay cost is sized before any rename.

Run from the repository root:

    python3 dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-2-rename-blast-radius.py

The inventory is derived, never hand-maintained: a deliberate parser change
moves these numbers in the same change.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

#: The four owner-ordered clusters (P3-2 card text). Each is
#: (cluster name, the canonical spelling *proposed* to survive, the spellings it
#: folds in). The canonical choice is proposed here and ratified by the Lead
#: before any rename lands; this script only measures.
CLUSTERS = (
    ("output", "--json", ("--json", "--format")),
    ("path", "--out", ("--out", "--destination")),
    ("state", "--state-dir", ("--state", "--state-dir")),
    ("recipient", "--to", ("--to", "--to-session")),
)

#: `--actor-session` is deliberately *not* in the recipient cluster: the card
#: keeps it distinct wherever actor != recipient.
KEEP_DISTINCT = ("--actor-session",)

REPO = Path(__file__).resolve().parents[4]
CLI_SOURCE = REPO / "otto" / "cli.py"
SCAN_DIRS = ("tests", "dev", "guidance", "docs")


def flag_inventory(parser: argparse.ArgumentParser, path=()) -> dict[str, frozenset[str]]:
    """verb path -> frozenset of its flags, excluding implicit -h/--help."""
    inventory: dict[str, frozenset[str]] = {}
    flags: set[str] = set()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            continue
        for option in action.option_strings:
            if option not in ("-h", "--help"):
                flags.add(option)
    inventory[" ".join(path) or "(root)"] = frozenset(flags)
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                inventory.update(flag_inventory(sub, path + (name,)))
    return inventory


def cluster_verbs(inventory: dict[str, frozenset[str]], flags) -> dict[str, list[str]]:
    """spelling -> sorted verbs that carry it."""
    return {flag: sorted(v for v, fs in inventory.items() if flag in fs) for flag in flags}


def parser_lines(flag: str) -> list[tuple[int, str]]:
    """Every `otto/cli.py` line that declares `flag` in the source."""
    pattern = re.compile(r'"%s"' % re.escape(flag))
    hits = []
    for n, line in enumerate(CLI_SOURCE.read_text(encoding="utf-8").splitlines(), 1):
        if pattern.search(line):
            hits.append((n, line.strip()))
    return hits


def invocation_hits(flag: str) -> list[tuple[str, int, str]]:
    """Repository argv-list hits of `flag` (a quoted standalone token).

    Only the quoted spelling counts: an argv list writes ``"--format"``, while a
    git passthrough writes ``--format=%B`` and prose writes ``--destination DIR``.
    Matching the quoted token keeps this an *invocation* inventory, not a text
    search, and skips this project's own evidence.
    """
    hits: list[tuple[str, int, str]] = []
    self_dir = "dev/projects/p3-strata-cli-and-pack-composition/evidence/"
    for d in SCAN_DIRS:
        root = REPO / d
        if not root.is_dir():
            continue
        out = subprocess.run(
            ["grep", "-rnF", "--include=*.py", "--include=*.md", "--include=*.toml",
             "--", '"%s"' % flag, d],
            cwd=REPO, capture_output=True, text=True,
        ).stdout
        for line in out.splitlines():
            rel, _, rest = line.partition(":")
            num, _, text = rest.partition(":")
            if rel.startswith(self_dir):
                continue
            hits.append((rel, int(num), text.strip()[:120]))
    return hits


def main() -> int:
    sys.path.insert(0, str(REPO))
    from otto.cli import _parser  # noqa: E402  (path set above)

    inventory = flag_inventory(_parser())
    verbs = len(inventory)

    print("# P3-2 — rename blast radius (four synonym clusters)\n")
    print(f"Verbs walked: **{verbs}** (root included). Parser: `otto/cli.py`.\n")
    print("Generated mechanically by `p3-2-rename-blast-radius.py`; do not hand-edit.\n")

    for name, canonical, flags in CLUSTERS:
        print(f"## {name} cluster → `{canonical}`\n")
        by_flag = cluster_verbs(inventory, flags)
        for flag in flags:
            print(f"### `{flag}` — {len(by_flag[flag])} verb(s)\n")
            if by_flag[flag]:
                print("| Verb |")
                print("| --- |")
                for v in by_flag[flag]:
                    print(f"| `{v}` |")
                print()
            else:
                print("_No verb exposes this spelling._\n")
            decl = parser_lines(flag)
            if decl:
                print("Declared at:\n")
                for n, text in decl:
                    print(f"- `otto/cli.py:{n}` — `{text}`")
                print()
        print()

    print("## Kept distinct\n")
    for flag in KEEP_DISTINCT:
        verbs_with = [v for v, fs in inventory.items() if flag in fs]
        print(f"- `{flag}` — {len(verbs_with)} verb(s): " + ", ".join(f"`{v}`" for v in sorted(verbs_with)))
    print()

    print("## Consumer replay surface (invocation-context hits)\n")
    print("Occurrences of the soon-to-collapse spellings outside the parser, by directory.\n")
    for name, canonical, flags in CLUSTERS:
        for flag in flags:
            if flag == canonical:
                continue
            hits = invocation_hits(flag)
            print(f"### `{flag}` — {len(hits)} invocation-context hit(s)\n")
            if hits:
                print("| File | Line | Text |")
                print("| --- | --- | --- |")
                for rel, num, text in hits[:80]:
                    print(f"| `{rel}` | {num} | `{text}` |")
                if len(hits) > 80:
                    print(f"| … | | _+{len(hits) - 80} more_ |")
            print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
