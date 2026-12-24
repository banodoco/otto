"""Common read-only delivery guards for workspaces selecting delivery.

The workspace's committed declaration binds planning trust. The package does
not choose an origin, release name, package publication policy or M1/M2 gate.
Otto dev retains its existing adapter until a released reader permits cutover.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from urllib.parse import urlsplit
import json
import os
import re
import subprocess
import tomllib

from .boards import BoardFormatError, read_board, validate_body_form
from .checks import Check, LINK
from .config import load_workspace, read_declaration
from .ids import RecordRef
from .markdown import named_field_matches
from .records import load_records, live_lines
from .relationships import RelationshipIndex, RelationshipSchema
from .templates import PACKAGE_ROOT, _tables, check_pack_shape, read_task_rows
from .transitions import Decision, Gate, Guard, Transition

if TYPE_CHECKING:
    from .declarations import ConfirmedResult
    from .dispatch_capacity import PromotionTarget
    from .dispatch_decisions import RunObservation


def validate_planning_trust(raw):
    """Validate the explicitly declared trust; absence is never a default."""
    if raw is None:
        raise ValueError("missing delivery trust declaration [delivery]")
    if not isinstance(raw, dict):
        raise ValueError("delivery trust declaration must be a table")
    unknown = set(raw) - {"planning_origins", "planning_ref"}
    if unknown:
        raise ValueError(f"unknown delivery trust field: {sorted(unknown)[0]}")
    origins = raw.get("planning_origins")
    if (not isinstance(origins, list) or not origins
            or not all(isinstance(value, str) for value in origins)
            or len(set(origins)) != len(origins)):
        raise ValueError("delivery.planning_origins must be a nonempty array of distinct repository URLs")
    for value in origins:
        valid = False
        if value and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
            try:
                url = urlsplit(value)
                if url.scheme in {"https", "http", "ssh", "git"}:
                    valid = (bool(url.hostname) and bool(url.path.strip("/"))
                             and not url.password and not url.query and not url.fragment)
                    if url.scheme in {"https", "http", "git"} and url.username:
                        valid = False
                    _ = url.port
                elif url.scheme == "file":
                    valid = (url.netloc in {"", "localhost"} and url.path.startswith("/")
                             and bool(url.path.strip("/")) and not url.query and not url.fragment)
                else:
                    # Git's ordinary SCP-style SSH URL (not a remote helper).
                    valid = bool(re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9.-]+:[^\s:]+", value))
            except ValueError:
                valid = False
        if not valid:
            raise ValueError("delivery.planning_origins contains a malformed repository URL")
    ref = raw.get("planning_ref")
    if (not isinstance(ref, str) or not ref.startswith("refs/")
            or len(ref.split("/")) < 3 or ref.endswith(".")
            or ".." in ref or "@{" in ref
            or any(not part or part.startswith(".") or part.endswith(".lock")
                   for part in ref.split("/"))
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 or c in "~^:?*[\\"
                   for c in ref)):
        raise ValueError("delivery.planning_ref must be a full, literal Git ref")
    return frozenset(origins), ref


def _selection_problem(workspace):
    """Why the canonical delivery selection is absent; None when it is selected."""
    missing = {"release", "lane", "project"} - {kind.name for kind in workspace.record_kinds}
    if missing:
        return f"record kind {', '.join(sorted(missing))} not declared"
    missing = {"has-lane", "includes-project"} - {rule["name"] for rule in workspace.relation_kinds}
    if missing:
        return f"relation {', '.join(sorted(missing))} not declared"
    resources = PACKAGE_ROOT / "templates" / "delivery"
    directory = workspace.paths.get("pipelines")
    if directory is None:
        return "no pipelines path is declared"
    path = directory / "delivery.toml"
    try:
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(workspace.root):
            return f"{path.relative_to(workspace.root).as_posix()} is missing, a symlink or outside the workspace"
        defaults, location = read_declaration(resources / "declarations.toml")
        expected = RelationshipSchema.from_declarations(
            ("release", "lane", "project"), defaults["relation_kinds"], location)
        actual = RelationshipSchema.from_workspace(workspace)
        for name, rule in expected.relation_kinds.items():
            if actual.relation_kinds.get(name) != rule:
                return f"relation {name} differs from the package's declaration"
        if (tomllib.loads(path.read_text(encoding="utf-8"))
                != tomllib.loads((resources / "delivery.toml").read_text(encoding="utf-8"))):
            return (f"{path.relative_to(workspace.root).as_posix()} differs from the "
                    "package's templates/delivery/delivery.toml")
        return None
    except (OSError, UnicodeError, ValueError) as exc:
        # The ordinary declaration/conformance checks diagnose malformed local
        # pipelines; an unrecognized selection must not activate these guards.
        return f"the delivery selection cannot be read: {exc}"


def delivery_selected(workspace):
    """Use the same canonical relations and pipeline that delivery_setup selects."""
    return _selection_problem(workspace) is None


def inactive_checks(workspace):
    """A failing check when a workspace shows delivery intent but is not selected.

    Intent is a declared release or lane kind, a has-lane or includes-project
    relation, or a pipelines/delivery.toml. The guards must never switch off
    silently, for example after a package change to the canonical pipeline.
    """
    reason = _selection_problem(workspace)
    if reason is None:
        return ()
    directory = workspace.paths.get("pipelines")
    intent = ({"release", "lane"} & {kind.name for kind in workspace.record_kinds}
              or {"has-lane", "includes-project"} & {rule["name"] for rule in workspace.relation_kinds}
              or (directory is not None and os.path.lexists(directory / "delivery.toml")))
    if not intent:
        return ()
    message = (f"delivery guards are inactive: {reason}; the package's delivery checks "
               "and transitions are not registered until the workspace selects the "
               "canonical declaration in templates/delivery")
    return (Check("delivery-guards-active", "always",
                  "Check that declared delivery selects the package's delivery guards",
                  lambda context: [message]),)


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
            # Two-sided carry evidence is a default property of the declared
            # graph: an atomic carry PR that moved only one side, or a carried
            # project still counted as the release's own active work, is a
            # defect on every pass, not only at Final.
            errors = _invariants(workspace, records, index)
            errors.extend(_carry_invariants(workspace, records, index))
            return errors
        except (OSError, UnicodeError, ValueError) as exc:
            return [str(exc)]
    return (Check("delivery-invariants", "always",
                  "Check declared current delivery membership, carry reconciliation and completion",
                  run),
            Check("delivery-qualification-policy", "always",
                  "Check authored release claim tables and named receivers",
                  lambda context: _qualification_policy_check(workspace)))


def _git(root, *args):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args], env=env, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"advertised planning source cannot be verified ({args[0]})") from exc


def _source_snapshot(workspace, source, target):
    """Read the exact advertised commit, with the local policy bytes bound.

    No fetch, checkout, ref update, or execution of the advertised adapter.
    Any local adapter is already an explicitly trusted workspace policy; the
    snapshot uses an inert placeholder, never code from the selected commit.
    """
    adapter = workspace.config.adapters
    module = adapter.module if adapter else None
    pipeline = (workspace.paths["pipelines"] / "delivery.toml").relative_to(workspace.root).as_posix()
    policy = {"otto.toml", pipeline}
    if module:
        policy.add(module)
    local_policy = {}
    for name in sorted(policy):
        path = workspace.root / name
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(workspace.root):
            raise ValueError(f"{name}: unverifiable local delivery policy")
        local_policy[name] = path.read_bytes()
    declaration = tomllib.loads(local_policy["otto.toml"].decode("utf-8"))
    origins, ref = validate_planning_trust(declaration.get("delivery"))
    origin = _git(workspace.root, "remote", "get-url", "origin").decode().strip()
    if origin not in origins:
        raise ValueError("origin does not match the configured planning repository")
    advertised = _git(workspace.root, "ls-remote", "--exit-code", "origin", ref).decode().splitlines()
    if advertised != [f"{source}\t{ref}"]:
        raise ValueError("selected source does not match the advertised planning ref")
    if _git(workspace.root, "rev-parse", "--verify", source + "^{commit}").decode().strip() != source:
        raise ValueError("advertised planning source is not the selected exact commit")
    repo = Path(_git(workspace.root, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    prefix = workspace.root.relative_to(repo).as_posix()
    prefix = "" if prefix == "." else prefix + "/"
    entries = _git(workspace.root, "ls-tree", "-r", "-z", "--full-tree", source,
                   *(["--", prefix] if prefix else []))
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
        if name in policy and content != local_policy[name]:
            raise ValueError(f"{name}: local delivery policy differs from advertised source")
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"" if name == module else content)
        copied.add(name)
    if not policy <= copied:
        raise ValueError("advertised planning source is missing the selected delivery policy")
    live = load_workspace(target, validate_registrations=False)
    if not delivery_selected(live):
        raise ValueError("advertised source does not select the canonical delivery declaration")
    return live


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


def _has_token(value, token):
    """Match a whole ID token, never part of a longer one (s1 is not s12)."""
    return (isinstance(token, str) and bool(token) and re.search(
        rf"(?<![\w.-]){re.escape(token)}(?![\w-]|\.\w)", value) is not None)


def _run_start(workspace, project, args):
    path = Path(project.source.path).with_name("inputs.md")
    # Use the same live-line masking as the generic record reader.
    live = "\n".join(live_lines(_read(workspace, path)))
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
        ("manager", _has_token(value, args.manager)),
        ("session", _has_token(value, args.session)),
    ) if not present]
    return [f"{path}: Run start does not bind {key}" for key in missing]


def _dispatch_task_readiness(workspace, project, task):
    """Snapshot readiness for a dispatch-opted workspace (TD-4 provider hook).

    Returns ``None`` when the workspace has not opted in, so the caller
    keeps its existing non-dispatch policy unchanged. For an opted-in
    workspace the return is the snapshot's own verdict: ``[]`` when the
    exact task reads READY, otherwise located errors naming the readiness
    and each finding's fix. No Progress/Depends parsing happens on this
    path, and an unavailable snapshot fails closed rather than falling
    back to the legacy row parser.
    """
    if getattr(workspace.config, "dispatch", None) is None:
        return None
    label = f"{project.ref}: task {task}"
    try:
        from .declarations import Invocation, load_rule_registry
        registry = load_rule_registry(workspace)
        reader = registry.readers.get("dispatch.snapshot")
        if reader is None:
            return [f"{label} has no registered dispatch snapshot reader"]
        invocation = Invocation("delivery-ready", workspace.root, {}, workspace=workspace)
        snapshot = reader.func(invocation).values["snapshot"]
    except Exception as exc:
        return [f"{label} dispatch snapshot unavailable: {exc}"]
    name = str(project.ref)
    segment = name.split(":", 1)[1] if ":" in name else name
    state = snapshot.tasks.get(f"task:{segment}/{task}")
    if state is None:
        return [f"{project.ref}: unknown or ambiguous task {task}"]
    if state.readiness == "READY":
        return []
    errors = [f"{label} is {state.readiness}"]
    for finding in snapshot.findings:
        if finding.task == state.task and finding.action:
            errors.append(f"{label} {finding.code}: {finding.action}")
    return errors


def _task_ready(workspace, project, task):
    errors = check_pack_shape(workspace, (project,))
    dispatched = _dispatch_task_readiness(workspace, project, task)
    if dispatched is not None:
        return errors + dispatched
    rows = _tasks(workspace, project)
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


_MERGE_IDENTITY = re.compile(
    r"[0-9a-f]{40}|proof-only|landed:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}")
_CARD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class CardEvidence:
    """One resolved MERGED, READY-PROOF or records-tick observation for a card."""

    kind: str
    plan: str
    card: str
    segment_issue: int | None = None
    comment_id: int | None = None
    url: str | None = None
    identity: str | None = None
    closed: str | None = None


def _card_id(value, label):
    if not isinstance(value, str) or not _CARD_ID.fullmatch(value):
        raise ValueError(f"{label} must be a bare plan/card id")
    return value


def _merge_identity(body, plan, card):
    """The merge marker's identity for exactly this plan and card, or None."""
    prefix = f"<!-- otto:plan:{plan}:task:{card}:merge:"
    found = []
    for line in body.splitlines():
        if line.startswith(prefix) and line.endswith(" -->"):
            identity = line[len(prefix):-len(" -->")]
            if _MERGE_IDENTITY.fullmatch(identity):
                found.append(identity)
    if len(found) > 1:
        raise ValueError(f"card {card} has duplicate MERGED markers in one board post")
    return found[0] if found else None


