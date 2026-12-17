"""Private focused checks on delivered commits. No admission, send or acceptance effects.

The authenticated controller supplies the approved scope and fresh read_dispatch
callback. Local evidence is never a dispatch event, ProofReceipt or permission.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

from .dispatch_types import DispatchSnapshot, canonical_scope, canonical_task

SHA = re.compile("[0-9a-f]{40}")
DIGEST = re.compile("[0-9a-f]{64}")
CASE = re.compile(r"(?:[A-Za-z_]\w*\.)*test_\w+\.[A-Za-z_]\w*\.test_\w+")


@dataclass(frozen=True)
class Check:
    """Authenticated assignment and exact local candidate. Tests are individual unittest cases."""
    task: str
    holder: str
    attempt: str
    repository: str
    base: str
    branch: str
    head: str
    paths: tuple[str, ...]
    tests: tuple[str, ...]
    inputs_sha256: str
    remaining: tuple[str, ...]
    # An integration check must name an earlier task receipt and the current
    # target commit. Both target and task must be ancestors of the candidate.
    task_receipt: str | None = None
    target: str | None = None

    def __post_init__(self):
        canonical_task(self.task)
        if not (self.holder and self.attempt and self.repository and self.branch
                and SHA.fullmatch(self.head) and SHA.fullmatch(self.base) and self.base != self.head
                and DIGEST.fullmatch(self.inputs_sha256)):
            raise ValueError("need exact reservation, repository, branch, commits and inputs digest")
        if (self.task_receipt is not None or self.target is not None) and not (
                DIGEST.fullmatch(self.task_receipt or "") and SHA.fullmatch(self.target or "")):
            raise ValueError("an integration check needs both the task receipt and target commit")
        for key in ("paths", "tests", "remaining"):
            values = getattr(self, key)
            if (not isinstance(values, tuple) or not values or len(set(values)) != len(values)
                    or not all(isinstance(item, str) and item.strip() for item in values)):
                raise ValueError(f"need explicit, distinct {key}")
        if any(path.startswith("/") or {"", ".", "..", ".git"}.intersection(path.rstrip("/").split("/"))
               for path in self.paths):
            raise ValueError("expected repository-relative paths")
        if not all(CASE.fullmatch(case) for case in self.tests):
            raise ValueError("name each focused unittest case explicitly")


def _git(repo, *args):
    env = dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_ALLOW_PROTOCOL="file", GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, *args],
                            cwd=repo, env=env, capture_output=True, timeout=120)
    if result.returncode:
        raise ValueError(f"local Git {args[0]} failed, check candidate and ancestry")
    return result.stdout.decode().removesuffix("\n")


def _tree(repo, repository, head):
    origin = _git(repo, "remote", "get-url", "--all", "origin")
    if (not re.fullmatch(r"[\w.-]+/[\w.-]+", repository)
            or origin.removesuffix(".git") not in {"https://github.com/" + repository,
                                                   "git@github.com:" + repository}
            or not SHA.fullmatch(head) or _git(repo, "rev-parse", head + "^{commit}") != head):
        raise ValueError("wrong repository or commit")
    return _git(repo, "rev-parse", head + "^{tree}")


def _require_lane(owner, expected_lane):
    if (not isinstance(expected_lane, str) or not expected_lane.startswith("lane:")
            or canonical_scope(expected_lane) != owner):
        raise ValueError("operational lane does not match the authenticated assignment")


def _custody(snapshot, check, expected_lane):
    if not isinstance(snapshot, DispatchSnapshot):
        raise ValueError("need a fresh dispatch snapshot")
    owner = snapshot.scope.owner(check.task)
    _require_lane(owner, expected_lane)
    if owner not in snapshot.scope.lane_projects or check.task not in snapshot.scope.tasks_for(owner):
        raise ValueError("task is outside the operational lane")
    state = snapshot.tasks.get(check.task)
    if (not state or state.lifecycle != "open" or state.phase != "active" or state.state != "active"
            or state.readiness != "HELD"
            or not state.card or state.card.readiness_errors or state.card.progress_closed
            or state.card.gate_owner or state.card.location == "owner-computer"
            or state.card.fields.get("execution_location") == "owner-computer"
            or state.possible_writer or state.allocation_unknown_reason or state.current_stop
            or state.writer_charge != 1 or not state.reservation or not state.holder or not state.started
            or state.holder.ref != check.holder or state.attempt != check.attempt
            or any(f.blocking and f.task in (None, check.task) for f in snapshot.findings)):
        raise ValueError("need an active, unblocked original holder and attempt")
    claim = state.reservation
    starts = [event for event in snapshot.events if event.ref == state.started and event.kind == "started"
              and event.attempt == check.attempt and event.task == check.task
              and event.data.get("base") == check.base]
    if len(starts) != 1 or any(dep not in snapshot.tasks or snapshot.tasks[dep].readiness != "DONE"
                               for dep in state.card.dependencies):
        raise ValueError("unverified dispatch start or open dependency")
    coverage = snapshot.coverage.get(claim.ref.logical_board)
    admission = state.card.fields.get("admission", {})
    if (not coverage or not coverage.complete or claim.attempt != check.attempt
            or claim.data.get("holder") != check.holder or claim.data.get("base") != check.base
            or claim.data.get("repository") != check.repository
            or tuple(admission.get("repositories", (check.repository,))) != (check.repository,)
            or admission.get("bases", {check.repository: check.base}).get(check.repository) != check.base
            or admission.get("work", "build") != "build" or admission.get("project_active", True) is not True):
        raise ValueError("reservation, coverage or product base mismatch")
    return dict(workspace=snapshot.identity.workspace, run=snapshot.identity.run, lane=owner,
                source_sha=snapshot.identity.source_sha, card_digest=state.card.card_digest,
                source_digest=state.card.source_digest, reservation_sha256=claim.evidence.digest,
                board=claim.ref.logical_board, reservation=claim.event_id, started=state.started.event_id,
                start_sha256=starts[0].evidence.digest,
                task=check.task, holder=check.holder, attempt=check.attempt,
                repository=check.repository, base=check.base)


def _candidate(repo, check):
    tree = _tree(repo, check.repository, check.head)
    ref = "refs/heads/" + check.branch
    _git(repo, "check-ref-format", ref)
    if _git(repo, "rev-parse", "--verify", ref) != check.head:
        raise ValueError("local branch moved")
    base = check.target or check.base
    _git(repo, "merge-base", "--is-ancestor", check.base, base)
    _git(repo, "merge-base", "--is-ancestor", base, check.head)
    changed = _git(repo, "log", "--format=", "--diff-merges=first-parent", "--no-renames",
                   "--name-only", "-z", f"{base}..{check.head}")
    names = set(changed.rstrip("\0").split("\0"))
    if not changed or any(not any(name == path or path.endswith("/") and name.startswith(path)
                                  for path in check.paths) for name in names):
        raise ValueError("empty delivery or changed path outside approved scope")
    return tree


# Isolated invocation, one exact test ID. Check both the process status and
# unittest's actual executed case. Never store private console output.
_RUN = """
import json, sys, unittest
from pathlib import Path
sys.path[:0] = ['.', 'tests']
case = sys.argv[1]
class Observed(unittest.TestResult):
    def startTest(self, test):
        super().startTest(test)
        observed.append(test.id())
