"""Otto dev's delivery policy, on the ordinary check/transition registry.

These are read-only preflight checks, not authorization or qualification.
The manager independently verifies the referenced authority, current custody,
holds, review allowance and proof receipts before dispatch or completion.
"""
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import os
import re
import subprocess

from otto.checks import Check, LINK
from otto.config import load_workspace
from otto.ids import RecordRef
from otto.markdown import named_field_matches
from otto.records import load_records, _live_lines
from otto.relationships import RelationshipIndex, RelationshipSchema
from otto.templates import check_pack_shape, read_task_rows
from otto.transitions import Guard, Transition


# Local trust binding, not a basename, caller-supplied URL or tracking ref.
PLANNING_ORIGINS = frozenset({
    "https://github.com/banodoco/otto.git",
    "https://github.com/banodoco/otto",
    "git@github.com:banodoco/otto.git",
    "ssh://git@github.com/banodoco/otto.git",
})
PLANNING_REF = "refs/heads/main"
CURRENT = {"active", "running", "paused", "prepared"}
READY = {"active", "running"}
HISTORY = {"done", "closed", "published", "historical", "released",
           "superseded", "archived", "cancelled"}
STATES = CURRENT | HISTORY | {"queued", "draft"}
SELECTION = ("release", "lane", "source")
RUN_CONTEXT = ("project", "task", "run_start", "authority", "manager",
               "session", "board", "reservation", "custody", "hold_clearance",
               "review_allowance", "host", "proof_owner", "proof_venue",
               "proof_command")
PLACEHOLDERS = {"pending", "unknown", "not assigned", "unassigned", "tbd",
                "none", "-", "—", "not available", "unavailable", "unverified",
                "not verified", "refused", "not authorized", "not launched", "n/a"}
RECEIPT_CONTEXT = ("run_start", "authority", "board", "reservation", "custody",
                   "hold_clearance", "review_allowance")


def _state(record):
    return (record.status or "").strip().lower()


def _graph(workspace):
    batch = load_records(workspace)
    index = RelationshipIndex.from_batch(
        batch, schema=RelationshipSchema.from_workspace(workspace))
    return {record.ref: record for record in batch.records}, index


def _read(workspace, path):
    target = workspace.root / path
    if not target.resolve().is_relative_to(workspace.root):
        raise ValueError(f"{path}: source outside workspace")
    return target.read_text(encoding="utf-8")


def _tasks(workspace, project):
    path = Path(project.source.path).with_name("tasks.md")
    return read_task_rows(_read(workspace, path))


def _project_done(workspace, project):
    if _state(project) != "done":
        return [f"{project.source.path}: {project.ref} is not done"]
    rows = _tasks(workspace, project)
    errors = check_pack_shape(workspace, (project,))
    if not rows:
        errors.append(f"{project.ref}: completion has no task evidence")
    for row in rows:
        if not row.well_formed or not row.task_id or not row.progress.startswith("[x]"):
            errors.append(f"{project.ref}: incomplete task at tasks.md:{row.line}")
    return errors


def _lane_done(workspace, records, index, lane):
    return [error
            for edge in index.outgoing(lane, "includes-project")
            for error in _project_done(workspace, records[edge.target])]


