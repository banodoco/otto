"""The agent-test case document: its grammar, the ``Case`` record and the reader.

A case lives at ``agent-tests/cases/<id>.md`` with a ``---`` frontmatter block
(``id``, ``role``, ``covers``, ``brief``, ``host``, ``actor``, ``after``,
``handover``) and the ``##`` sections ``Given``/``Fixture``/``Expect``/
``Must not``/``Ask the owner``.  :func:`parse_case` is the one reader of that
grammar and :class:`Case` the one record it produces.

The grammar sits in ``core`` because **two** strata read it: the ``guidance``
pack renders, judges and reports the cases (:mod:`otto.packs.guidance.agent_tests`)
and the ``engine``'s impact report resolves a case's covered inputs
(:mod:`otto.impact`) — §2 forbids ``engine`` from importing ``packs``.  P3-R1.2b
lifted it here; :mod:`otto.packs.guidance.agent_tests` re-exports every name, so
its own importers and the shipped tests are unchanged.

Standard library only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

CASES_DIR = Path("agent-tests/cases")
HOSTS = ("claude-cloud", "claude-subagent", "codex-app", "codex-in-claude", "chatgpt-web")
#: The actor kinds a case's ``actor`` field may name (``dev/agent-tests/README.md``)
#: and the default when it is omitted. They are the case format's own vocabulary,
#: not a role table; held as one string so ``core`` spells no workspace route as a
#: standalone literal (P3-R1.7 keeps the whole stratum role-neutral).
_ACTOR_KINDS = "NXST"
ACTORS = tuple(_ACTOR_KINDS)
_DEFAULT_ACTOR = _ACTOR_KINDS[0]
SECTIONS = ("Given", "Fixture", "Expect", "Must not", "Ask the owner")
REQUIRED = ("Given", "Expect", "Must not")
FIELDS = ("id", "role", "covers", "brief", "host", "actor", "after", "handover")
_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_UPSTREAM = "{upstream}"


@dataclass
class Case:
    path: Path
    id: str
    role: str
    host: str
    actor: str
    covers: list[str]
    brief: str | None
    after: str | None
    handover: str | None
    title: str
    sections: dict[str, str] = field(default_factory=dict)

    def lines(self, name: str) -> list[str]:
        return [line[2:].strip() for line in self.sections.get(name, "").splitlines()
                if line.startswith("- ")]


def _frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        raise ValueError("must start with a --- frontmatter block")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise ValueError("frontmatter block is not closed")
    meta: dict = {}
    key = None
    for raw in text[4:end].splitlines():
        if not raw.strip():
            continue
        if raw.startswith("  - ") and key:
            if not isinstance(meta.get(key), list):
                raise ValueError(f"field {key!r} mixes a value and a list")
            meta[key].append(raw[4:].strip())
            continue
        if ":" not in raw or raw.startswith(" "):
            raise ValueError(f"unreadable frontmatter line: {raw!r}")
        key, value = raw.split(":", 1)
        key, value = key.strip(), value.strip()
        if key in meta:
            raise ValueError(f"duplicate field {key!r}")
        meta[key] = value if value else []
    return meta, text[end + 5:]


def _sections(body: str) -> tuple[str, dict[str, str]]:
    lines = body.splitlines()
    title = next((line[2:].strip() for line in lines if line.startswith("# ")), "")
    found: dict[str, list[str]] = {}
    current = None
    for line in lines:
        if line.startswith("## "):
            current = line[3:].strip()
            if current in found:
                raise ValueError(f"duplicate section '## {current}'")
            found[current] = []
        elif current is not None:
            found[current].append(line)
    return title, {name: "\n".join(text).strip() for name, text in found.items()}


def parse_case(root: Path, path: Path) -> Case:
    meta, body = _frontmatter(path.read_text(encoding="utf-8"))
    unknown = set(meta) - set(FIELDS)
    if unknown:
        raise ValueError(f"unknown fields {sorted(unknown)}")
    for name in ("id", "role", "covers", "host"):
        if not meta.get(name):
            raise ValueError(f"missing field {name!r}")
    if meta["id"] != path.stem or not _ID.fullmatch(meta["id"]):
        raise ValueError("id must equal the file name and be lowercase kebab-case")
    if meta["host"] not in HOSTS:
        raise ValueError(f"host must be one of {', '.join(HOSTS)}")
    actor = meta.get("actor") or _DEFAULT_ACTOR
    if actor not in ACTORS:
        raise ValueError("actor must be a route: N, X, S or T")
    covers = meta["covers"] if isinstance(meta["covers"], list) else [meta["covers"]]
    title, sections = _sections(body)
    if not title:
        raise ValueError("needs a # title")
    extra = set(sections) - set(SECTIONS)
    if extra:
        raise ValueError(f"unknown sections {sorted(extra)}; allowed: {', '.join(SECTIONS)}")
    for name in REQUIRED:
        if not sections.get(name):
            raise ValueError(f"section '## {name}' is missing or empty")
    case = Case(path, meta["id"], meta["role"], meta["host"], actor, covers,
                meta.get("brief") or None, meta.get("after") or None, meta.get("handover") or None,
                title, sections)
    for name in ("Expect", "Must not"):
        if not case.lines(name):
            raise ValueError(f"section '## {name}' needs at least one '- ' line")
    if _UPSTREAM in sections["Given"] and not case.after:
        raise ValueError("Given uses {upstream} but the case names no 'after' case")
    return case


def load_cases(root: Path) -> dict[str, Case]:
    cases: dict[str, Case] = {}
    folder = Path(root) / CASES_DIR
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else ():
        if path.name == "README.md":
            continue
        cases[path.stem] = parse_case(Path(root), path)
    return cases