def _records_merge_url(progress):
    for match in LINK.finditer(progress):
        if match.group(0).startswith("[MERGED]("):
            return match.group(1)
    return None


def _ready_proof_names(body, card):
    return re.search(rf"(?m)^READY-PROOF {re.escape(card)}(?=[ \t]|$)", body) is not None


def resolve_card_evidence(reader, *, repository, root_issue, run, plan, card,
                          logical_board=None, task_rows=(), extra_types=None):
    """Resolve one card's MERGED, READY-PROOF or closure evidence.

    The search covers every issue in the plan's board chain: R1.1
    continuation successors and predecessors, plus earlier boards from lane
    or release moves linked forward with `otto-board-continuation` markers.
    A ticked task row whose Progress links a MERGED records PR is evidence
    even when no board carries a marker. Otherwise a MERGED post must name
    the card by its marker or `task:` field; exactly one such post may exist
    across the chain, and duplicates refuse. READY-PROOF posts are returned
    only when no MERGED evidence exists.

    Reads use the caller's conditional reader: the chain is resolved and
    paged once per invocation and cached per endpoint. `extra_types` is the
    workspace's board type extensions; MERGED and READY-PROOF are
    workspace-declared types.
    """
    plan = _card_id(plan, "plan")
    card = _card_id(card, "card")
    for row in task_rows:
        if (row.well_formed and row.task_id == card
                and row.progress.startswith("[x]")):
            url = _records_merge_url(row.progress)
            if url is not None:
                return CardEvidence("RECORDS", plan, card, url=url)
    observed = read_board(reader, repository=repository, root_issue=root_issue,
                          run=run, logical_board=logical_board,
                          recipient_role="manager", recipient_session=None,
                          extra_types=extra_types)
    merged, ready = [], []
    for item in observed.messages:
        message = item.message
        if message is None or message.run != run:
            continue
        if message.message_type == "MERGED":
            try:
                fields = validate_body_form(message, extra_types=extra_types) or {}
            except BoardFormatError:
                continue
            identity = _merge_identity(message.body, plan, card)
            if identity is None and fields.get("task") != card:
                continue
            merged.append(CardEvidence(
                "MERGED", plan, card, item.segment_issue, item.comment_id,
                item.url, identity, fields.get("closed")))
        elif message.message_type == "READY-PROOF":
            if _ready_proof_names(message.body, card):
                ready.append(CardEvidence(
                    "READY-PROOF", plan, card, item.segment_issue,
                    item.comment_id, item.url))
    if len(merged) > 1:
        raise ValueError(
            f"card {card} has {len(merged)} MERGED markers across the plan board chain")
    if merged:
        return merged[0]
    return ready[-1] if ready else None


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



