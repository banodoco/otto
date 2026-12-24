"""The packaged ``software.lifecycle`` reader: normalise an authored project pack.

The software organisation's dispatch manifests declare ``[state] reader =
"software.lifecycle"`` (ten of ``templates/dispatch/*.toml``). No workspace
adapter produces that reader, so the package ships one. It composes the
evidence the guards consume from the workspace's own authored records
(``plan.md`` / ``inputs.md`` / ``tasks.md``), git facts and the TD snapshot.

Local inputs are data. The reader never invents a source, never reads command
arguments or board prose as evidence, and never turns an unedited starter
value -- a ``Pending — ...`` field, ``Unassigned``, a template instruction or a
bare dash -- into a populated field, so ``field-present`` still refuses a
draft. The label map and the derived ``dependencies`` / ``completion``
fallbacks follow the Lead's confirmed field map (2026-12-20); ``Depends on =
"—"`` on a real task row is a valid populated value and stays.

This module is the first slice of ``SW R1.1``: the pack normaliser and its
git/revision facts. The TD-snapshot join for ``task-close`` and ``chunk-admit``
is wired by ``software_close_state`` and the packaged rules factory.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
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

# A block is a bold label line and its value. The value is the inline run on
# the label line, or -- when the label line is bare, as the real dev/projects
# packs write ``**Prior art:**`` and ``**Test inventory:**`` -- the bullet
# block that follows it. Capture continues to the next bold label, heading or
# table row, whichever comes first.
_BLOCK = re.compile(
    r"^\*\*(?P<label>[^*\n]+?):?\*\*[ \t]*(?P<inline>[^\n]*)\n?"
    r"(?P<rest>(?:(?!\*\*[^*\n]*\*\*|[ \t]*#{1,6}[ \t]|[ \t]*\|)[^\n]*\n)*)",
    re.MULTILINE,
)
_LIST_ITEM = re.compile(r"^[ \t]*[-*+][ \t]")
_HEADING = re.compile(r"^(?P<level>#{1,6})[ \t]+(?P<title>.+?)[ \t]*$", re.MULTILINE)
_UNCHECKED = re.compile(r"^[ \t]*[-*][ \t]+\[ \][ \t]*(?P<text>.+?)[ \t]*$", re.MULTILINE)
_PENDING = re.compile(r"^(?:pending|tbd|todo)\b", re.IGNORECASE)

# The unedited starter pack's bold fields are instructions, not evidence: an
# unedited ``project-new`` draft must expose none of them, so the declared
# ``field-present`` guards still refuse it. Values already covered by
# ``_PENDING`` (``TBD``, ``Pending — ...``) or by the dash rule are not listed,
# and the ``Status`` enum member the guards accept (``queued``) is not a
# placeholder. ``Project name`` is the creation-time title placeholder that
# ``create_project`` replaces, so it only matters for a raw starter copy.
# ``tests/test_sw_r1_1_lifecycle_reader.py`` pins this set to the packaged
# starter pack, so editing the starter cannot silently weaken a refusal.
_STARTER_BOILERPLATE = frozenset({
    "Project name",
    "Unassigned",
    "One sentence on the useful outcome.",
    "Use stable, unique task IDs, for example AB-1 and AB-2. Start the task cell "
    "with its ID, then its outcome. In Depends on, use comma-separated task IDs "
    "from this table, or — for no dependencies.",
    "List the ordered task IDs that bound the finish.",
    "Name the existing checks or tests affected, if any.",
    "What observable result, evidence and negative case would show the chosen "
    "outcome works? State the limits of that proof and the relevant integration "
    "boundary without presuming authority.",
})


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.strip().lower()).strip("-")


def is_placeholder(value: str) -> bool:
    """Whether an authored value is still unedited starter text, not evidence."""
    stripped = value.strip()
    if not stripped or set(stripped) <= {"-"} or set(stripped) <= {"—"}:
        return True
    return stripped in _STARTER_BOILERPLATE or bool(_PENDING.match(stripped))


def _block_value(inline: str, lines: list) -> str:
    """The authored value for one label: its inline run or its bullet block.

    A label with an inline value keeps today's single- or multi-line run,
    ending at the first blank line. A bare label -- ``**Prior art:**`` with
    nothing after the colon -- takes the bullet block the real packs author
    beneath it, so a canonical pack populates the same field the guards read.
    Anything else is empty, so an unedited starter or a stray label exposes no
    field and ``field-present`` still refuses.
    """
    if inline:
        parts = [inline]
        for line in lines:
            if not line.strip():
                break
            parts.append(line.strip())
        return "\n".join(parts).strip()
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index >= len(lines) or not _LIST_ITEM.match(lines[index]):
        return ""
    block = []
    while index < len(lines) and lines[index].strip():
        block.append(lines[index].rstrip())
        index += 1
    return "\n".join(block).strip()


def bold_fields(text: str) -> dict[str, str]:
    """Read ``**Label:** value`` blocks (single- or multi-line) from one document.

    Placeholders are dropped, not emitted, so a draft exposes no populated
    field. Labels are keyed by the shared kebab-case evidence vocabulary.
    """
    fields: dict[str, str] = {}
    for match in _BLOCK.finditer(text):
        label = match.group("label").strip().lower()
        key = _LABELS.get(label) or _slug(label)
        value = _block_value(match.group("inline").strip(),
                             match.group("rest").splitlines())
        if not value or is_placeholder(value):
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
        if document == "plan.md" and "completion" not in fields:
            # Plan `## Completion` is the fallback only when it carries
            # authored prose; the starter's instruction is a placeholder.
            body = _section(text, "Completion")
            if body and not is_placeholder(body):
                fields["completion"] = body
    tasks = pack_dir / "tasks.md"
    depends: list[str] = []
    if tasks.is_file():
        proofs: list[str] = []
        rows = read_task_rows(tasks.read_text(encoding="utf-8"))
        for row in rows:
            if row.task_id is None or not row.well_formed:
                continue
            # Depends on = "—" on a real task row is a valid populated value.
            value = row.depends_on.strip()
            if value:
                depends.append(value)
                fields.setdefault(f"task:{row.task_id}:depends", value)
            proof = row.proof.strip()
            if proof and not is_placeholder(proof):
                proofs.append(proof)
                fields.setdefault(f"task:{row.task_id}:focused-proof", proof)
        # The pack-level focused proof is the distinct rows' promised proof.
        if proofs:
            fields.setdefault("focused-proof", " • ".join(dict.fromkeys(proofs)))
    if "dependencies" not in fields:
        # The plan's `**Waiting on:**` header is primary; a draft's bare dash
        # does not populate it, so fall back to the task table's own rows.
        if fields.get("critical-path"):
            fields["dependencies"] = fields["critical-path"]
        elif depends:
            fields["dependencies"] = ", ".join(dict.fromkeys(depends))
    return fields, tuple(findings)

def _is_vacant(pack_dir: Path) -> bool:
    """Whether the canonical project directory holds no authored pack document."""
    return not (pack_dir.is_dir()
                and any((pack_dir / name).is_file() for name in _DOCUMENTS))


def _pack_facts(workspace, name: str, title) -> dict[str, dict[str, str]]:
    """The creation-time bytes ``project-new`` writes, keyed by document stem.

    ``project-new`` authors a pack that does not exist yet, so the reader
    resolves it from the selected manifest through the creation-only
    ``project_template_files`` seam -- the same bytes ``create_project`` would
    write, at the canonical ``projects/<name>/`` path. No file is written.
    """
    from .templates import project_template_files

    files = project_template_files(workspace, title=(title or "Project name"))
    return {Path(path).stem: {"path": f"projects/{name}/{path}",
                              "text": content.decode("utf-8")}
            for path, content in files.items()}


def _task_matches(pack_dir: Path, task) -> str:
    """Task rows already carrying this identity; ``"0"`` means the id is free."""
    tasks = pack_dir / "tasks.md"
    if not tasks.is_file():
        return "0"
    rows = read_task_rows(tasks.read_text(encoding="utf-8"))
    return str(sum(1 for row in rows if row.task_id == str(task)))


def _current_lanes(workspace, name: str) -> str:
    """Live lane memberships for this project, as ``project-move`` reads them."""
    from .delivery_guards import CURRENT, _graph
    from .ids import RecordRef

    records, index = _graph(workspace)
    memberships = index.incoming(RecordRef("project", name), "includes-project")
    return str(sum(1 for edge in memberships if records[edge.source].status in CURRENT))




def _carry_facts(workspace, name: str, target) -> dict:
    """The ``project-move`` carry facts, read from the declared graph.

    A live carry may start from a lane that is *still running*: the source lane
    is not required to be historical first, because the one atomic carry PR
    retargets both releases together. The move's own evidence names the exact
    sending lane (``source_lane``) and the canonical project identity being
    moved (``evidence-ref``); facts over the canonical records, never prose,
    and an unresolvable target leaves them unset so the declared guards refuse
    instead of fabricating.
    """
    from .delivery_guards import CURRENT, _graph
    from .ids import RecordRef

    records, index = _graph(workspace)
    memberships = [records[edge.source]
                   for edge in index.incoming(RecordRef("project", name), "includes-project")]
    # The sending lane is the lane the caller names, or the project's single
    # live membership. The argument is the lane ID the manifest declares
    # (``old``); the record ref is canonical (``lane:old``), so both spellings
    # resolve. Ambiguity resolves nothing rather than an arbitrary edge, so the
    # declared guards refuse instead of moving the wrong lane.
    def named(record):
        ref = str(record.ref)
        return target is not None and ref in (str(target), f"lane:{target}")

    if target is not None:
        candidate = next((m for m in memberships if named(m)), None)
    else:
        live = sorted((m for m in memberships if m.status in CURRENT), key=lambda m: str(m.ref))
        candidate = live[0] if len(live) == 1 else None
    if candidate is None:
        return {}
    return {"source_lane": str(candidate.ref)}


def _governing_brief(workspace, name: str) -> str | None:
    """The accepted brief revision a project's live lane is running under.

    ``task-new``'s ``#accepted-brief`` guard compares the brief it read
    against this revision, so a task whose brief has advanced since the pack
    recorded it is refused rather than admitted on a stale citation. The
    revision is the release document plus the lane brief it carries, exactly
    the pair the lane was launched from; a project with no live lane resolves
    no brief, so the guard refuses instead of fabricating one.

    Ambiguity fails closed. A single live lane under a single current release
    resolves its brief; a project reached by more than one live lane, or a
    live lane whose current release is not unique, resolves no brief rather
    than returning an arbitrary edge, so the guard refuses instead of
    admitting a task on a brief it cannot identify.
    """
    from .delivery_guards import CURRENT, _graph
    from .ids import RecordRef
    from .relationships import RelationshipError

    try:
        records, index = _graph(workspace)
    except (RelationshipError, OSError, ValueError):
        return None
    digests: list[str] = []
    for membership in index.incoming(RecordRef("project", name), "includes-project"):
        lane = records.get(membership.source)
        if lane is None or lane.status not in CURRENT:
            continue
        releases = [records.get(edge.source)
                    for edge in index.incoming(membership.source, "has-lane")]
        current = [release for release in releases
                   if release is not None and release.status in CURRENT]
        if len(current) != 1:
            return None
        release = current[0]
        release_path = Path(workspace.root) / release.source.path
        lane_path = Path(workspace.root) / lane.source.path
        if release_path.is_file() and lane_path.is_file():
            digest = hashlib.sha256(release_path.read_bytes())
            digest.update(b"\0" + lane_path.read_bytes())
            digests.append(digest.hexdigest())
    if len(digests) != 1:
        return None
    return digests[0]


def _completion_errors(invocation, name: str):
    """``_project_done`` errors for this project, or ``None`` when it is unread."""
    from dataclasses import replace

    from .delivery_guards import _project_done

    project = next((record for record in invocation.records
                    if str(record.ref) == f"project:{name}"), None)
    if project is None:
        return None
    return _project_done(invocation.workspace, replace(project, status="done"))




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
    authored pack and its content-addressed source revision, and supplies the
    pack-local facts the nine installed lifecycle manifests guard
    (``occupancy`` and ``pack.*`` for ``project-new``, ``matches`` for
    ``task-new``, ``current-lanes`` for ``project-move``, ``completion-errors``
    for ``project-complete``).

    Authored values are data: an absent pack exposes no field, an unedited
    starter exposes no field, and an unchecked owner decision is a finding,
    never evidence, so the declared guards refuse rather than fabricate.

    Authority and custody facts (``actor``, ``allowed``, ``board``, ``holder``,
    ``run-start``) are never inferred from arguments or pack prose. They are
    resolved only from a workspace's declared ``[dispatch]`` binding -- by the
    packaged dispatch composition the rules factory adds -- and stay unset
    otherwise, so a fresh clone without an authorized run fails closed with
    ``authority-unresolved``. ``brief`` is not a ``[dispatch]`` fact: it is the
    revision of the release and lane brief the project's live lane runs under,
    resolved here from the workspace's own records and left unset when no
    single live lane resolves one.
    """
    from .declarations import RecordHandle, StateRead
    from .ids import RecordRef, SourceLocation
    from .records import Record
    from .transitions import Gate

    workspace = invocation.workspace
    root = Path(invocation.root)
    name = project_name(invocation.arguments)
    if name is None:
        return StateRead({}, ())
    pack_dir = root / "projects" / name
    fields, findings = normalise_pack(root, name)
    findings = list(findings)
    path = f"projects/{name}/inputs.md"
    # The argument carries the identity; the pack carries the evidence.
    fields["project"] = name
    # The canonical project ref the manifests' row keys and board targets
    # name; the argument carries the identity, the pack carries the evidence.
    values: dict[str, object] = {"project": name, "project_ref": f"project:{name}"}
    if all((pack_dir / document).is_file() for document in _DOCUMENTS):
        revision = pack_revision(pack_dir)
        # The live revision is the evidence record's ``source`` default, and
        # the current state value ``#current-source`` compares it against. A
        # pack document cannot embed its own digest, so a workspace that keeps
        # the revision it attested the pack at exports it through
        # ``software_policy``; ``software_lifecycle_reader`` then overrides the
        # record field, leaving this live value in place, so the guard compares
        # an attested revision against the current pack rather than a value
        # against itself.
        fields["source"] = revision
        values["source"] = revision
    # Pack-local facts only: what this workspace has authored or is about to
    # author. Nothing here is authority or custody.
    if invocation.command == "project-new":
        values["pack"] = _pack_facts(workspace, name,
                                     invocation.arguments.get("title"))
        fields["occupancy"] = "vacant" if _is_vacant(pack_dir) else "occupied"
    elif invocation.command == "task-new":
        fields["matches"] = _task_matches(pack_dir, invocation.arguments.get("task"))
        brief = _governing_brief(workspace, name)
        if brief is not None:
            values["brief"] = brief
    elif invocation.command == "project-move":
        fields["current-lanes"] = _current_lanes(workspace, name)
        # A live carry's source lane may still be running, so the move's facts
        # come from the canonical graph rather than the caller: the sending
        # lane (``from``, since ``to`` is the receiving lane) and the exact
        # moved identity. They are top-level state paths, so the declared
        # ``carry`` effect can bind them; the pack's authored prose stays in
        # its own record fields.
        values.update(_carry_facts(workspace, name, invocation.arguments.get("from")))
    elif invocation.command == "project-complete":
        errors = _completion_errors(invocation, name)
        if errors is not None:
            fields["completion-errors"] = str(len(errors))
            findings.extend(
                Gate("incomplete", message, f"projects/{name}/tasks.md",
                     step="reconcile the original project rows")
                for message in errors)
    record = Record(RecordRef("project", name), SourceLocation(path, 1),
                    status=fields.get("status"), fields=fields)
    values["evidence"] = RecordHandle("evidence", record.ref, path,
                                      "software.lifecycle", record)
    return StateRead(values, tuple(findings))


