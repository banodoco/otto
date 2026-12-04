"""Otto dev's delivery policy, on the ordinary check/transition registry.

These are read-only preflight checks, not authorization or qualification.
The manager independently verifies the referenced authority, current custody,
holds, review allowance and proof receipts before dispatch or completion.
"""
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import ast
import json
import os
import re
import subprocess

from otto.checks import Check, LINK
from otto.config import load_workspace
from otto.ids import RecordRef
from otto.markdown import named_field_matches
from otto.records import load_records, _live_lines
from otto.relationships import RelationshipIndex, RelationshipSchema
from otto.templates import _tables, check_pack_shape, read_task_rows
from otto.transitions import Guard, Transition
from otto.views import View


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
                  "Check declared current delivery membership and completion", run),
            Check("delivery-qualification-policy", "always",
                  "Check the selected release claim table and named receivers",
                  lambda context: _qualification_policy_check(workspace)))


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



# RD-5: local release policy, not a second release engine. The release master
# declares the required claims; a proof owner supplies an exact, reviewed
# receipt packet separately (a commit cannot contain its own SHA).
QUALIFICATION_RELEASE = "release:workspace-delivery"
QUALIFICATION_PATH = "releases/workspace-delivery.md"
QUALIFICATION_HEADER = ("Gate", "Claim", "Receiver", "Requirement")
GATES = ("M1", "M2", "closure")
IDENTITY = ("release", "gate", "source", "candidate", "tree",
            "version", "artifact", "installed")
QUALIFICATION_ARGS = IDENTITY + ("evidence_file",)
CARRY_FIELDS = ("project", "task", "history", "progress", "scope",
                "review_used", "review_limit", "branch", "head", "remaining_scope")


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


def _qualification_policy(text):
    tables = [rows for header, _, rows in _tables(text)
              if header == QUALIFICATION_HEADER]
    if len(tables) != 1:
        raise ValueError("expected one release qualification claim table")
    claims = {gate: {} for gate in GATES}
    for line, cells in tables[0]:
        if len(cells) != len(QUALIFICATION_HEADER):
            raise ValueError(f"qualification table line {line}: malformed claim")
        gate, claim, receiver, requirement = cells
        if (gate not in claims or not re.fullmatch(r"[a-z0-9-]+", claim)
                or not _present(receiver) or any(c.isspace() for c in receiver)
                or requirement not in {"pass", "owner-disposition"}):
            raise ValueError(f"qualification table line {line}: invalid claim or receiver")
        if claim in claims[gate]:
            raise ValueError(f"duplicate qualification claim {gate}/{claim}")
        claims[gate][claim] = (receiver, requirement)
    for gate, rows in claims.items():
        # Package build and observed installation are indispensable.
        if any(rows.get(claim, ("", ""))[1] != "pass"
               for claim in ("candidate-build", "installed-package")):
            raise ValueError(f"{gate}: missing required candidate-build or installed-package claim")
    for gate, claim in (("M2", "m1-publication-and-ci4"),
                        ("closure", "m2-qualification-publication")):
        if claims[gate].get(claim, ("", ""))[1] != "pass":
            raise ValueError(f"{gate}: missing required {claim} claim")
    return claims


def _qualification_policy_check(workspace):
    try:
        records, _ = _graph(workspace)
        selected = records.get(RecordRef.parse(QUALIFICATION_RELEASE))
        if selected is not None:
            if Path(selected.source.path).as_posix() != QUALIFICATION_PATH:
                return ["workspace-delivery qualification record has unexpected canonical path"]
            _qualification_policy(_read(workspace, selected.source.path))
        return []
    except (OSError, UnicodeError, ValueError) as exc:
        return [str(exc)]