# Generic qualification checks exact identities and the selected release's own
# authored claim table. Publication/version-source/carry policy remains local.
#
# The packaged preflight spells the bar's first column ``Gate``; the generated
# release record (``templates/delivery/release.md``) authors ``Milestone``. Both
# name the same bar, so one shared mapping reads either spelling and every
# consumer — the packaged preflight and the Final path — accepts the unchanged
# generated record instead of a hand edit. A record carrying both spellings is
# ambiguous and refused.
QUALIFICATION_HEADER = ("Gate", "Claim", "Receiver", "Requirement")
MILESTONES = ("Milestone", *QUALIFICATION_HEADER[1:])
QUALIFICATION_HEADERS = (QUALIFICATION_HEADER, MILESTONES)
IDENTITY = ("release", "gate", "source", "candidate", "tree",
            "version", "artifact", "installed")
QUALIFICATION_ARGS = IDENTITY + ("evidence_file",)


def _present(value):
    return (isinstance(value, str) and bool(value.strip())
            and value.strip().lower() not in PLACEHOLDERS)


def _sha(value, length=40):
    return isinstance(value, str) and re.fullmatch(rf"[0-9a-f]{{{length}}}", value) is not None


def _receipt(value):
    if not _present(value):
        return False
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and bool(url.hostname)
                and bool(url.path.strip("/")) and not url.username
                and not url.password and not any(c.isspace() for c in value))
    except ValueError:
        return False


def _claim_table(text, headers, *, required=True):
    tables = [rows for columns, _, rows in _tables(text) if columns in headers]
    if len(tables) > 1:
        raise ValueError("expected one release qualification claim table")
    table = tables[0] if tables else None
    # An optional reader runs over every release, including one whose bar is not
    # filled yet; a missing or still-empty table is an error only when required.
    if not table and not required:
        return {}
    if table is None:
        raise ValueError("expected one release qualification claim table")
    claims = {}
    for line, cells in table:
        if len(cells) != len(headers[0]):
            raise ValueError(f"qualification table line {line}: malformed claim")
        gate, claim, receiver, requirement = cells
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", gate)
                or not re.fullmatch(r"[a-z0-9-]+", claim)
                or not _present(receiver) or any(c.isspace() for c in receiver)
                or requirement not in {"pass", "owner-disposition"}):
            raise ValueError(f"qualification table line {line}: invalid claim or receiver")
        rows = claims.setdefault(gate, {})
        if claim in rows:
            raise ValueError(f"duplicate qualification claim {gate}/{claim}")
        rows[claim] = (receiver, requirement)
    if not claims:
        raise ValueError("qualification claim table is empty")
    return claims


def _qualification_policy(text, *, required=True):
    claims = _claim_table(text, QUALIFICATION_HEADERS, required=required)
    for gate, rows in claims.items():
        if any(rows.get(claim, ("", ""))[1] != "pass"
               for claim in ("candidate-build", "installed-package")):
            raise ValueError(f"{gate}: missing required candidate-build or installed-package claim")
    return claims


def _qualification_policy_check(workspace):
    try:
        records, _ = _graph(workspace)
        for ref, record in records.items():
            if ref.kind == "release":
                _qualification_policy(_read(workspace, record.source.path), required=False)
        return []
    except (OSError, UnicodeError, ValueError) as exc:
        return [str(exc)]


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate evidence key {key}")
        result[key] = value
    return result


def _load_qualification_evidence(path):
    # An explicit, local copy of the accountable proof receipt; never fetch
    # an arbitrary URL or echo its contents. No file or board is changed.
    with Path(path).open(encoding="utf-8") as stream:
        packet = json.load(stream, object_pairs_hook=_unique_json)
    if not isinstance(packet, dict):
        raise ValueError("qualification evidence must be an object")
    return packet


def _qualification_claims(policy, identity, packet):
    errors = []
    if packet.get("identity") != identity:
        errors.append("missing or stale qualification packet identity")
    rows = packet.get("claims")
    if not isinstance(rows, list):
        return errors + ["missing qualification claims"]
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("claim"), str):
            errors.append("malformed qualification claim")
            continue
        claim = row["claim"]
        if claim in seen:
            errors.append(f"{claim}: duplicate qualification evidence")
            continue
        seen.add(claim)
        if claim not in policy:
            errors.append(f"{claim}: not a claim for selected gate")
            continue
        receiver, requirement = policy[claim]
        label = f"{claim} (receiver {receiver})"
        if row.get("identity") != identity:
            errors.append(f"{label}: stale or missing candidate/package/planning-source evidence")
        if row.get("receiver") != receiver:
            errors.append(f"{label}: wrong or missing receiver")
        if not _receipt(row.get("receipt")) or not _present(row.get("result")):
            errors.append(f"{label}: missing durable receipt or observed result")
        verdict = row.get("verdict")
        if verdict == "pass":
            if not _present(row.get("proof")):
                errors.append(f"{label}: missing proof command, venue or review reference")
            kind, count = row.get("proof_kind"), row.get("observations")
            if (kind not in ("command", "review") or type(count) is not int or count < 1
                    or (kind == "command" and
                        (type(row.get("exit")) is not int or row["exit"] != 0))):
                errors.append(f"{label}: missing, failed or zero-result proof")
            if str(row.get("result", "")).strip().lower() in {
                    "not run", "unrun", "failed", "skipped", "blocked", "0 passed"}:
                errors.append(f"{label}: result is not a pass")
        elif verdict == "accepted-limitation" and requirement == "owner-disposition":
            if not _receipt(row.get("decision")) or not _present(row.get("remaining_scope")):
                errors.append(f"{label}: missing accepted owner decision or remaining scope")
        else:
            errors.append(f"{label}: required evidence has not passed")
        # These are observed identities from the build/install venue, not
        # inferred from the package version, a tag or the supplied identity.
        if claim == "candidate-build":
            if (row.get("built_from") != identity["candidate"]
                    or row.get("built_tree") != identity["tree"]
                    or row.get("artifact_sha256") != identity["artifact"]):
                errors.append(f"{label}: build provenance does not match the candidate artifact")
        if claim == "installed-package":
            if (row.get("installed_from_sha256") != identity["artifact"]
                    or row.get("installed_record_sha256") != identity["installed"]
                    or row.get("installed_version") != identity["version"]):
                errors.append(f"{label}: installed identity does not match the candidate artifact")
    for claim, (receiver, _) in policy.items():
        if claim not in seen:
            errors.append(f"{claim} (receiver {receiver}): missing qualification evidence")
    return errors