#: The workspace-adapter export that supplies the ``task-close`` proof binding.
#: A workspace that declares ``[dispatch]`` and wants the TD-snapshot join
#: exports ``software_proofs(invocation, session) -> (bindings, read_receipt,
#: read_results)``. It is the one input ``read_lifecycle`` cannot derive: the
#: ``SoftwareBinding`` set and the two receipt readers carry live
#: ``PromotionTarget`` values per invocation.
PROOFS_EXPORT = "software_proofs"
#: The workspace-adapter export that supplies the workspace policy/review state
#: the ``task-close``, ``review-*`` and ``project-complete`` manifests guard
#: (``required_review``, ``open_progress``, ``review_reason``, ``head`` and, for
#: ``review-*``, ``request`` / ``report``). It exports ``software_policy(
#: invocation, session) -> Mapping``. Packaged code never fabricates these
#: values: an absent export refuses with a located ``software-policy`` gate.
POLICY_EXPORT = "software_policy"
#: The located home a ``software-closure`` refusal names.
CLOSE_SOURCE = "templates/dispatch/task-close.toml#integrated-proof"
_CLOSE_STEP = "declare [dispatch] and export software_proofs"
#: The installed manifests whose guards read workspace policy/review state.
#: ``project-complete`` reads the verified landing ``head`` the export supplies
#: (``templates/dispatch/project-complete.toml#landing``); ``project-move``
#: reads no ``head``, so it is deliberately not one of these and needs no
#: policy export.
_POLICY_COMMANDS = frozenset({"task-close", "review-start", "review-verdict",
                              "project-complete"})