def _qualification_view(root):
    path = root / QUALIFICATION_PATH
    source = path.read_text(encoding="utf-8")
    claims = _qualification_policy(source)
    start, end = ("<!-- qualification-receivers:start -->",
                  "<!-- qualification-receivers:end -->")
    if source.count(start) != 1 or source.count(end) != 1 or source.index(start) >= source.index(end):
        raise ValueError("restore qualification-receivers markers in the release master")
    lines = ["| Gate | Mandatory passes | Pass or accepted owner disposition |",
             "| --- | --- | --- |"]
    for gate, rows in claims.items():
        mandatory = sum(requirement == "pass" for _, requirement in rows.values())
        lines.append(f"| {gate} | {mandatory} | {len(rows) - mandatory} |")
    lines += ["", "This is the required coverage, not an accepted proof result. "
              "Run the selected exact-identity qualification guard; no gate is "
              "qualified by this view, a project merge, a version or a tag alone."]
    before, remainder = source.split(start, 1)
    _, after = remainder.split(end, 1)
    return before + start + "\n" + "\n".join(lines) + "\n" + end + after


def register_views(workspace):
    # This local view applies to Otto's actual release, not to unrelated
    # fixture/backlog releases or a general mandatory release composition.
    if not (workspace.root / QUALIFICATION_PATH).is_file():
        return (), []
    return (View("delivery-qualification", ("delivery.py", QUALIFICATION_PATH),
                 QUALIFICATION_PATH, _qualification_view,
                 region="qualification-receivers"),), []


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


def _candidate_version(workspace, identity):
    candidate, tree = identity["candidate"], identity["tree"]
    actual = _git(workspace.root, "rev-parse", "--verify", candidate + "^{commit}").decode().strip()
    if actual != candidate:
        raise ValueError("selected candidate is not the exact commit")
    actual_tree = _git(workspace.root, "rev-parse", "--verify", candidate + "^{tree}").decode().strip()
    if actual_tree != tree:
        raise ValueError("candidate tree does not match the selected commit")
    source = _git(workspace.root, "show", f"{candidate}:otto/__init__.py").decode()
    parsed = ast.parse(source)
    assignments = [node.value for node in parsed.body
                   if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "__version__"
                           for target in node.targets)]
    stores = [node for node in ast.walk(parsed)
              if isinstance(node, ast.Name) and node.id == "__version__"
              and isinstance(node.ctx, (ast.Store, ast.Del))]
    if (len(stores) != 1 or len(assignments) != 1
            or not isinstance(assignments[0], ast.Constant)
            or not isinstance(assignments[0].value, str)
            or not assignments[0].value or any(c.isspace() for c in assignments[0].value)
            or assignments[0].value != identity["version"]):
        raise ValueError("package version does not match selected candidate")


def _publication_errors(claim, identity, publication):
    """Check separately attested immutable package handoffs, not authority to tag."""
    if not isinstance(publication, dict):
        return ["missing immutable publication receipt"]
    candidate, tree = publication.get("candidate"), publication.get("tree")
    version, tag = publication.get("version"), publication.get("tag")
    artifact = publication.get("artifact")
    if (not _sha(candidate) or not _sha(tree) or not _sha(artifact, 64)
            or not _present(version) or any(c.isspace() for c in version)
            or tag != "v" + version or publication.get("tag_commit") != candidate
            or not _receipt(publication.get("receipt"))
            or not _receipt(publication.get("decision"))):
        return ["missing or inconsistent exact published tag/commit/package identity"]
    if claim == "m1-publication-and-ci4":
        if (candidate == identity["candidate"] or tag == "v" + identity["version"]
                or artifact == identity["artifact"]):
            return ["M1 and M2 require distinct immutable package identities"]
    elif any(publication.get(field) != identity[field]
             for field in ("candidate", "tree", "version", "artifact")):
        return ["published M2 does not match the selected closure candidate"]
    return []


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
        if claim in {"m1-publication-and-ci4", "m2-qualification-publication"}:
            errors.extend(f"{label}: {error}" for error in
                          _publication_errors(claim, identity, row.get("publication")))
    for claim, (receiver, _) in policy.items():
        if claim not in seen:
            errors.append(f"{claim} (receiver {receiver}): missing qualification evidence")
    return errors