# The named Otto publication checker (SW R1.7). A release's publication receipt
# must cover its exact tag, commit, artifact and installed identity; a bare
# boolean confirms nothing about identity. One rule serves the archived release
# and the release transition's local publication binding, so a mismatched tag,
# artifact or installation is refused rather than accepted.
PUBLICATION_IDENTITY = ("version", "commit", "artifact", "installed")


def publication_identity_errors(expected, published):
    """How a published receipt fails the release's exact published identity."""
    if not isinstance(published, dict):
        return ["publication requires an identity, not a bare result"]
    errors = []
    version = expected.get("version")
    if not _present(version) or any(c.isspace() for c in str(version)):
        errors.append("publication requires an exact version")
    if not _sha(expected.get("commit")):
        errors.append("publication requires the exact commit")
    if published.get("commit") != expected.get("commit"):
        errors.append("publication commit does not match the release cut")
    if published.get("tag") != "v" + str(version):
        errors.append("publication tag does not match the release version")
    for name in ("artifact", "installed"):
        if published.get(name) != expected.get(name) or not _sha(published.get(name), 64):
            errors.append(f"publication {name} does not match the release candidate")
    if not _receipt(published.get("receipt")):
        errors.append("publication requires a durable receipt")
    if not _receipt(published.get("decision")):
        errors.append("publication requires an authorised decision")
    return errors


def inspect_qualification(workspace, args):
    errors = _required(args, QUALIFICATION_ARGS)
    if errors:
        return errors
    identity = {name: getattr(args, name) for name in IDENTITY}
    if (not all(_sha(identity[name]) for name in ("source", "candidate", "tree"))
            or not all(_sha(identity[name], 64) for name in ("artifact", "installed"))
            or any(c.isspace() for c in identity["version"])):
        return ["qualification requires full commit/tree and package/install SHA-256 identities"]
    try:
        with TemporaryDirectory(prefix="otto-qualification-source-") as directory:
            live = _source_snapshot(workspace, identity["source"], Path(directory))
            records, index = _graph(live)
            release = _ref(records, "release", identity["release"])
            errors = _invariants(live, records, index)
            errors.extend(_carry_invariants(live, records, index))
            if _state(records[release]) not in READY:
                errors.append("qualification requires an active or running release")
            # Freeze is refused while any allocated item of the release has no
            # carry row: authority must land before the bar is declared met,
            # and a carry only ever moves rows, never blocks opening its PR.
            uncarried = open_uncarried(live, records, index, release)
            if uncarried:
                errors.append(f"{release}: Freeze requires a carry row for "
                              + ", ".join(uncarried))
            paths = [records[release].source.path]
            lanes = index.outgoing(release, "has-lane")
            if not lanes:
                errors.append("selected release has no governing lanes")
            for lane in lanes:
                paths.append(records[lane.target].source.path)
                for edge in index.outgoing(lane.target, "includes-project"):
                    path = Path(records[edge.target].source.path)
                    paths.extend((path, path.with_name("inputs.md"), path.with_name("tasks.md")))
            errors.extend(_same_selected(workspace, live, paths))
            policy = _qualification_policy(_read(live, records[release].source.path))
            if identity["gate"] not in policy:
                return errors + ["unknown selected qualification gate"]
            packet = _load_qualification_evidence(args.evidence_file)
            candidate = identity["candidate"]
            if _git(workspace.root, "rev-parse", "--verify", candidate + "^{commit}").decode().strip() != candidate:
                errors.append("selected candidate is not the exact commit")
            if _git(workspace.root, "rev-parse", "--verify", candidate + "^{tree}").decode().strip() != identity["tree"]:
                errors.append("candidate tree does not match the selected commit")
            errors.extend(_qualification_claims(policy[identity["gate"]], identity, packet))
            if packet.get("carry"):
                errors.append("carry-forward requires an explicit local qualification policy")
            return list(dict.fromkeys(errors))
    except (OSError, UnicodeError, ValueError, SyntaxError) as exc:
        return [str(exc)]


def _arguments(names):
    def declare(parser):
        for name in names:
            parser.add_argument("--" + name.replace("_", "-"))
    return declare


def register_transitions(workspace):
    # The source graph is read from the advertised commit. Local selected
    # copies are checked for drift, never substituted as the planning source.
    # These preflights have no effects and authenticate no external approvals.
    return (
        Transition("delivery-ready", "Inspect a selected delivery task before dispatch",
                   arguments=_arguments(SELECTION + RUN_CONTEXT),
                   guards=(Guard("current-delivery", lambda w, a: inspect_current_delivery(w, a)[0]),)),
        Transition("delivery-completion", "Inspect selected lane completion prerequisites",
                   arguments=_arguments(SELECTION + ("completion_evidence",)),
                   guards=(Guard("delivery-completion", _completion),)),
        Transition("delivery-qualification", "Inspect exact candidate and release qualification evidence",
                   arguments=_arguments(QUALIFICATION_ARGS),
                   guards=(Guard("exact-qualification", inspect_qualification),)),
    )


# Selected by a software.lifecycle reader only. These observations come from
# the workspace's trusted sources, never from command arguments or board prose.
@dataclass(frozen=True)
class SoftwareBinding:
    checkout: Path
    origin: str
    task_branch: str
    target: "PromotionTarget"
    venue: str
    workflow: str
    checks: tuple[str, ...]
    reviewed_head: str | None = None


@dataclass(frozen=True)
class MergedProof:
    """One repository in the independently resolved MERGED receipt."""
    closure: str
    task: str
    attempt: str
    submission: str
    venue: str
    writer: "ConfirmedResult"
    run: "RunObservation"
    receiver: str
    claims_left: tuple[str, ...]
    base_run: "RunObservation | None" = None
    decisions: tuple[str, ...] = ()