_POLICY_STEP = "export software_policy(invocation, session)"

#: The installed manifest whose task argument names an EXISTING row whose
#: custody the authority facts resolve. ``task-new`` and the ``review-*`` pair
#: also name a task, but resolve ``allowed`` from the project scope instead.
_CUSTODY_COMMAND = "task-close"


def _refuse(lifecycle, code, message, source, step):
    """The pack state plus one located refusal finding."""
    from .declarations import StateRead
    from .transitions import Gate
    return StateRead(dict(lifecycle.values), tuple(lifecycle.findings) + (
        Gate(code, message, source, step=step),))


def _refuse_closure(lifecycle, message):
    """The pack state plus one located ``software-closure`` refusal."""
    return _refuse(lifecycle, "software-closure", message, CLOSE_SOURCE, _CLOSE_STEP)


def _export(workspace, name):
    """The loaded workspace module's optional named export, or None."""
    module = workspace._module
    export = getattr(module, name, None) if module is not None else None
    return export if callable(export) else None


def _proofs_export(workspace):
    """The loaded workspace module's optional ``software_proofs`` export, or None."""
    return _export(workspace, PROOFS_EXPORT)


def _policy_export(workspace):
    """The loaded workspace module's optional ``software_policy`` export, or None."""
    return _export(workspace, POLICY_EXPORT)


