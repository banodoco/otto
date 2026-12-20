"""The packaged ``software.lifecycle`` reader: normalise an authored project pack.

The software organisation's dispatch manifests declare ``[state] reader =
"software.lifecycle"`` (ten of ``templates/dispatch/*.toml``). No workspace
adapter produces that reader, so the package ships one. It composes the
evidence the guards consume from the workspace's own authored records
(``plan.md`` / ``inputs.md`` / ``tasks.md``), git facts and the TD snapshot.

Local inputs are data. The reader never invents a source, never reads command
arguments or board prose as evidence, and never turns an unedited starter
placeholder (``Pending — ...`` / template boilerplate) into a populated field,
so ``field-present`` still refuses a draft. ``Depends on = "—"`` in a task row
is a valid populated value and stays.

This module is the first slice of ``SW R1.1``: the pack normaliser and its
git/revision facts. The TD-snapshot join for ``task-close`` and ``chunk-admit``
is wired by ``software_close_state`` and the packaged rules factory.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .templates import read_task_rows

# Authored field label (lower-cased, spaces collapsed) -> the kebab-case
# evidence key the manifests' guards reference. Labels absent here are exposed
# under a slug of their own label so a new authored field is never silently
# dropped.
_LABELS = {
    "goal": "goal",
    "status": "status",
    "owner": "owner",
    "estimate": "estimate",
    "waiting on": "dependencies",
    "template": "template",
    "scope decision": "scope",
    "prior art": "prior-art",
    "approach": "approach",
    "challenge": "challenge",
    "taste / ux check": "taste-ux-check",
    "proof and limits": "completion",
    "review rounds": "review-rounds",
    "run start": "run-start",
    "task ids": "task-ids",
    "critical path": "critical-path",
    "test inventory": "test-inventory",
}
_DOCUMENTS = ("plan.md", "inputs.md", "tasks.md")

# A block is: a bold label line, then its value, then optional continuation
# lines up to the next bold label, heading, list item or blank line.
_BLOCK = re.compile(
    r"^\*\*(?P<label>[^*\n]+?):?\*\*[ \t]*(?P<inline>[^\n]*)\n?"
    r"(?P<rest>(?:(?!\*\*|[ \t]*#|[ \t]*[-*|]|\n)[^\n]*\n)*)",
    re.MULTILINE,
)
_HEADING = re.compile(r"^(?P<level>#{1,6})[ \t]+(?P<title>.+?)[ \t]*$", re.MULTILINE)
_UNCHECKED = re.compile(r"^[ \t]*[-*][ \t]+\[ \][ \t]*(?P<text>.+?)[ \t]*$", re.MULTILINE)
_PENDING = re.compile(r"^(?:pending|tbd|todo)\b", re.IGNORECASE)

# A bare dash in a dependency position is an authored "no prerequisites", not
# an unedited starter placeholder: the reader contract keeps it as a value.
_DASH_AS_NONE = frozenset({"dependencies"})


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.strip().lower()).strip("-")


def is_placeholder(value: str) -> bool:
    """Whether an authored value is still unedited starter boilerplate."""
    stripped = value.strip()
    if not stripped or set(stripped) <= {"-"} or set(stripped) <= {"—"}:
        return True
    return bool(_PENDING.match(stripped))


def bold_fields(text: str) -> dict[str, str]:
    """Read ``**Label:** value`` blocks (single- or multi-line) from one document.

    Placeholders are dropped, not emitted, so a draft exposes no populated
    field. Labels are keyed by the shared kebab-case evidence vocabulary.
    """
    fields: dict[str, str] = {}
    for match in _BLOCK.finditer(text):
        label = match.group("label").strip().lower()
        key = _LABELS.get(label) or _slug(label)
        parts = [match.group("inline").strip()]
        parts.extend(line.strip() for line in match.group("rest").splitlines())
        value = "\n".join(part for part in parts if part).strip()
        if not value or (is_placeholder(value)
                         and not (key in _DASH_AS_NONE and value in {"-", "—"})):
            continue
        fields[key] = value
    return fields


def _section(text: str, title: str) -> str | None:
    """Return the body of the ``## <title>`` section, exclusive of headings."""
    headings = list(_HEADING.finditer(text))
    for index, heading in enumerate(headings):
        if heading.group("level") != "##" or heading.group("title").strip().lower() != title.lower():
            continue
        end = next((h.start() for h in headings[index + 1:]), len(text))
        return text[heading.end():end].strip()
    return None