def software_draft(snapshot, task, binding, number, observation):
    """Check a workspace's normalized draft PR read against this held attempt."""
    state = snapshot.tasks.get(task)
    target = binding.target
    if (state is None or state.lifecycle != "open" or state.holder is None
            or state.readiness != "HELD" or state.reservation is None or state.possible_writer
            or type(number) is not int or number < 1):
        raise ValueError("draft requires an exact active reservation and pull request")
    if state.proof is not None:
        rows = [r for r in state.proof.data["repositories"] if r["repository"].lower() == target.repository]
        if len(rows) != 1 or (rows[0]["branch"], rows[0]["head"]) != (binding.task_branch, target.head):
            raise ValueError("draft differs from the current READY-PROOF")
    elif state.reservation.data["repository"].lower() != target.repository:
        raise ValueError("draft repository is not covered by the reservation")
    expected = dict(identity=snapshot.identity, task=task, attempt=state.attempt,
                    holder=state.holder.ref, number=number, repository=target.repository,
                    head_repository=target.repository, branch=binding.task_branch,
                    head=target.head, base_branch=target.branch, base=target.expected_head,
                    state="open", draft=True)
    if (observation != expected or observation["draft"] is not True
            or type(observation["number"]) is not int):
        raise ValueError("stale or unrelated draft observation")


def _software_landing(binding, original):
    """Inspect only local, previously fetched objects in the bound repository."""
    root, target = binding.checkout, binding.target
    origin = _git(root, "remote", "get-url", "origin").decode().strip()
    if not _present(binding.origin) or origin != binding.origin:
        raise ValueError("wrong integration repository")
    ref = "refs/heads/" + target.branch
    _git(root, "check-ref-format", ref)
    tip = _git(root, "rev-parse", "--verify", ref + "^{commit}").decode().strip()
    if not _sha(tip):
        raise ValueError("missing integration branch tip")
    for ancestor, descendant in ((original.base, original.head), (original.head, target.head),
                                 (target.expected_head, target.head), (target.head, tip)):
        try:
            _git(root, "merge-base", "--is-ancestor", ancestor, descendant)
        except ValueError as exc:
            raise ValueError(f"{ancestor} is not a verified ancestor of {descendant}") from exc

    def tree(commit):
        if not _sha(commit):
            raise ValueError("missing exact reviewed commit")
        value = _git(root, "rev-parse", "--verify", commit + "^{tree}").decode().strip()
        if not _sha(value):
            raise ValueError("missing commit tree")
        return value

    if binding.reviewed_head is not None and tree(binding.reviewed_head) != tree(target.head):
        raise ValueError("integrated tree differs from the reviewed tree")
    if original.run_head != original.head:
        if (original.source_equal is not True or tuple(original.run_parents) != (original.head,)
                or tree(original.head) != tree(original.run_head)
                or _git(root, "show", "-s", "--format=%P", original.run_head).decode().split() != [original.head]):
            raise ValueError("original run is not an unchanged proof-only child")
    if target.head != original.head:
        return tuple(_git(root, "show", "-s", "--format=%P", target.head).decode().split())
    return ()


def software_run(invocation, port, binding, run, head, read_results):
    """Read the actual test IDs between two independent metadata observations.

    read_results returns the run identity observed on the result source and
    the complete inventory as (test ID, outcome) pairs, including skips.
    """
    from .dispatch_decisions import RunObservation, exact_run

    repo = binding.target.repository
    if (binding.venue not in ("local", "hosted") or not _present(binding.workflow)
            or not isinstance(run, RunObservation) or not _present(run.run) or run.run.lower() == "latest"
            or not exact_run(run, repo, head, run.run, run.attempt, binding.workflow)):
        raise ValueError("missing completed run for the selected repository, workflow and head")
    key = (invocation, repo, run.run, run.attempt)
    if port.run(*key) != run:
        raise ValueError("run metadata does not match the cited attempt")
    observed, results = read_results(binding.venue, run)
    if observed != run:
        raise ValueError("focused results belong to a different run attempt")
    outcomes = {}
    for test, outcome in results:
        if not _present(test) or test in outcomes or outcome not in ("pass", "fail"):
            raise ValueError("duplicate, skipped or unknown focused test result")
        outcomes[test] = outcome
    if (not outcomes or len(outcomes) != len(binding.checks) or set(outcomes) != set(binding.checks)
            or {k for k, v in outcomes.items() if v == "fail"} != set(run.failures)
            or not (run.green or run.red)):
        raise ValueError("incomplete or contradictory focused test results")
    if port.run(*key) != run:
        raise ValueError("run metadata changed while reading results")
    return run


def _software_ruling(session, receipt, kind, subject):
    from .declarations import DecisionEvidence
    from .dispatch_decisions import match_decision
    from .dispatch_ports import DecisionAuthorityPort, command_port

    if subject is None:
        raise ValueError(f"evidence does not support {kind}")
    authority = command_port(session.ports, session.invocation, "decision_authority", DecisionAuthorityPort)
    result = match_decision(kind, subject, receipt.decisions, invocation=session.invocation,
                            snapshot=session.snapshot, manifest=session.ports.manifest, authority=authority)
    if not isinstance(result, DecisionEvidence) or not result.found:
        return Decision(kind, f"missing exact {kind} ruling", receipt.closure,
                        deciding_role="orchestrator", step="record the scoped decision for this run")
    return None


def _software_transfer(session, receipt, original, decisions, holder):
    """Whether TD's recorded holder chain authorises adopting an earlier proof.

    Reuses the same holder-chain decision TD's task-accept applies, so no
    second transfer rule sits beside it. A proof event from the current
    attempt is not an adoption and is never admitted here.
    """
    from .dispatch_commands import holder_chain
    from .dispatch_ports import DecisionAuthorityPort, command_port

    # A done task drops `state.attempt`; the closed attempt lives on the
    # reservation, so resolve the current attempt the same way `holder_chain`
    # does. A proof event from that attempt is not an adoption.
    current_attempt = session.state.attempt
    if current_attempt is None and session.state.reservation is not None:
        current_attempt = session.state.reservation.attempt
    if original.attempt == current_attempt:
        return False
    try:
        authority = command_port(session.ports, session.invocation,
                                 "decision_authority", DecisionAuthorityPort)
    except ValueError:
        return False
    return holder_chain(session, receipt, original, authority, decisions, holder)