def _invariants(workspace, records, index):
    errors = []
    owners = {}
    for ref, record in records.items():
        state = _state(record)
        if ref.kind in {"release", "lane"} and state not in STATES:
            errors.append(f"{record.source.path}: unknown or missing delivery status {state!r}")
        if ref.kind != "lane":
            continue
        parents = [edge.source for edge in index.incoming(ref, "has-lane")]
        current = [parent for parent in parents if _state(records[parent]) in CURRENT]
        if state in CURRENT:
            if len(current) != 1:
                errors.append(f"{record.source.path}: {ref} requires one current governing release; "
                              f"found {', '.join(map(str, current)) or 'none'}")
            for edge in index.outgoing(ref, "includes-project"):
                owners.setdefault(edge.target, []).append(ref)
        # A current declaration of completion cannot hide unfinished work.
        # Historical lanes under historical releases are not re-judged using
        # today's project state; a later run may have continued that project.
        if state == "done" and current:
            errors.extend(_lane_done(workspace, records, index, ref))
        if state in READY:
            for parent in parents:
                if _state(records[parent]) == "done" and not current:
                    errors.append(f"{parent}: done but {ref} still active without a receiving release")
    for project, lanes in sorted(owners.items()):
        if len(lanes) > 1:
            sources = ", ".join(f"{lane} ({records[lane].source.path})" for lane in sorted(lanes))
            errors.append(f"{project}: conflicting current lanes: {sources}")
    # Project completion is checked for current governed projects only.
    for ref in sorted(owners):
        if _state(records[ref]) == "done":
            errors.extend(_project_done(workspace, records[ref]))
    return errors


def register_checks(workspace):
    def run(context):
        try:
            records, index = _graph(workspace)
            return _invariants(workspace, records, index)
        except (OSError, UnicodeError, ValueError) as exc:
            return [str(exc)]
    return (Check("delivery-invariants", "always",
                  "Check declared current delivery membership and completion", run),)


def _git(root, *args):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_NO_LAZY_FETCH="1")
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args], env=env, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"advertised planning source cannot be verified ({args[0]})") from exc