observed = []
result = Observed()
suite = unittest.defaultTestLoader.loadTestsFromName(case)
module = sys.modules.get(case.rsplit('.', 2)[0])
if not module or not Path(module.__file__).resolve().is_relative_to(Path.cwd()):
    sys.exit(1)
suite.run(result)
if (not result.wasSuccessful() or result.skipped or result.expectedFailures
        or result.testsRun != 1 or observed != [case]):
    sys.exit(1)
with open(sys.argv[2], 'x') as out:
    json.dump(observed, out)
"""


def _focused(repo, check):
    with tempfile.TemporaryDirectory(prefix="otto-focused-") as directory:
        source = Path(directory) / "source"
        _git(directory, "clone", "--no-local", "--no-checkout", "--no-tags", str(repo), str(source))
        _git(source, "remote", "remove", "origin")
        _git(source, "checkout", "--detach", check.head)
        env = dict(PATH=os.environ["PATH"], HOME=directory, CUDA_VISIBLE_DEVICES="")
        for i, case in enumerate(check.tests):
            report = Path(directory) / f"{i}.json"
            proc = subprocess.run([sys.executable, "-I", "-B", "-c", _RUN, case, str(report)],
                                  cwd=source, env=env, timeout=600, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if (proc.returncode or not report.is_file() or json.loads(report.read_bytes()) != [case]
                    or _git(source, "rev-parse", "HEAD") != check.head
                    or _git(source, "status", "--porcelain", "--ignored")):
                raise ValueError(f"missing, skipped, failing or dirty local check: {case}")


def _read(state, digest):
    if not DIGEST.fullmatch(digest):
        raise ValueError("need pinned receipt SHA-256")
    raw = (state / (digest + ".json")).read_bytes()
    receipt = json.loads(raw)
    if (sha256(raw).hexdigest() != digest or receipt.get("schema") != "otto.local-check.v1"
            or receipt.get("status") not in {"LOCAL_TESTED", "LOCAL_INSPECTED"}):
        raise ValueError("invalid or changed local receipt")
    return receipt


def _lineage(repo, state, check, custody):
    if check.task_receipt is None:
        return
    parent = _read(state, check.task_receipt)
    if (parent["custody"] != custody or parent["task_receipt"] is not None
            or parent["tree"] != _tree(repo, check.repository, parent["head"])
            or _git(repo, "rev-parse", "--verify", "refs/heads/" + parent["branch"]) != parent["head"]
            or not set(parent["remaining"]).issubset(check.remaining)):
        raise ValueError("task receipt, outstanding claims or lineage changed")
    _git(repo, "merge-base", "--is-ancestor", parent["head"], check.head)


def stage(repo, state, check: Check, *, refresh, expected_lane):
    """Run focused checks once under existing custody. Return a private receipt digest.

    Bind expected_lane from the approved assignment before reading live state.
    The caller owns authenticated, read-only snapshot refresh and supplies a
    private shared evidence directory outside the checkout. Nothing starts a
    worker, spends from a ledger or changes the shared capacity store.
    """
    return _validate(repo, state, check, lambda: _custody(refresh(), check, expected_lane), "LOCAL_TESTED")


def inspect_local(repo, state, check: Check):
    """Operator-requested local inspection. Supplied custody labels are unverified."""
    labels = dict(task=check.task, holder=check.holder, attempt=check.attempt,
                  repository=check.repository, base=check.base, custody_verified=False)
    return _validate(repo, state, check, lambda: labels, "LOCAL_INSPECTED")


def _finish(marker, **fields):
    with tempfile.NamedTemporaryFile(mode="w", dir=marker.parent, delete=False) as stream:
        json.dump(fields, stream)
    os.replace(stream.name, marker)


@contextmanager
def _attempt(state, custody, check, status):
    identity = [custody.get(k) for k in ("workspace", "run", "task", "attempt", "repository")]
    key = sha256(json.dumps([status, *identity, check.head]).encode()).hexdigest()
    marker = state / (key + ".attempt")
    try:
        # Keep the intent even on interruption. Reconciliation is explicit.
        with marker.open("x") as stream:
            json.dump(dict(status="LOCAL_CHECKING", custody=custody, head=check.head), stream)
    except FileExistsError:
        raise ValueError("existing local attempt, inspect before retry") from None
    try:
        yield marker
    except Exception as exc:
        _finish(marker, status="LOCAL_HELD", custody=custody, head=check.head,
                tests=check.tests, error=type(exc).__name__)
        raise


def _validate(repo, state, check, observe, status):
    repo, state = Path(repo).resolve(strict=True), Path(state).resolve()
    if state.is_relative_to(repo):
        raise ValueError("keep private state outside the checkout")
    custody = observe()
    tree = _candidate(repo, check)
    _lineage(repo, state, check, custody)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if state.stat().st_mode & 0o077 or (hasattr(os, "geteuid") and state.stat().st_uid != os.geteuid()):
        raise ValueError("need a private evidence directory")
    with _attempt(state, custody, check, status) as marker:
        _focused(repo, check)
        if observe() != custody or _candidate(repo, check) != tree:
            raise ValueError("custody or candidate changed during checks")
        _lineage(repo, state, check, custody)
        receipt = dict(schema="otto.local-check.v1", status=status, custody=custody,
                       head=check.head, tree=tree, branch=check.branch, paths=check.paths,
                       tests=check.tests, inputs_sha256=check.inputs_sha256, remaining=check.remaining,
                       task_receipt=check.task_receipt, target=check.target, python=sys.version,
                       platform=platform.platform(), checked_at=datetime.now(timezone.utc).isoformat())
        raw = json.dumps(receipt, sort_keys=True).encode()
        digest = sha256(raw).hexdigest()
        with (state / (digest + ".json")).open("xb") as stream:
            stream.write(raw)
        _finish(marker, status=status, receipt=digest)
        return digest


def compare(repo, state, digest, *, task, repository, head, inputs_sha256, expected_lane=None):
    """Compare local evidence for a candidate. Never authorize a promotion."""
    if not DIGEST.fullmatch(inputs_sha256):
        raise ValueError("need current inputs SHA-256")
    row = _read(Path(state), digest)
    if row["status"] == "LOCAL_TESTED":
        _require_lane(row["custody"].get("lane"), expected_lane)
    if row["custody"]["task"] != canonical_task(task) or row["custody"]["repository"] != repository:
        raise ValueError("foreign receipt")
    if _tree(repo, repository, row["head"]) != row["tree"]:
        raise ValueError("original tree mismatch")
    same_tree = _tree(repo, repository, head) == row["tree"]
    same_inputs = (row["inputs_sha256"] == inputs_sha256 and row["python"] == sys.version
                   and row["platform"] == platform.platform())
    if row["task_receipt"]:
        parent = _read(Path(state), row["task_receipt"])
        if (parent["status"] != row["status"] or parent["custody"] != row["custody"]
                or parent["task_receipt"] is not None or not set(parent["remaining"]).issubset(row["remaining"])):
            raise ValueError("invalid task receipt")
        _git(repo, "merge-base", "--is-ancestor", parent["head"], row["head"])
        _git(repo, "merge-base", "--is-ancestor", row["target"], row["head"])
    return dict(task=task, lane=row["custody"].get("lane"), checked_head=row["head"], candidate=head,
                receipt=digest, status=row["status"],
                same_tree=same_tree, same_inputs=same_inputs, exact_head=row["head"] == head,
                tests=row["tests"], remaining=row["remaining"], live_authority=False,
                assessment=("reassess" if not (same_tree and same_inputs) else
                            "same-candidate" if row["head"] == head else "verify-commit-independence"))


def main():
    parser = argparse.ArgumentParser(description="Offline inspection of an authorized local commit, without live custody")
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--inspect-local", type=Path, required=True, metavar="REQUEST_JSON")
    args = parser.parse_args()
    try:
        data = json.loads(args.inspect_local.read_bytes())
        for key in ("paths", "tests", "remaining"):
            if not isinstance(data[key], list):
                raise ValueError(f"{key} must be a list")
            data[key] = tuple(data[key])
        pin = inspect_local(args.repo, args.state_dir, Check(**data))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(receipt=pin, status="LOCAL_INSPECTED", live_authority=False)))


if __name__ == "__main__":
    main()