def _session(ports, snapshot, invocation):
    """The TD ``Session`` a ``[dispatch]`` workspace resolves for one invocation."""
    from .dispatch_commands import (CapacityStore, CommandInputs, Session,
                                    command_port)
    inputs = command_port(ports, invocation, "command_inputs", CommandInputs)
    store = command_port(ports, invocation, "command_store", CapacityStore)
    return Session(invocation, snapshot, ports, inputs, store)


def _authority_state(snapshot_reader, invocation):
    """Compose the dispatch authority facts for one invocation (SW R1.1).

    ``actor``, ``allowed``, ``session``, ``snapshot``, ``dispatch`` and
    ``dispatch_ports`` come from the workspace's declared ``[dispatch]``
    binding -- the same session ``dispatch.command`` builds. The full
    ``dispatch.command`` reader also computes a claim/accept plan and so needs a
    task argument; the project-scoped manifests name no task, so this composes
    the authority facts without the plan and resolves ``allowed`` from the
    actors bound to the invocation's scope. Only ``task-close`` resolves custody
    from an existing row: ``task-new`` names the row it is about to create (no
    custody exists yet) and the ``review-*`` pair authorize by role, so all
    three resolve ``allowed`` from the project scope like the project-scoped
    manifests.
    """
    from dataclasses import replace

    from .declarations import StateRead
    from .dispatch_commands import (CommandInputs, allowed_actors, command_port,
                                    role_pair)
    value = snapshot_reader(invocation)
    snapshot = value.values["snapshot"]
    ports = value.values["dispatch_ports"]
    inputs = command_port(ports, invocation, "command_inputs", CommandInputs)
    values = {"snapshot": snapshot, "dispatch": snapshot, "dispatch_ports": ports,
              "actor": role_pair(inputs.actor)}
    name = project_name(invocation.arguments)
    row = invocation.arguments.get("task")
    if invocation.command == _CUSTODY_COMMAND and row is not None:
        # ``task-close`` resolves custody from the canonical TaskRef, exactly as
        # ``software_close_state`` does, so the project is prefixed back on.
        task_ref = f"task:{name}/{row}" if name else row
        session = _session(ports, snapshot, replace(
            invocation, arguments={**invocation.arguments, "task": task_ref}))
        values["session"] = session
        values["allowed"] = tuple(role_pair(actor) for actor in allowed_actors(session))
    else:
        scope = f"project:{name}" if name else None
        values["allowed"] = (
            tuple(role_pair(binding.key) for binding in snapshot.actors
                  if scope in binding.scopes)
            if scope is not None else ())
    return StateRead(values, tuple(value.findings))