def _source_snapshot(workspace, source, target):
    """Read the advertised commit, not origin/main, HEAD or uncommitted bytes.

    No fetch, checkout, ref update or execution of a different adapter. The
    scratch directory contains Markdown, byte-identical declarations and an
    inert adapter placeholder; Otto's existing discovery and readers resolve
    canonical record identities without re-executing the adapter.
    """
    origin = _git(workspace.root, "remote", "get-url", "origin").decode().strip()
    if origin not in PLANNING_ORIGINS:
        raise ValueError("origin does not match the configured planning repository")
    advertised = _git(workspace.root, "ls-remote", "--exit-code", "origin",
                      PLANNING_REF).decode().splitlines()
    if advertised != [f"{source}\t{PLANNING_REF}"]:
        raise ValueError("selected source does not match the advertised planning ref")
    repo = Path(_git(workspace.root, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    prefix = workspace.root.relative_to(repo).as_posix()
    prefix = "" if prefix == "." else prefix + "/"
    entries = _git(workspace.root, "ls-tree", "-r", "-z", "--full-tree", source,
                   *([ "--", prefix] if prefix else []))
    policy = {"otto.toml", workspace.config.adapters.module}
    copied = set()
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        full = raw_path.decode()
        if not full.startswith(prefix):
            continue
        path = PurePosixPath(full[len(prefix):])
        name = path.as_posix()
        if name not in policy and path.suffix != ".md":
            continue
        if path.is_absolute() or ".." in path.parts or metadata.split()[0] not in {b"100644", b"100755"}:
            raise ValueError(f"unverifiable planning source: {name}")
        content = _git(workspace.root, "show", f"{source}:{full}")
        if name in policy and content != (workspace.root / name).read_bytes():
            raise ValueError(f"{name}: local delivery policy differs from advertised source")
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"" if name == workspace.config.adapters.module else content)
        copied.add(name)
    if not policy <= copied:
        raise ValueError("advertised planning source is missing the selected delivery policy")
    return load_workspace(target, validate_registrations=False)


def _required(args, names):
    return [f"missing required context --{name.replace('_', '-')}"
            for name in names if not isinstance(getattr(args, name, None), str)
            or not getattr(args, name).strip()
            or getattr(args, name).strip().lower() in PLACEHOLDERS]


def _receipt_references(args, names):
    errors = []
    for name in names:
        value = getattr(args, name)
        try:
            url = urlsplit(value)
            valid = (url.scheme == "https" and bool(url.hostname) and bool(url.path.strip("/"))
                     and not url.username and not url.password
                     and not any(char.isspace() for char in value))
        except ValueError:
            valid = False
        if not valid:
            errors.append(f"--{name.replace('_', '-')} must reference a durable HTTPS receipt")
    return errors


def _ref(records, kind, value):
    ref = RecordRef.parse(value)
    if ref.kind != kind or ref not in records:
        raise ValueError(f"unknown or incorrectly typed {kind}: {value}")
    return ref


def _selection(records, index, args):
    release = _ref(records, "release", args.release)
    lane = _ref(records, "lane", args.lane)
    if lane not in {edge.target for edge in index.outgoing(release, "has-lane")}:
        raise ValueError(f"{release} does not govern {lane}")
    return release, lane


def _same_selected(local, live, paths):
    errors = []
    for path in sorted({Path(path).as_posix() for path in paths}):
        try:
            if _read(local, path) != _read(live, path):
                errors.append(f"{path}: local record differs from advertised source")
        except (OSError, UnicodeError, ValueError):
            errors.append(f"{path}: selected local record cannot be verified")
    return errors


def _run_start(workspace, project, args):
    path = Path(project.source.path).with_name("inputs.md")
    # Use the same live-line masking as the generic record reader.
    live = "\n".join(_live_lines(_read(workspace, path)))
    fields = named_field_matches(live, ("Run start",))
    if len(fields) != 1:
        return [f"{path}: expected one actual Run start field"]
    value = fields[0].group(2)
    if re.match(r"(?i)\s*(pending|prepared|not launched|not authorized|held)\b", value):
        return [f"{path}: Run start is not an actual authorized start"]
    links = {match.group(1) for match in LINK.finditer(value)}
    missing = [key for key, present in (
        ("run-start", args.run_start in links),
        ("board", args.board in links),
        ("manager", args.manager in value),
        ("session", args.session in value),
    ) if not present]
    return [f"{path}: Run start does not bind {key}" for key in missing]


def _task_ready(workspace, project, task):
    rows = _tasks(workspace, project)
    errors = check_pack_shape(workspace, (project,))
    matches = [row for row in rows if row.task_id == task and row.well_formed]
    if len(matches) != 1:
        return errors + [f"{project.ref}: unknown or ambiguous task {task}"]
    row = matches[0]
    if not row.progress.startswith("[ ]"):
        errors.append(f"{project.ref}: task {task} is not open")
    if not row.scope.strip() or not row.proof.strip():
        errors.append(f"{project.ref}: task {task} lacks scope or focused proof")
    for dependency in row.depends_on.split(","):
        dependency = dependency.strip().strip("*\x60")
        if dependency in {"", "-", "—"}:
            continue
        found = [other for other in rows if other.task_id == dependency and other.well_formed]
        if len(found) != 1 or not found[0].progress.startswith("[x]"):
            errors.append(f"{project.ref}: task {task} dependency {dependency} is not complete")
    return errors


def _live_scopes(workspace, records, index, selected):
    """Authoritative open scope evidence for the manager's overlap decision.

    An overlap is a diagnostic, not automatically a conflicting assignment.
    This is not a second reservation ledger or an inferred permission.
    """
    scopes = []
    for lane, record in sorted(records.items()):
        if lane.kind != "lane" or _state(record) not in CURRENT:
            continue
        for edge in index.outgoing(lane, "includes-project"):
            project = records[edge.target]
            if project.ref == selected or _state(project) in HISTORY:
                continue
            for row in _tasks(workspace, project):
                if row.well_formed and row.task_id and row.progress.startswith("[ ]"):
                    scopes.append((str(lane), str(project.ref), row.task_id, row.scope))
    return tuple(scopes)


def inspect_current_delivery(workspace, args):
    """Return (blocking findings, live scope inventory) without writing anything.

    The explicit context values point to independently accepted current
    receipts. Their presence and canonical Run start binding are checkable;
    their authenticity, hold/review and sole-writer attestations remain the
    accountable actor's responsibility, not inferred from arbitrary text.
    """
    errors = _required(args, SELECTION + RUN_CONTEXT)
    if errors:
        return errors, ()
    errors = _receipt_references(args, RECEIPT_CONTEXT)
    if errors:
        return errors, ()
    if not re.fullmatch(r"[0-9a-f]{40}", args.source):
        return ["--source must be an exact full planning commit SHA"], ()
    try:
        with TemporaryDirectory(prefix="otto-delivery-source-") as directory:
            live = _source_snapshot(workspace, args.source, Path(directory))
            records, index = _graph(live)
            errors = _invariants(live, records, index)
            release, lane = _selection(records, index, args)
            project = _ref(records, "project", args.project)
            if project not in {edge.target for edge in index.outgoing(lane, "includes-project")}:
                errors.append(f"{project} is not included in {lane}")
            if _state(records[release]) not in READY or _state(records[lane]) not in READY:
                errors.append("selected release and lane must be active or running")
            if _state(records[project]) in HISTORY | {"paused", "prepared"}:
                errors.append(f"{project}: selected project is not ready to dispatch")
            pack = Path(records[project].source.path).parent
            errors.extend(_same_selected(workspace, live, (
                records[release].source.path, records[lane].source.path,
                records[project].source.path, pack / "inputs.md", pack / "tasks.md")))
            errors.extend(_run_start(live, records[project], args))
            errors.extend(_task_ready(live, records[project], args.task))
            return errors, _live_scopes(live, records, index, project)
    except (OSError, UnicodeError, ValueError) as exc:
        return [str(exc)], ()


def _completion(workspace, args):
    errors = _required(args, SELECTION + ("completion_evidence",))
    if errors:
        return errors
    errors = _receipt_references(args, ("completion_evidence",))
    if errors:
        return errors
    if not re.fullmatch(r"[0-9a-f]{40}", args.source):
        return ["--source must be an exact full planning commit SHA"]
    try:
        with TemporaryDirectory(prefix="otto-delivery-source-") as directory:
            live = _source_snapshot(workspace, args.source, Path(directory))
            records, index = _graph(live)
            release, lane = _selection(records, index, args)
            errors = _invariants(live, records, index)
            if _state(records[release]) not in READY or _state(records[lane]) not in READY | {"done"}:
                errors.append("completion requires the current governing release and lane")
            paths = [records[release].source.path, records[lane].source.path]
            for edge in index.outgoing(lane, "includes-project"):
                path = Path(records[edge.target].source.path)
                paths.extend((path, path.with_name("inputs.md"), path.with_name("tasks.md")))
            errors.extend(_same_selected(workspace, live, paths))
            errors.extend(_lane_done(live, records, index, lane))
            return list(dict.fromkeys(errors))
    except (OSError, UnicodeError, ValueError) as exc:
        return [str(exc)]


def _arguments(names):
    def declare(parser):
        for name in names:
            parser.add_argument("--" + name.replace("_", "-"))
    return declare


def register_transitions(workspace):
    # No effects: passing these preflights is not a dispatch or closure, and
    # does not make referenced external evidence true. RD-5 owns qualification.
    return (
        Transition("delivery-ready", "Inspect a selected delivery task before dispatch",
                   arguments=_arguments(SELECTION + RUN_CONTEXT),
                   guards=(Guard.from_check("relationship-validity"),
                           Guard("current-delivery", lambda w, a: inspect_current_delivery(w, a)[0]))),
        Transition("delivery-completion", "Inspect selected lane completion prerequisites",
                   arguments=_arguments(SELECTION + ("completion_evidence",)),
                   guards=(Guard.from_check("relationship-validity"),
                           Guard("delivery-completion", _completion))),
    )