def _software_repository(session, port, merged, proof, binding, receipt, read_results):
    from .dispatch_commands import proof_receipt, repository_gate
    from .dispatch_decisions import exact_run, forward_subject, no_new_failures_subject
    from .effects import software_run_citation

    target = binding.target
    repo = target.repository
    row = next(r for r in proof.data["repositories"] if r["repository"].lower() == repo)
    original, event = proof_receipt(session, port, row)
    adopted = event.ref != proof.ref
    if ((adopted and not _software_transfer(session, original, event, receipt.decisions, proof.actor))
            or original.branch != binding.task_branch
            or not _present(original.reference) or not _present(original.run) or original.run.lower() == "latest"
            or original.workflow != binding.workflow or original.branch == target.branch):
        raise ValueError("READY-PROOF differs from the bound submission")
    submitted = port.run(session.invocation, repo, original.run, original.run_attempt)
    if (type(original.run_attempt) is not int
            or not exact_run(submitted, repo, original.run_head, original.run, original.run_attempt, original.workflow)
            or submitted.conclusion != row["conclusion"] or not (submitted.green or submitted.red)):
        raise ValueError("missing original READY-PROOF run or changed conclusion")
    if (not isinstance(receipt, MergedProof) or receipt.closure != session.state.terminal_evidence
            or receipt.task != session.task or receipt.attempt != merged.attempt
            or receipt.submission != original.reference or receipt.venue != binding.venue
            or receipt.claims_left != proof.data["claims_left"] or not _present(receipt.receiver)):
        raise ValueError("MERGED receipt does not cover this attempt, venue, submission and claims")
    if receipt.run is not None and (receipt.run.run, receipt.run.attempt) == (original.run, original.run_attempt):
        raise ValueError("submission alone does not establish integrated proof")
    parents = _software_landing(binding, original)
    run = software_run(session.invocation, port, binding, receipt.run, target.head, read_results)
    findings = []
    if target.head != original.head:
        subject = forward_subject(session.task, repository_gate("proof-binding", repo), merged.attempt,
                                  repo, run, target.expected_head, original.head, parents, original.reference)
        findings.append(_software_ruling(session, receipt, "forward-proof", subject))
    if run.red:
        base = software_run(session.invocation, port, binding, receipt.base_run,
                            target.expected_head, read_results)
        subject = no_new_failures_subject(session.task, repository_gate("proof-result", repo),
                                          merged.attempt, run, base)
        findings.append(_software_ruling(session, receipt, "no-new-failures", subject))
    citation = software_run_citation(target, merged, receipt, original)
    return citation, [item for item in findings if item]


def _software_events(session, bindings):
    state = session.state
    if (state is None or state.lifecycle != "done" or state.reservation is None or state.card is None
            or not _present(state.terminal_evidence)):
        raise ValueError("missing accepted TD closure and reservation")
    events = [e for e in session.snapshot.events
              if e.task == state.task and e.attempt == state.reservation.attempt]
    terminals = [e for e in events if e.kind == "merged"]
    proofs = [e for e in events if e.kind == "proof"]
    if len(terminals) != 1 or not proofs or proofs[-1].ref not in terminals[0].causes:
        raise ValueError("MERGED must cite the current typed READY-PROOF")
    merged, proof = terminals[0], proofs[-1]
    boards = {e.ref.logical_board for e in (state.reservation, proof, merged)}
    if (not all(session.snapshot.coverage[b].complete for b in boards)
            or any(f.blocking and (f.task == state.task or f.task is None and f.board in boards)
                   for f in session.snapshot.findings)):
        raise ValueError("incomplete or disputed dispatch evidence")
    if (merged.data["verified_closure_receipt"] != state.terminal_evidence
            or proof.actor.ref != merged.subject):
        raise ValueError("unrelated MERGED and READY-PROOF events")
    targets = {b.target.repository: b.target for b in bindings}
    primary = state.reservation.data["repository"].lower()
    members = merged.data.get("repositories")
    if (len(targets) != len(bindings) or primary not in targets
            or targets[primary].head != merged.data["head"]
            or sorted(r["repository"].lower() for r in proof.data["repositories"]) != sorted(targets)):
        raise ValueError("incomplete or unrelated repository set")
    if members is None:
        if len(targets) != 1:
            raise ValueError("multi-repository MERGED needs every integration target")
    elif (len(members) != len(targets)
          or {r["repository"].lower(): (r["branch"], r["head"]) for r in members}
          != {repo: (t.branch, t.head) for repo, t in targets.items()}):
        raise ValueError("MERGED repositories differ from the selected integration targets")
    return merged, proof


def software_close_state(session, lifecycle, bindings, read_receipt, read_results):
    """Enrich SW-2's StateRead with the existing task-close invocation and TD snapshot.

    The workspace binds the review disposition, source and actor as usual.
    It resolves immutable receipt references by (closure, repository). TD
    remains the authority for holder history and terminal closure. Only the
    selected task-close declaration can project the resulting Progress.
    """
    from .declarations import StateRead

    findings = list(lifecycle.findings)
    source = "templates/dispatch/task-close.toml#integrated-proof"
    values = dict(lifecycle.values)
    try:
        invocation = session.invocation
        args = invocation.arguments
        task_ref = f"task:{args['project']}/{args['task']}"
        # SW-2 takes project and row separately. TD consumes their canonical TaskRef.
        session = replace(session, invocation=replace(invocation, arguments={**args, "task": task_ref}))
        merged, proof = _software_events(session, bindings)
        state = session.state
        handle = values["evidence"]
        fields = dict(handle.record.fields)
        identity = {"project": args["project"], "task": args["task"], "closure": state.terminal_evidence,
                    "attempt": merged.attempt, "landing": merged.data["head"], "proof-head": merged.data["head"]}
        if (str(handle.ref) != session.project or handle.record.ref != handle.ref
                or any(fields.get(k, v) != v for k, v in identity.items())):
            raise ValueError("lifecycle evidence conflicts with the accepted task or landing")
        if not _present(fields.get("reason")) or fields["reason"].strip().lower() == "not recorded":
            raise ValueError("missing recorded review disposition")
        port = session.ports.read_proofs(session.invocation)
        citations = []
        for binding in bindings:
            repo = binding.target.repository
            try:
                if values["required_review"] == "ACCEPT" and not binding.reviewed_head:
                    raise ValueError("missing exact reviewed head")
                receipt = read_receipt(state.terminal_evidence, repo)
                citation, issues = _software_repository(session, port, merged, proof, binding, receipt, read_results)
                citations.append(citation)
                findings.extend(issues)
            except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
                findings.append(Gate("software-proof", f"{repo} {exc}", source,
                                     step="supply exact integration and focused results"))
        if not findings:
            remaining = ", ".join(proof.data["claims_left"]) or "none"
            progress = (f"[x] [MERGED]({state.terminal_evidence}) {fields['review']} — {fields['reason']} "
                        + " • ".join(citations) + f" • remaining claims {remaining}")
            fields.update(identity)
            fields.update({"progress": progress, "focused-proof": " • ".join(citations),
                           "remaining-claims": remaining})
            values.update(task=state, merged=merged,
                          evidence=replace(handle, record=replace(handle.record, fields=fields)))
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        findings.append(Gate("software-closure", str(exc), source,
                             step="resolve the accepted task and its original READY-PROOF"))
    return StateRead(values, tuple(findings))


# Software release selection. The operational delivery status and the record's
# Draft/Final lifecycle are separate, as are finality and actual publication.
CARRY = ("Item", "From", "To", "Decision", "Evidence", "Remaining",
         "Continuation", "Reviews used", "Received")