def _policy_state(workspace, snapshot_reader, invocation):
    """Merge the workspace's ``software_policy`` mapping beneath pack state.

    Returns a ``StateRead``. A command that reads no policy state yields no
    values and no findings; a policy-reading command whose workspace exports no
    ``software_policy`` (or whose export fails) yields a located
    ``software-policy`` refusal and never a fabricated disposition.
    """
    from .declarations import StateRead
    from .transitions import Gate
    if invocation.command not in _POLICY_COMMANDS:
        return StateRead({}, ())
    source = f"templates/dispatch/{invocation.command}.toml#software-policy"
    export = _policy_export(workspace)
    if snapshot_reader is None or export is None:
        return StateRead({}, (Gate("software-policy",
            f"{invocation.command} needs the workspace's {POLICY_EXPORT}(invocation, session) export",
            source, step=_POLICY_STEP),))
    try:
        value = snapshot_reader(invocation)
        session = _session(value.values["dispatch_ports"], value.values["snapshot"], invocation)
        mapping = export(invocation, session)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        return StateRead({}, (Gate("software-policy", str(exc), source, step=_POLICY_STEP),))
    if not isinstance(mapping, Mapping):
        return StateRead({}, (Gate("software-policy",
            f"{POLICY_EXPORT} must return a mapping", source, step=_POLICY_STEP),))
    return StateRead(dict(mapping), ())