def owner_decision_findings(text: str, path: str):
    """Unchecked ``- [ ]`` items under ``## Owner decisions`` as findings.

    An unresolved owner decision is surfaced, never silently treated as
    evidence; a reader that hid it would let an active project claim past it.
    """
    from .transitions import Decision

    body = _section(text, "Owner decisions")
    if not body:
        return ()
    return tuple(
        Decision("pending-scope", line.group("text").strip(),
                 f"{path}#owner-decisions", deciding_role="owner",
                 step="record the accepted scope")
        for line in _UNCHECKED.finditer(body)
    )


def pack_revision(pack_dir: Path) -> str:
    """The SHA-256 identity of the three authored documents, in fixed order."""
    digest = hashlib.sha256()
    for name in _DOCUMENTS:
        digest.update(name.encode("utf-8") + b"\0" + (pack_dir / name).read_bytes())
    return digest.hexdigest()


def normalise_pack(root: Path, project_ref: str) -> tuple[dict[str, str], tuple]:
    """Compose the evidence vocabulary for one project from its authored pack.

    Reads ``projects/<name>/{plan,inputs,tasks}.md`` only; git and TD facts
    are joined by the caller. Missing documents yield no fields, so the guards
    refuse rather than fabricate.
    """
    name = project_ref.split(":", 1)[1] if ":" in project_ref else project_ref
    pack_dir = Path(root) / "projects" / name
    fields: dict[str, str] = {}
    findings: list = []
    for document in _DOCUMENTS:
        path = pack_dir / document
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for key, value in bold_fields(text).items():
            fields.setdefault(key, value)
        if document == "inputs.md":
            findings.extend(owner_decision_findings(text, f"projects/{name}/{document}"))
    tasks = pack_dir / "tasks.md"
    if tasks.is_file():
        proofs: list[str] = []
        rows = read_task_rows(tasks.read_text(encoding="utf-8"))
        for row in rows:
            if row.task_id is None or not row.well_formed:
                continue
            # Depends on = "—" is a valid populated value (no prerequisites).
            fields.setdefault(f"task:{row.task_id}:depends", row.depends_on.strip() or "—")
            proof = row.proof.strip()
            if proof and not is_placeholder(proof):
                proofs.append(proof)
                fields.setdefault(f"task:{row.task_id}:focused-proof", proof)
        # The pack-level focused proof is the distinct rows' promised proof.
        if proofs:
            fields.setdefault("focused-proof", " • ".join(dict.fromkeys(proofs)))
    return fields, tuple(findings)


def project_name(arguments) -> str | None:
    """The project identity an invocation names, or ``None`` when it names none."""
    raw = arguments.get("project")
    if raw is None:
        return None
    name = str(raw).split(":", 1)[1] if ":" in str(raw) else str(raw)
    return name.strip() or None


def read_lifecycle(invocation):
    """The packaged ``software.lifecycle`` state reader (SW R1.1).

    Composes the manifest's ``evidence`` RecordHandle from the workspace's own
    authored pack and its content-addressed source revision. Authored values are
    data: an absent pack exposes no field, an unedited starter exposes no field,
    and an unchecked owner decision is a finding, never evidence, so the declared
    guards refuse rather than fabricate.
    """
    from .declarations import RecordHandle, StateRead
    from .ids import RecordRef, SourceLocation
    from .records import Record

    root = Path(invocation.root)
    name = project_name(invocation.arguments)
    if name is None:
        return StateRead({}, ())
    pack_dir = root / "projects" / name
    fields, findings = normalise_pack(root, name)
    path = f"projects/{name}/inputs.md"
    # The argument carries the identity; the pack carries the evidence.
    fields["project"] = name
    values: dict[str, object] = {"project": name}
    if all((pack_dir / document).is_file() for document in _DOCUMENTS):
        revision = pack_revision(pack_dir)
        fields["source"] = revision
        values["source"] = revision
    record = Record(RecordRef("project", name), SourceLocation(path, 1),
                    status=fields.get("status"), fields=fields)
    values["evidence"] = RecordHandle("evidence", record.ref, path,
                                      "software.lifecycle", record)
    return StateRead(values, tuple(findings))