def _final_paths(workspace, base):
    """Enumerate the base's release sources even after deletion or a glob change."""
    from .checks import GrandfatherBoundary
    from .config import WorkspaceReader
    from .records import _header_fields, _title
    from .core.documents import matches as _matches
    from .templates import _base_commit

    root = workspace.root
    commit = _base_commit(root, base)
    # Read only data from history. Never import the base workspace's adapter.
    raw = tomllib.loads(_git(root, "cat-file", "blob", f"{commit}:./otto.toml").decode())
    validator = WorkspaceReader(root, raw, workspace.source_map)
    data = validator.compact_kinds(raw)
    kinds = validator.records(data.get("record_kinds", []))
    kind = next((k for k in kinds if k.name == "release"), None)
    if kind is None:
        return set()
    if kind.reader != "headers":
        raise ValueError("software releases require declared Markdown headers")
    directory = Path(data["paths"][kind.root])
    finals = {}
    for entry in _git(root, "ls-tree", "-r", "-z", commit, "--", ".").split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        path = Path(name.decode())
        if not path.is_relative_to(directory):
            continue
        relative = path.relative_to(directory).as_posix()
        if not any(_matches(relative, pattern) for pattern in kind.files):
            continue
        mode, _, oid = meta.split()
        if mode not in (b"100644", b"100755"):
            raise ValueError(f"{path}: expected a regular base release")
        content = _git(root, "cat-file", "blob", oid.decode())
        live = live_lines(content.decode())
        _, title = _title(live, 0, str(path))
        fields = {}
        _header_fields(live, title, str(path), fields, {})
        if fields.get("Record state") == "Final":
            finals[str(path)] = sha256(content).hexdigest()
    boundary = GrandfatherBoundary(root, finals)
    for path in sorted(finals):
        if boundary.requires_check(path) or path not in workspace.sources["release"]:
            raise ValueError(f"{path}: restore the immutable Final record at its original path")
    return set(finals)


def _carry_rows(workspace, records, index):
    """Join both directions on the original identity, without moving any work."""
    from .dispatch_types import canonical_task
    from .tables import select_table

    sends, receives = {}, {}
    for ref, record in records.items():
        if ref.kind != "release" or "Record state" not in record.fields:
            continue
        table = select_table(_read(workspace, record.source.path), owner=record,
                             table="carry", heading="Carried work", header=CARRY)
        for row in table.rows:
            cells = row.cells
            item, source, target = (cells[key] for key in CARRY[:3])
            if not all(_present(value) for value in cells.values()):
                raise ValueError(f"{row.source}: incomplete carry evidence for {item}")
            sender = _ref(records, "release", source)
            receiver = None if target == "backlog" else _ref(records, "release", target)
            if sender == receiver or ref not in (sender, receiver):
                raise ValueError(f"{row.source}: invalid carry direction for {item}")
            if item.startswith("task:"):
                project_id, task = canonical_task(item)[5:].split("/")
                project = _ref(records, "project", "project:" + project_id)
                if sum(r.task_id == task and r.well_formed
                       for r in _tasks(workspace, records[project])) != 1:
                    raise ValueError(f"{row.source}: expected one canonical {item}")
            else:
                project = _ref(records, "project", item)
            # The atomic carry PR either side may be the one holding the
            # allocation: a not-yet-retargeted sending lane still lists it,
            # while a landed retarget lists it on the receiver. Both are the
            # same carry; only a *neither*-side allocation is unallocated.
            holders = (sender,) if receiver is None else (sender, receiver)
            if not any(edge.target == project
                       for holder in holders
                       for lane in index.outgoing(holder, "has-lane")
                       for edge in index.outgoing(lane.target, "includes-project")):
                raise ValueError(f"{sender}: unallocated carry {item}")
            rows = sends if ref == sender else receives
            key = sender, item
            if key in rows:
                raise ValueError(f"{ref}: duplicate carry for {item} from {sender}")
            rows[key] = cells
    for key in sorted(sends.keys() | receives.keys()):
        outgoing, incoming = sends.get(key), receives.get(key)
        if outgoing is not None and outgoing["To"] == "backlog" and incoming is None:
            continue
        if outgoing != incoming:
            raise ValueError(f"{key[0]}: reconcile outgoing and incoming carry for {key[1]}")
    return sends


def _release_allocation(workspace, records, index, ref, sends, tasks):
    """Check release-scoped disposition without declaring a carried project done."""
    from .dispatch_types import TaskState, canonical_task

    allocation = {}
    for lane in index.outgoing(ref, "has-lane"):
        for edge in index.outgoing(lane.target, "includes-project"):
            project = records[edge.target]
            if str(project.ref) in allocation:
                raise ValueError(f"{ref}: multiple allocations for {project.ref}")
            rows = _tasks(workspace, project)
            if not rows or any(not row.well_formed or not row.task_id for row in rows):
                raise ValueError(f"{project.ref}: reconcile canonical task rows")
            ids = {canonical_task(f"task:{project.ref.id}/{row.task_id}") for row in rows}
            if len(ids) != len(rows):
                raise ValueError(f"{project.ref}: duplicate allocated task")
            allocation[str(project.ref)] = (str(lane.target), ids)
            whole = (ref, str(project.ref)) in sends
            carried = {item for item in ids if (ref, item) in sends}
            if whole and carried:
                raise ValueError(f"{project.ref}: overlapping project and task carry")
            for item in sorted(ids):
                state = tasks.get(item)
                if not isinstance(state, TaskState) or state.task != item:
                    raise ValueError(f"{item}: missing task custody evidence")
                if state.lifecycle == "done":
                    if not state.terminal_evidence or item in carried:
                        raise ValueError(f"{item}: reconcile terminal evidence and carry")
                elif not whole and item not in carried:
                    raise ValueError(f"{item}: missing terminal evidence or carry")
            if not (whole or carried) or _state(project) == "done":
                errors = _project_done(workspace, project)
                if errors:
                    raise ValueError(", ".join(errors))
    if not allocation:
        raise ValueError(f"{ref}: missing lane allocation")
    allocated = set(allocation)
    for _, ids in allocation.values():
        allocated.update(ids)
    for (_, item), row in sends.items():
        if row["To"] == str(ref) and item not in allocated:
            raise ValueError(f"{ref}: allocate incoming carry {item}")
    return allocation


def _release_items(workspace, records, index, ref):
    """Canonical ids the release's governing lanes hold, as one inventory.

    Each governing lane's ``includes-project`` edge contributes the project ref
    and every canonical ``task:<project>/<id>`` row that project declares. This
    is derived once from the relationship graph and pack rows, so the Freeze
    trigger and ``open_uncarried`` read the same objects rather than two prose
    paraphrases of them.
    """
    from .dispatch_types import canonical_task

    items = {}
    for lane in index.outgoing(ref, "has-lane"):
        for edge in index.outgoing(lane.target, "includes-project"):
            project = records[edge.target]
            ids = {str(project.ref)}
            for row in _tasks(workspace, project):
                if row.well_formed and row.task_id:
                    ids.add(canonical_task(f"task:{project.ref.id}/{row.task_id}"))
            items[str(lane.target)] = items.get(str(lane.target), set()) | ids
    return items