def _attested_source(workspace, snapshot_reader, invocation):
    """The source revision a workspace attests for this pack, or ``None``.

    ``#current-source`` (``project-ready``, ``project-claim``, ``project-move``,
    ``project-complete``, ``review-start`` and ``task-close``) compares the
    evidence record's ``source`` field against the live ``pack_revision``. A
    pack document cannot embed its own digest, so ``read_lifecycle`` supplies
    the live revision as the record default; a workspace that keeps the
    revision it attested the pack at exports it through ``software_policy`` as
    ``source``. That export stays optional here -- it is never required for a
    command that reads no policy state -- so an absent or unreadable export
    leaves the live revision in place rather than refusing.
    """
    export = _policy_export(workspace)
    if export is None or snapshot_reader is None:
        return None
    try:
        value = snapshot_reader(invocation)
        session = _session(value.values["dispatch_ports"], value.values["snapshot"], invocation)
        mapping = export(invocation, session)
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        return None
    if not isinstance(mapping, Mapping):
        return None
    source = mapping.get("source")
    return source if isinstance(source, str) and source else None


def _attest_source(lifecycle, source):
    """The state with its evidence record's ``source`` field set to ``source``.

    Only the record field changes: the state's own ``source`` value keeps the
    live ``pack_revision``, so ``#current-source`` compares an attested
    revision against the current pack instead of a value to itself.
    """
    from dataclasses import replace

    from .declarations import RecordHandle, StateRead
    values = dict(lifecycle.values)
    handle = values.get("evidence")
    if isinstance(handle, RecordHandle) and handle.record is not None:
        record = replace(handle.record, fields={**handle.record.fields, "source": source})
        values["evidence"] = replace(handle, record=record)
    return StateRead(values, lifecycle.findings)