def _carry_errors(item, row):
    """Compare the two accountable preservation observations, without writing.

    History is the digest of the archived prior evidence/decisions/holds;
    progress and scope are also bound to the current canonical task row.
    The actual proof owner verifies those observations and the owner ruling.
    """
    if not isinstance(item, dict):
        return ["malformed carry-forward receipt"]
    before, after = item.get("before"), item.get("after")
    if not isinstance(before, dict) or not isinstance(after, dict):
        return ["carry-forward requires before and after task observations"]
    errors = []
    for field in CARRY_FIELDS:
        if field not in before or field not in after or before[field] != after[field]:
            errors.append(f"carry-forward changed or omitted {field}")
    if not _sha(after.get("history"), 64) or not _sha(after.get("head")):
        errors.append("carry-forward requires exact history digest and branch head")
    for field in ("project", "task", "branch", "remaining_scope", "owner"):
        if not _present(after.get(field)):
            errors.append(f"carry-forward missing {field}")
    branch = after.get("branch")
    if _present(branch) and (branch.startswith("-") or branch.startswith("refs/")
                             or any(c.isspace() for c in branch)):
        errors.append("carry-forward requires a branch name")
    used, limit = after.get("review_used"), after.get("review_limit")
    if (type(used) is not int or type(limit) is not int or not 0 <= used <= limit):
        errors.append("carry-forward requires the consumed and allowed review counts")
    if not _present(before.get("owner")) or item.get("receiving_owner") != after.get("owner"):
        errors.append("carry-forward missing current or receiving owner")
    if not _present(item.get("receiving_release")):
        errors.append("carry-forward missing receiving release or backlog disposition")
    if not _receipt(item.get("decision")) or not _receipt(item.get("handoff")):
        errors.append("carry-forward requires owner disposition and acknowledged custody receipt")
    if row is None:
        errors.append("carry-forward does not identify a current open canonical task")
    elif (after.get("task") != row.task_id or after.get("progress") != row.progress
          or after.get("scope") != row.scope):
        errors.append("carry-forward does not preserve the canonical task progress and scope")
    return errors


def _closure_carries(workspace, live, records, index, release, packet):
    errors, open_rows = [], {}
    projects = {edge.target for lane in index.outgoing(release, "has-lane")
                for edge in index.outgoing(lane.target, "includes-project")}
    for project in sorted(projects):
        record = records[project]
        rows = _tasks(live, record)
        errors.extend(check_pack_shape(live, (record,)))
        if not rows:
            errors.append(f"{project}: closure has no task evidence")
        if _state(record) != "done" and not any(row.progress.startswith("[ ]") for row in rows):
            errors.append(f"{project}: project completion not recorded")
        for row in rows:
            if not row.well_formed or not row.task_id:
                errors.append(f"{project}: malformed task at line {row.line}")
            elif row.progress.startswith("[ ]"):
                open_rows[(str(project), row.task_id)] = row
            elif not row.progress.startswith("[x]"):
                errors.append(f"{project}/{row.task_id}: invalid completion state")
    carries = packet.get("carry")
    if not isinstance(carries, list):
        return errors + ["closure requires explicit carry-forward inventory (possibly empty)"]
    seen = set()
    for item in carries:
        if not isinstance(item, dict) or not isinstance(item.get("after"), dict):
            errors.append("malformed carry-forward receipt")
            continue
        after = item["after"]
        key = (after.get("project"), after.get("task"))
        if not all(isinstance(part, str) for part in key):
            errors.append("carry-forward missing canonical project/task identity")
            continue
        if key in seen:
            errors.append(f"{key[0]}/{key[1]}: duplicate carry-forward")
            continue
        seen.add(key)
        carry_errors = _carry_errors(item, open_rows.get(key))
        errors.extend(f"{key[0]}/{key[1]}: {error}" for error in carry_errors)
        if not carry_errors:
            branch_ref = "refs/heads/" + after["branch"]
            try:
                _git(workspace.root, "check-ref-format", branch_ref)
                advertised = _git(workspace.root, "ls-remote", "--exit-code", "origin",
                                  branch_ref).decode().splitlines()
                if advertised != [f"{after['head']}\t{branch_ref}"]:
                    raise ValueError("continuation branch no longer has the exact carried head")
            except (OSError, UnicodeError, ValueError) as exc:
                errors.append(f"{key[0]}/{key[1]}: {exc}")
        receiving = item.get("receiving_release")
        if receiving != "backlog":
            try:
                if not isinstance(receiving, str):
                    raise ValueError("missing receiving release")
                target = _ref(records, "release", receiving)
                if target == release or _state(records[target]) not in CURRENT | {"queued", "draft"}:
                    raise ValueError("receiving release is not a distinct continuing release")
            except (TypeError, ValueError):
                errors.append(f"{key[0]}/{key[1]}: unknown or invalid receiving release")
    for project, task in sorted(open_rows.keys() - seen):
        errors.append(f"{project}/{task}: open task lacks authorized carry-forward")
    return errors


