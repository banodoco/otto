"""Common read-only delivery guards for workspaces selecting delivery.

The workspace's committed declaration binds planning trust. The package does
not choose an origin, release name, package publication policy or M1/M2 gate.
Otto dev retains its existing adapter until a released reader permits cutover.

P3-F1b split the module along the §2 strata.  The run, completion and
qualification reads that the generic ``engine`` surfaces (``runs``,
``transitions``, ``checks``) drive now live in :mod:`otto.transitions`, and
the vocabulary they share with the workspace layer lives in
:mod:`otto.core.delivery`.  This module keeps the machinery that is genuinely the
pack's own — software-release verification, the software-close join and the
board card-evidence reader — and re-exports the moved names so existing
importers (``otto.packs.delivery.software_lifecycle``, ``work_supply``,
``delivery``, the flat ``otto.delivery_guards`` alias and the tests) are
unchanged.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING
import re
import tomllib

from ...core.board_codec import BoardFormatError, validate_body_form
from ...core.board_reader import read_board
from ...checks import Check, LINK
from ...core.delivery import (
    CURRENT,
    HISTORY,
    PLACEHOLDERS,
    READY,
    RECEIPT_CONTEXT,
    RUN_CONTEXT,
    SELECTION,
    STATES,
    _present,
    _receipt,
    _sha,
    _state,
    validate_planning_trust,
)
from ...core.review import (  # noqa: F401 - re-exported for existing importers
    MultiRepositoryReviewRequest,
    ReviewRange,
    ReviewReport,
    ReviewRequest,
)
from ...transitions import (  # noqa: F401 - re-exported for existing importers
    IDENTITY,
    MILESTONES,
    PUBLICATION_IDENTITY,
    QUALIFICATION_ARGS,
    QUALIFICATION_HEADER,
    QUALIFICATION_HEADERS,
    _arguments,
    _claim_table,
    _committed_rows,
    _completion,
    _dispatch_task_readiness,
    _git,
    _graph,
    _has_token,
    _invariants,
    _lane_done,
    _live_scopes,
    _load_qualification_evidence,
    _project_done,
    _qualification_claims,
    _qualification_policy,
    _qualification_policy_check,
    _read,
    _receipt_references,
    _ref,
    _required,
    _run_start,
    _same_selected,
    _selection,
    _selection_problem,
    _source_snapshot,
    _task_events,
    _task_ready,
    _tasks,
    _unique_json,
    delivery_selected,
    inactive_checks,
    inspect_current_delivery,
    inspect_qualification,
    publication_identity_errors,
    register_checks,
    register_transitions,
)
from ...records import live_lines
from ...transitions import Decision, Gate

if TYPE_CHECKING:
    from ...declarations import ConfirmedResult
    from .dispatch_capacity import PromotionTarget
    from .dispatch_decisions import RunObservation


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
                          logical_board=None, task_rows=(), extra_types=None, receipt_policy=None):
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
                          extra_types=extra_types, receipt_policy=receipt_policy)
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
    from ...declarations import DecisionEvidence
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
    from ...effects import software_run_citation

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
    from ...declarations import StateRead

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
    from ...checks import GrandfatherBoundary
    from ...config import WorkspaceReader
    from ...records import _header_fields, _title
    from ...core.documents import matches as _matches
    from ...templates import _base_commit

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
    from ...tables import select_table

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
            if not any(edge.target == project for lane in index.outgoing(sender, "has-lane")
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


def _verify_release(workspace, records, index, record, final, sends, observe):
    from ...builtins import guard
    from ...declarations import DecisionEvidence, StateRead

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