def open_uncarried(workspace, records, index, ref):
    """Canonical allocation items under ``ref`` that Freeze still owes work on.

    Returns the sorted canonical ids (``project:<id>`` and
    ``task:<project>/<id>``) the release allocates *and* has not resolved by
    either of the two terminal facts:

    - **finished** — the task row is ``[x]`` with its evidence link, or the
      whole project is ``done`` with complete rows; or
    - **carried** — the item, or the project containing it, names this release
      as ``From`` in a valid two-sided carry row.

    Everything else is *open*: work the release still owns outright. An empty
    tuple means a Freeze has nothing still owing on its own books, which is the
    condition ``inspect_qualification`` requires. Read from canonical records
    and ``tasks.md`` rows only, never from prose.
    """
    from .dispatch_types import canonical_task

    carried = set()
    for sender, item in _carry_rows(workspace, records, index):
        if sender != ref:
            continue
        carried.add(item)
        if item.startswith("task:"):
            carried.add("project:" + canonical_task(item)[5:].split("/")[0])
    open_items = set()
    for lane in index.outgoing(ref, "has-lane"):
        for edge in index.outgoing(lane.target, "includes-project"):
            project = records[edge.target]
            rows = _tasks(workspace, project)
            whole_carried = str(project.ref) in carried
            completed = all(row.progress.startswith("[x]") for row in rows) if rows else False
            if not (whole_carried or (_state(project) == "done" and completed)):
                open_items.add(str(project.ref))
            for row in rows:
                if not row.well_formed or not row.task_id:
                    continue
                item = canonical_task(f"task:{project.ref.id}/{row.task_id}")
                if not (row.progress.startswith("[x]") or whole_carried or item in carried):
                    open_items.add(item)
    return tuple(sorted(open_items))


def _carry_invariants(workspace, records, index):
    """Default-pass carry reconciliation over the declared graph.

    ``_carry_rows`` validates the two-sided evidence itself, so running it here
    makes a one-sided carry a *default* failure rather than a Final-only one,
    on every pass rather than only at Final. Two-sided means an outgoing row on
    the sending release and the matching incoming row on the receiving one: an
    atomic carry PR that moved only one side is exactly what disagrees here.

    A *whole-project* carry also retires the project from the sending release's
    active work: while the sending lane still ``includes-project``s it, the
    project is counted twice. A task-level carry leaves the project allocated —
    only that task moved — so it is not reported.
    """
    errors = []
    sends = _carry_rows(workspace, records, index)
    for ref in sorted(records, key=str):
        if ref.kind != "release":
            continue
        carried_projects = {item for sender, item in sends
                            if sender == ref and not item.startswith("task:")}
        for lane in index.outgoing(ref, "has-lane"):
            for edge in index.outgoing(lane.target, "includes-project"):
                project = records[edge.target]
                if str(project.ref) in carried_projects:
                    errors.append(f"{ref}: {project.ref} is carried, not "
                                  f"Release {ref.id}'s active work")
    return errors


def _verify_release(workspace, records, index, record, final, sends, observe):
    from .builtins import guard
    from .declarations import DecisionEvidence, StateRead

    ref, fields = record.ref, record.fields
    if _state(record) not in {"closed", "done", "released", "published"}:
        raise ValueError(f"{ref}: close the delivery run before Final")
    for field in ("Commitment", "Cut line", "Cut", "Decision", "Publication receipt"):
        if not _present(fields.get(field)):
            raise ValueError(f"{ref}: supply {field}")
    if fields.get("Release") != ref.id:
        raise ValueError(f"{ref}: reconcile the declared release identity")
    policy = _claim_table(final, QUALIFICATION_HEADERS)
    state = observe(ref)
    if not isinstance(state, StateRead) or state.findings:
        raise ValueError(f"{ref}: reconcile release evidence and authority")
    values = state.values
    decision = values.get("decision")
    if (not isinstance(decision, DecisionEvidence) or decision.found is not True
            or decision.evidence != fields["Decision"] or values.get("subject") != ref
            or values.get("purpose") != "release-final" or not _present(values.get("actor"))
            or guard("actor-allowed", values, str(ref))
            or values.get("approved_sha256") != sha256(final.encode()).hexdigest()):
        raise ValueError(f"{ref}: obtain current authorised approval on the exact Final bytes")
    allocation = _release_allocation(workspace, records, index, ref, sends, values["tasks"])
    if allocation != values.get("allocation"):
        raise ValueError(f"{ref}: reconcile the approved allocation")
    if values.get("bar") != policy:
        raise ValueError(f"{ref}: restore the agreed qualification bar")
    for gate, claims in policy.items():
        identity = values.get("identities", {}).get(gate, {})
        if (identity.get("release") != str(ref) or identity.get("gate") != gate
                or identity.get("cut") != fields["Cut"]):
            raise ValueError(f"{ref}: stale cut for {gate}")
        packet = values.get("packets", {}).get(gate, {})
        errors = _qualification_claims(claims, identity, packet)
        if errors:
            raise ValueError(f"{ref} {gate}: " + ", ".join(errors))


def _release_context(workspace, base):
    if not delivery_selected(workspace):
        raise ValueError("select the packaged delivery guards and canonical lane pipeline")
    kind = next(k for k in workspace.record_kinds if k.name == "release")
    binding = kind.field_bindings.get("Record state")
    if (kind.reader != "headers" or binding is None
            or binding.categories != {"Draft": "waiting", "Final": "done"}):
        raise ValueError("select the software release headers in templates/delivery/declarations.toml")
    finals = _final_paths(workspace, base)
    records, index = _graph(workspace)
    errors = _invariants(workspace, records, index)
    if errors:
        raise ValueError(", ".join(errors))
    sends = _carry_rows(workspace, records, index)
    return finals, records, index, sends


def software_release_checks(workspace, *, evidence):
    """Select from checks.register alongside the packaged delivery checks."""
    from .delivery import _regular_bytes

    observe = workspace.local_hook(evidence, declaration=("checks", "register"))

    def run(context):
        try:
            if not context.base or context.root.resolve() != workspace.root:
                raise ValueError("supply the workspace and trusted release base")
            finals, records, index, sends = _release_context(workspace, context.base)
            for ref, record in records.items():
                if (ref.kind == "release" and record.fields.get("Record state") == "Final"
                        and record.source.path not in finals):
                    final = _regular_bytes(workspace.root / record.source.path).decode()
                    _verify_release(workspace, records, index, record, final, sends, observe)
            return []
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            return [f"cannot verify release: {exc}"]

    return (Check("release-final", "pr", "Protect Final records and verify new decisions", run),)