def inspect_qualification(workspace, args):
    """Read-only preflight of independently observed evidence and local policy.

    It verifies identities/coverage, not authenticity of human approvals or
    the truth of arbitrary receipt URLs. The release lead must verify both.
    """
    errors = _required(args, QUALIFICATION_ARGS)
    if errors:
        return errors
    identity = {name: getattr(args, name) for name in IDENTITY}
    if identity["release"] != QUALIFICATION_RELEASE or identity["gate"] not in GATES:
        return ["unknown selected local release or qualification gate"]
    if (not all(_sha(identity[name]) for name in ("source", "candidate", "tree"))
            or not all(_sha(identity[name], 64) for name in ("artifact", "installed"))):
        return ["qualification requires full commit/tree and package/install SHA-256 identities"]
    try:
        packet = _load_qualification_evidence(args.evidence_file)
        _candidate_version(workspace, identity)
        with TemporaryDirectory(prefix="otto-qualification-source-") as directory:
            live = _source_snapshot(workspace, identity["source"], Path(directory))
            records, index = _graph(live)
            release = _ref(records, "release", identity["release"])
            errors = _invariants(live, records, index)
            if _state(records[release]) not in READY:
                errors.append("qualification requires an active or running release")
            if Path(records[release].source.path).as_posix() != QUALIFICATION_PATH:
                errors.append("selected release has unexpected canonical qualification path")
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
            errors.extend(_qualification_claims(policy[identity["gate"]], identity, packet))
            if identity["gate"] == "closure":
                errors.extend(_closure_carries(workspace, live, records, index, release, packet))
            elif packet.get("carry"):
                errors.append("carry-forward is evaluated at organizational closure, not package qualification")
            return list(dict.fromkeys(errors))
    except (OSError, UnicodeError, ValueError, SyntaxError) as exc:
        return [str(exc)]


def _arguments(names):
    def declare(parser):
        for name in names:
            parser.add_argument("--" + name.replace("_", "-"))
    return declare


def register_transitions(workspace):
    # No effects: a preflight cannot dispatch, publish, adopt, transfer custody
    # or close a release, and does not authenticate external evidence.
    return (
        Transition("delivery-ready", "Inspect a selected delivery task before dispatch",
                   arguments=_arguments(SELECTION + RUN_CONTEXT),
                   guards=(Guard.from_check("relationship-validity"),
                           Guard("current-delivery", lambda w, a: inspect_current_delivery(w, a)[0]))),
        Transition("delivery-completion", "Inspect selected lane completion prerequisites",
                   arguments=_arguments(SELECTION + ("completion_evidence",)),
                   guards=(Guard.from_check("relationship-validity"),
                           Guard("delivery-completion", _completion))),
        Transition("delivery-qualification", "Inspect exact candidate and release qualification evidence",
                   arguments=_arguments(QUALIFICATION_ARGS),
                   guards=(Guard.from_check("relationship-validity"),
                           Guard.from_check("delivery-qualification-policy"),
                           Guard("exact-qualification", inspect_qualification))),
    )