def software_lifecycle_reader(workspace, snapshot_reader=None):
    """The installed ``software.lifecycle`` reader (SW R1.1).

    The reader composes, beneath the authored pack state: the dispatch
    authority facts (``actor``/``allowed``/``session``/``snapshot``/
    ``dispatch``/``dispatch_ports``) from the workspace's declared ``[dispatch]``
    binding, and the workspace policy/review state from its ``software_policy``
    export. ``task-close`` then joins the composed state to the workspace's TD
    session and its supplied ``software_proofs`` binding through
    ``software_close_state``; every other command is the composed pack reader.

    The reader fails closed, with a located gate and never a fabricated fact:
    without ``[dispatch]`` ``actor``/``allowed`` stay unset (the declared
    authority guards refuse with ``authority-unresolved``); a policy-reading
    command without ``software_policy`` refuses with ``software-policy``; and
    ``task-close`` additionally refuses with ``software-closure`` when
    ``[dispatch]`` or ``software_proofs`` is absent.
    """
    from .declarations import StateRead

    def reader(invocation):
        lifecycle = read_lifecycle(invocation)
        if snapshot_reader is not None:
            try:
                authority = _authority_state(snapshot_reader, invocation)
            except (ValueError, KeyError, TypeError, AttributeError, OSError):
                authority = None
            if authority is not None:
                lifecycle = StateRead({**authority.values, **lifecycle.values},
                                      (*authority.findings, *lifecycle.findings))
        attested = _attested_source(workspace, snapshot_reader, invocation)
        if attested is not None:
            lifecycle = _attest_source(lifecycle, attested)
        policy = _policy_state(workspace, snapshot_reader, invocation)
        lifecycle = StateRead({**policy.values, **lifecycle.values},
                              (*lifecycle.findings, *policy.findings))
        if invocation.command != "task-close":
            return lifecycle
        if snapshot_reader is None:
            return _refuse_closure(
                lifecycle, "task-close needs a declared [dispatch] binding for the TD snapshot")
        prover = _proofs_export(workspace)
        if prover is None:
            return _refuse_closure(
                lifecycle, f"task-close needs the workspace's {PROOFS_EXPORT}(invocation, session) export")
        from .delivery_guards import software_close_state
        try:
            value = snapshot_reader(invocation)
            session = _session(value.values["dispatch_ports"], value.values["snapshot"], invocation)
            bindings, read_receipt, read_results = prover(invocation, session)
        except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
            return _refuse_closure(lifecycle, str(exc))
        return software_close_state(session, lifecycle, bindings, read_receipt, read_results)
    return reader
