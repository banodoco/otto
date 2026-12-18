"""Local Otto development adapter for the existing three dispatcher sessions."""
import argparse
from dataclasses import asdict, replace
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tomllib
import sys

HERE = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    if sys.version_info < (3, 11):
        sys.exit("Use an absolute Python 3.11+ interpreter in the dispatcher shell")
    sys.path[:0] = [str(HERE / "lib"), str(HERE)]

from otto.dispatch_reserved import HandoffIndex, Reservation, ReservedDispatch
from otto.dispatch_execution import has_inbox, inspect_execution, occupied, release_execution
from otto.dispatch_workers import Permit, dispatch_pass, inspect_handoffs, run_cli
from otto import dispatch_workspace
from otto.dispatch_workspace import WorkspaceError, _git
from otto.templates import read_task_rows
from scripts import otto_dev_trial as trial
from scripts.dispatcher_guard import guard
from scripts.lane_checkpoint import LANES
from scripts.otto_dev_eligibility import check_preparation_paths, eligible, preparation_packs
from scripts.otto_dev_grant import verify_grant, _comment, _ORCHESTRATORS
from scripts.otto_dev_routes import author_command, author_environment, commit_reply
from scripts.otto_dev_status import observe, _SCOPES

RUN = "otto-organisations-2026-12"
REPO = "banodoco/otto"
TEST = """import sys, unittest
sys.path[:0] = ['tests', '.']
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
r = unittest.TextTestRunner().run(suite)
sys.exit(0 if r.testsRun > len(r.skipped) and r.wasSuccessful() else 1)
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def repair_branch(p):
    """A superseded red attempt's preserved head; a repair GO may base on it."""
    return f"repair/{p['project']}/{p['row']}"


def packet(raw, role):
    p = json.loads(raw)
    require(set(p) - {"trial"} == {"project", "row", "route", "branch", "base", "paths", "tests", "prompt"}
            and p["project"] in LANES[role][1]
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", p["row"])
            and p["row"] not in ("R", "RS1") and p["route"] in ("N", "X", "S")
            and p["branch"] in ("main", "project/" + p["project"], repair_branch(p))
            and re.fullmatch("[a-f0-9]{40}", p["base"])
            and isinstance(p["prompt"], str) and p["prompt"].strip(), "invalid packet")
    for field, regex in (("paths", r"[\w./-]+"), ("tests", r"(?:\w+\.)*test_\w+(?:\.\w+)*")):
        items = p[field]
        require(isinstance(items, list) and items and len(set(items)) == len(items)
                and all(re.fullmatch(regex, s) and not {"", ".", "..", ".git"}.intersection(
                    s.lower().split("/")) for s in items), "invalid " + field)
    check_preparation_paths(p["project"], p["row"], p["paths"])
    trial.validate(p)
    return p, sha256(raw).hexdigest()


def read_comment(number):
    require(type(number) is int and number > 0, "missing receipt ID")
    row = json.loads(subprocess.check_output(
        ["gh", "api", "--hostname", "github.com", f"repos/{REPO}/issues/comments/{number}"],
        text=True, timeout=25))
    require(row["id"] == number, "comment ID mismatch")
    return row


def remote_refs(coord, base, task_branch):
    require(_git(coord, "remote", "get-url", "origin") == f"https://github.com/{REPO}.git"
            and not _git(coord, "status", "--porcelain"), "wrong or dirty coordinator")
    refs = subprocess.check_output(
        ["git", "ls-remote", "--heads", "origin", "refs/heads/main", "refs/heads/" + base,
         "refs/heads/" + task_branch], cwd=coord, text=True, timeout=30)
    return {k.removeprefix("refs/heads/"): v for v, k in map(str.split, refs.splitlines())}


def _shapes_proof_inputs(text):
    """Only the DS-12 split is independent of an already launched TM-2."""
    rows = read_task_rows(text)
    require(rows and all(r.well_formed for r in rows)
            and len({r.task_id for r in rows}) == len(rows), "invalid Shapes pack")
    ids = {r.task_id for r in rows}
    require({"DS-8", "R", "DS-12"} <= ids, "missing Shapes inputs")
    ignore = {r.line for r in rows if r.task_id in {"DS-12", "DS-12a"}}
    # The task index gained a suffix when the starter became its own card.
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("**Task ids:**") and line.endswith(" and DS-12a."):
            lines[i] = line.removesuffix(" and DS-12a.") + "."
    return [line for n, line in enumerate(lines, 1) if n not in ignore]


def check_test_names(source, base, tests, paths):
    """Each packet test must import under TEST's sys.path at the author's base or
    from a file the packet lets the author add, so a misnamed module is refused
    before an author is spent (#134/7700243125)."""
    files = set(_git(source, "ls-tree", "-r", "--name-only", base).splitlines()) | set(paths)
    for name in tests:
        parts = name.split(".")
        modules = {root + "/".join(parts[:k]) + ".py"
                   for k in range(1, len(parts) + 1) for root in ("tests/", "")}
        if modules & files:
            continue
        hints = sorted(f[len("tests/"):-len(".py")].replace("/", ".") for f in files
                       if f.startswith("tests/") and f.endswith("/" + parts[0] + ".py"))
        raise ValueError(f"test {name} does not import from tests/ or the root"
                         + (f"; did you mean {hints[0]}" if hints else ""))


def moved_disjointly(coord, p, tip):
    """A started author may finish after a parallel card on the same project
    branch has landed (#135/7727839537). Its proof stands when the branch only
    moved forward from the packet base and touched none of the packet's paths;
    the head then integrates by merge. Admission still needs tip == base."""
    if subprocess.run(["git", "merge-base", "--is-ancestor", p["base"], tip],
                      cwd=coord, capture_output=True).returncode:
        return False
    return not _git(coord, "diff", "--name-only", p["base"], tip, "--", *p["paths"])


def current(coord, p, task_branch, *, started=False):
    base = p["branch"]
    tips = remote_refs(coord, base, task_branch)
    if "trial" in p:
        require(tips.get("main") == _git(coord, "rev-parse", "HEAD") ==
                _git(coord, "rev-parse", "origin/main") and task_branch not in tips,
                "stale Otto coordinator or conflicting branch")
        trial.verify_decision(read_comment(trial.TRIAL["owner"]))
        source, tip = trial.verify_source(coord, p, task_branch, started=started)
    else:
        source, tip = coord, tips.get(base)
        require(tips.get("main") == _git(coord, "rev-parse", "HEAD") ==
                _git(coord, "rev-parse", "origin/main") and tip ==
                _git(coord, "rev-parse", "refs/remotes/origin/" + base)
                and (tip == p["base"] or started and moved_disjointly(coord, p, tip))
                and task_branch not in tips, "stale coordinator, moving base or existing task branch")
    packs = [f"dev/projects/{name}/tasks.md" for name in preparation_packs(p["project"], p["row"])]
    if packs:
        changed = _git(coord, "diff", "--name-only", "HEAD", p["base"], "--", *packs)
        if changed:
            # Admission still needs full equality. Proof retains the original
            # branch, packet and gate rows. eligible() rechecks live dependencies.
            require(started and p["row"] == "TM-2" and changed == packs[1]
                    and _shapes_proof_inputs(_git(coord, "show", "HEAD:" + changed))
                    == _shapes_proof_inputs(_git(coord, "show", p["base"] + ":" + changed)),
                    "stale preparation task packs on author base")
    for path in p["paths"]:
        require(_git(source, "ls-tree", p["base"], "--", path).split(" ", 1)[0]
                in ("", "100644", "100755"), "expected exact ordinary file paths")
    return tip


def task_closed(coord, role, task, p):
    """Templates cards integrate and tick on their project branch before main
    (#133/7679140637), so they settle on that tick. Others settle on main."""
    open_tasks = observe(coord, role)["open_tasks"]
    if p["project"] not in _OVERRIDABLE:
        return task not in open_tasks
    from scripts.otto_dev_eligibility import _cards
    card = _cards(coord, p["project"]).get(p["row"])
    return task not in open_tasks or bool(card and card.progress_closed)


def task_open(coord, task, p, status):
    """A Templates card's row lives on its project branch until its slice lands
    on main (#133/7679140637), so it is open while unticked there
    (#134/7689550979). Other cards are open on main."""
    if task in status["open_tasks"]:
        return True
    if p["project"] not in _OVERRIDABLE:
        return False
    from scripts.otto_dev_eligibility import _cards
    card = _cards(coord, p["project"]).get(p["row"])
    return card is not None and not card.progress_closed


def integration_branch(p):
    """Where a proved head lands. A repair branch only preserves the red head:
    its candidate integrates where the card's own work does. Every project's
    work integrates on project/<project> and reaches main only with its slice,
    so repairs land there (#174/7707995310, #174/7718810297)."""
    if p["branch"] != repair_branch(p):
        return p["branch"]
    return "project/" + p["project"]


def landed_on_branch(coord, p, head, body):
    """The proved head must be on the base branch. A Templates card whose author
    work was re-recorded on its project branch may instead name that commit in
    its RELEASE as "Landed <sha>": it must be on the branch, be the recorded
    author work for this card, and the card must be ticked there."""
    branch = "origin/" + integration_branch(p)
    try:
        _git(coord, "merge-base", "--is-ancestor", head, branch)
        return
    except WorkspaceError:
        if p["branch"] == repair_branch(p):
            # A slice may already have carried the repair to main.
            try:
                _git(coord, "merge-base", "--is-ancestor", head, "origin/main")
                return
            except WorkspaceError:
                pass
        if p["project"] not in _OVERRIDABLE:
            raise
    landed = [l.split()[1] for l in body.splitlines()
              if re.fullmatch(r"Landed [0-9a-f]{40}", l.strip())]
    require(len(landed) == 1, "proved head is not on the project branch")
    _git(coord, "merge-base", "--is-ancestor", landed[0], branch)
    subject = _git(coord, "log", "-1", "--format=%s", landed[0])
    require(subject == f"Record author work for task:{p['project']}/{p['row']}",
            "landed commit is not this card's author work")
    from scripts.otto_dev_eligibility import _cards
    card = _cards(coord, p["project"]).get(p["row"])
    require(card is not None and card.progress_closed, "card not ticked on the project branch")


def supersede(job, agent, args, coord, board, reserve, digest, p):
    """Close an exited author's red attempt whose exact head is preserved on
    repair/<project>/<row>, so a repair attempt can start from it under a new GO
    (#177/7682854624). The task stays open; nothing is accepted or merged."""
    stop, release = release_pair(job, args, board, reserve, digest)
    preserved = repair_branch(p)

    def attempt_head(row):
        # A launch refused after the author committed leaves an active row with
        # no recorded head (#134/7717002647). Its candidate is the clone's task
        # branch, which must differ from base and be preserved exactly.
        if row["phase"] == "testing" and row["head"]:
            return row["head"]
        require(row["phase"] == "active" and not row["head"] and not row["reply"],
                "only a red proof with a recorded head is superseded")
        head = _git(job.path, "rev-parse", "refs/heads/" + job.permit.task_branch)
        require(head != job.choice.base, "only a red proof with a recorded head is superseded")
        return head

    def stopped(row):
        require(not row["integration"], "only a red proof with a recorded head is superseded")
        head = attempt_head(row)
        match = re.fullmatch(re.escape(agent) + r"-pid-([1-9][0-9]*)", row["launch"] or "")
        require(match, "unknown worker identity")
        confirm_statement(stop, f"Stopped red attempt {head} preserved on {preserved}. "
                                "Repair continues under a new GO.")
        try:
            os.kill(int(match[1]), 0)
        except ProcessLookupError:
            return stop["html_url"]
        raise ValueError("worker PID present, retain custody")

    def cleared(_, row):
        head = attempt_head(row)
        confirm_statement(release, f"Released red attempt {head} after {stop['html_url']}")
        status = observe(coord, args.role)
        require(task_open(coord, job.choice.task, p, status) and
                status["tips"][str(board)] == release["html_url"], "reconcile current project")
        refs = remote_refs(coord, preserved, job.permit.task_branch)
        require(refs.get("main") == status["main"] and refs.get(preserved) == head
                and job.permit.task_branch not in refs, "head not preserved on the project branch")
        require(_git(job.path, "rev-parse", "refs/heads/" + job.permit.task_branch) == head,
                "retained head changed")
        guard(args)
        return release["html_url"]

    job.reconcile(agent, observe_stopped=stopped, confirm_release=cleared)
    return dict(superseded=job.choice.grant, task=job.choice.task, head_preserved_on=preserved,
                release=release["html_url"])


def reprove(job, agent, args, store, choice):
    """Retry the identical proof of an exited author whose adapter proof failed
    (#134/7682542653). Same head, reply, paths and proof command; no new author."""
    row, = [r for r in inspect_handoffs(store) if r["operation"] == choice.grant]
    require(row["phase"] == "testing" and row["head"] and row["reply"] and not row["integration"],
            "no interrupted proof to retry")
    match = re.fullmatch(re.escape(agent) + r"-pid-([1-9][0-9]*)", row["launch"] or "")
    require(match, "unknown worker identity")
    try:
        os.kill(int(match[1]), 0)
    except ProcessLookupError:
        pass
    else:
        raise ValueError("worker PID present, retain custody")
    job.reconcile(agent, observe_stopped=lambda r: f"reprove-{args.reserve}-pid-{match[1]}-exited")
    proof = job.prove(agent, row["head"], row["reply"])
    return dict(reproved=choice.task, head=proof.head)


def recover_exited_author(job, agent, args, store, choice, p):
    """Prove the retained commit of the original exited author without a new launch."""
    rows = [r for r in inspect_handoffs(store) if r["operation"] == choice.grant]
    require(len(rows) == 1, "expected one original reservation")
    row = rows[0]
    require(row["phase"] == "active" and row["agent"] == agent and row["launch"]
            and not any(row[k] for k in ("head", "reply", "integration", "recovery")),
            "reconcile the original author state")
    match = re.fullmatch(re.escape(agent) + r"-pid-([1-9][0-9]*)", row["launch"])
    require(match, "unknown original author")
    try:
        os.kill(int(match[1]), 0)
    except ProcessLookupError:
        pass
    else:
        raise ValueError("original author still present")
    require(not _git(job.path, "status", "--porcelain"), "author workspace has uncommitted changes")
    head = _git(job.path, "rev-parse", "--verify", "HEAD^{commit}")
    require(head != choice.base and _git(job.path, "rev-parse", "HEAD^") == choice.base,
            "expected one original author commit")
    require(_git(job.path, "log", "-1", "--format=%s") == f"Record author work for {choice.task}",
            "unexpected original author commit")
    changed = _git(job.path, "diff", "--no-renames", "--name-only", "-z", choice.base, head)
    require(changed and set(changed.split("\0")) - {""} <= set(p["paths"]),
            "original author changed out-of-scope paths")
    reply = f"local-{args.reserve}-{head}"
    proof = job.prove(agent, head, reply)
    return dict(recovered=choice.task, head=proof.head, reply=reply)


def checkpoint(coord, args, p, *, operation="launch"):
    # Run this controller's own checkpoint, not the coordinator's copy on main:
    # the coordinator only supplies the fetched refs (#134/7681381413).
    script = HERE / "scripts" / "lane_checkpoint.py"
    result = subprocess.run(
        [sys.executable, "-B", str(script), args.role, operation,
         "--project", p["project"], "--row", p["row"], "--state-dir", str(args.state_dir),
         "--session", args.session, "--pid", str(args.pid), "--generation", str(args.generation),
         "--seen", *args.seen], cwd=coord, text=True, capture_output=True, timeout=90)
    require(not result.returncode and json.loads(result.stdout)["current"] is True,
            (result.stdout.strip() or "stale checkpoint") + f" [checkpoint {script}]")


def release_pair(job, args, board, reserve, packet_digest):
    """Match both external decisions to the original dispatcher reservation."""
    role, session = args.role, args.session
    orch, issuer = _ORCHESTRATORS[role]
    choice = job.choice
    task = choice.task.rsplit("/", 1)[1]
    require(choice.repo in (REPO, trial.REPO) and os.name == "posix", "unsupported handoff host")
    stop, release = read_comment(args.stop), read_comment(args.release)
    original, reserved = _comment(reserve, board)
    stopped, when = _comment(stop, board)
    released, end = _comment(release, board)
    require(reserved < when < end and len({f["message_id"] for f in
            (original, stopped, released)}) == 3, "missing ordered handoff receipts")
    for fields, kind, sender, target, source, destination in (
            (stopped, "STATUS", orch, role, issuer, session),
            (released, "RELEASE", role, orch, session, issuer)):
        expected = dict(run=RUN, type=kind, task=task, route=choice.route, base=choice.base,
                        packet_sha256=packet_digest, reply_to=reserve["html_url"],
                        to=target, from_session=source, to_session=destination, **{"from": sender})
        require(all(fields.get(k) == v for k, v in expected.items()), "wrong handoff receipt")

    return stop, release


def confirm_statement(event, statement):
    content = event["body"].replace("\r\n", "\n").split("\n\n", 1)[1]
    require(content.rsplit("\nSigned: ", 1)[0].strip() == statement,
            "missing exact handoff statement")


def park_preparation(job, agent, args, coord, board, reserve, digest, p):
    """Observe release of a proved, preserved preparation. Never accept its card."""
    require(preparation_packs(p["project"], p["row"]), "not an isolated preparation")
    rows = [r for r in inspect_handoffs(job.store) if r["operation"] == job.operation]
    require(len(rows) == 1 and rows[0]["phase"] == "proved" and rows[0]["agent"] == agent
            and rows[0]["head"] and rows[0]["reply"] and not rows[0]["integration"],
            "expected original proved preparation")
    prior = rows[0]
    head, branch = prior["head"], job.permit.task_branch
    stop, release = release_pair(job, args, board, reserve, digest)
    confirm_statement(stop, f"Park proved preparation {head} on {branch}. Keep task open and retain author.")
    confirm_statement(release, f"Released preparation {head} after {stop['html_url']}")
    require(args.seen and f"{board}={args.release}" in args.seen, "read the release first")
    status = observe(coord, args.role)
    require(job.choice.task in status["open_tasks"] and
            status["tips"][str(board)] == release["html_url"], "reconcile current project")
    eligible(coord, args.role, p["project"], p["row"], p["route"])
    checkpoint(coord, args, p, operation="promote")
    refs = remote_refs(coord, p["branch"], branch)
    require(refs.get("main") == status["main"] == _git(coord, "rev-parse", "origin/main")
            and refs.get(p["branch"]) == p["base"] and refs.get(branch) == head
            and _git(job.path, "rev-parse", "HEAD") == head
            and not _git(job.path, "status", "--porcelain"), "unconfirmed preparation head or base")
    guard(args)

    def confirmed(_, row):
        require(row == prior, "preparation changed during release")
        return release["html_url"]

    job.settle(agent, confirm_release=confirmed)
    return dict(parked=job.operation, task=job.choice.task, head=head, release=release["html_url"])


def release_landed_fleet(job, agent, args, coord, board, reserve, digest, p):
    """Release a proved Fleet author once its exact head is durably on main."""
    require(args.role == "fleet-dispatcher", "Fleet only")
    rows = [r for r in inspect_handoffs(job.store) if r["operation"] == job.operation]
    require(len(rows) == 1 and rows[0]["phase"] == "proved" and rows[0]["agent"] == agent
            and rows[0]["head"] and rows[0]["reply"] and not rows[0]["integration"],
            "expected one proved author")
    prior = rows[0]
    head = prior["head"]
    stop, release = release_pair(job, args, board, reserve, digest)
    confirm_statement(stop, f"Preserve landed author {head}. Keep task open until prerequisites are recorded.")
    confirm_statement(release, f"Released landed author {head} after {stop['html_url']}")
    require(args.seen and f"{board}={args.release}" in args.seen, "read the release first")
    status = observe(coord, args.role)
    require(job.choice.task in status["open_tasks"] and status["tips"][str(board)] == release["html_url"],
            "reconcile current project")
    refs = remote_refs(coord, p["branch"], job.permit.task_branch)
    require(refs.get("main") == status["main"] == _git(coord, "rev-parse", "origin/main"),
            "main moved")
    _git(coord, "merge-base", "--is-ancestor", head, "origin/main")
    require(_git(job.path, "rev-parse", "HEAD") == head and not _git(job.path, "status", "--porcelain"),
            "author workspace changed")
    guard(args)

    def confirmed(_, row):
        require(row == prior, "proved author changed")
        return release["html_url"]

    job.settle(agent, confirm_release=confirmed)
    return dict(released=job.operation, task=job.choice.task, head=head, receipt=release["html_url"])


def retire_empty(job, agent, args, coord, board, reserve, packet_digest):
    """Observe an externally released empty author. No retry or release authority."""
    role, choice = args.role, job.choice
    stop, release = release_pair(job, args, board, reserve, packet_digest)

    def attempt(row):
        # A never-launched attempt is named by its operation: its gate never opened.
        return sha256((row["launch"] or "unlaunched:" + row["operation"]).encode()).hexdigest()

    def no_worker(row):
        if row["phase"] == "testing" and row["head"] == choice.base \
                and row["reply"] == f"local-{args.reserve}-{choice.base}":
            # The author made no commit, yet the row recorded the base as its
            # head (#135/7720779625). Nothing beyond base exists to retain.
            require(not row["integration"] and not row["recovery"], "retain work or proof")
            row = dict(row, phase="active", head=None, reply=None)
        require(not any(row[k] for k in ("head", "reply", "integration", "recovery")),
                "retain work or proof")
        if row["phase"] == "taken" and row["launch"] is None:
            # take() prepared the workspace, but activate() refused, so the
            # gate was never released and no instructions reached a worker.
            confirm_statement(stop, f"Stopped empty attempt {attempt(row)}. No outstanding work or reply.")
            return stop["html_url"]
        require(row["phase"] == "active", "retain work or proof")
        match = re.fullmatch(re.escape(agent) + r"-pid-([1-9][0-9]*)", row["launch"] or "")
        require(match, "unknown worker identity")
        confirm_statement(stop, f"Stopped empty attempt {attempt(row)}. No outstanding work or reply.")
        try:
            os.kill(int(match[1]), 0)
        except ProcessLookupError:
            return stop["html_url"]
        raise ValueError("worker PID present, retain custody")

    def cleared(_, row):
        confirm_statement(release, f"Released empty attempt {attempt(row)} after {stop['html_url']}")
        status = observe(coord, role)
        require(choice.task in status["open_tasks"] and
                status["tips"][str(board)] == release["html_url"], "reconcile current project")
        branch = job.permit.task_branch
        refs = remote_refs(coord, job.permit.base_branch, branch)
        require(refs.get("main") == status["main"] and branch not in refs,
                "moving coordinator or published task branch")
        guard(args)
        no_worker(row)
        job._workspace(row, job.permit).check_start()
        expected = {f"refs/heads/{name} {choice.base}" for name in (job.permit.base_branch, branch)}
        actual = _git(job.path, "for-each-ref", "--format=%(refname) %(objectname)")
        require(set(actual.splitlines()) == expected, "unreconciled local refs")
        return release["html_url"]

    job.reconcile(agent, observe_stopped=no_worker, confirm_release=cleared)
    return dict(retired=choice.grant, task=choice.task, release=release["html_url"])


# Lead ruling #174 (11:22Z, 13 Dec) released TD-5a's retained charge and the
# journal holds no TD-5a row, so its row and paths are no longer held here.
# The journal still refuses a shared task, branch or overlapping path.


def shapes_edit(p):
    # #176/7664966478 ordered this single file before TD-5a (DS-12 is merged).
    return (p["project"], p["row"], p["route"], p["paths"]) == (
        "declared-workspace-shapes", "DS-12", "N", ["dev/otto.toml"])


def check_shapes_order(coord, p):
    if shapes_edit(p):
        from scripts.otto_dev_eligibility import _cards, _require_closed
        _require_closed(_cards(coord, p["project"]), "DS-12a", "DS-12")


def check_shapes_delta(root, base, head):
    def protected(commit):
        raw = _git(root, "show", commit + ":dev/otto.toml")
        config = tomllib.loads(raw)
        for key in ("kinds", "relation_kinds", "views"):
            config.pop(key, None)
        return config

    original = protected(base)
    _git(root, "merge-base", "--is-ancestor", base, head)
    for commit in _git(root, "rev-list", base + ".." + head).splitlines():
        require(_git(root, "ls-tree", commit, "--", "dev/otto.toml").startswith("100644 "),
                "expected ordinary dev/otto.toml")
        require(protected(commit) == original, "change outside Shapes declaration")


def board_scope(p):
    if p["row"].casefold() == "dt-5" or "trial" in p:
        require(p["row"] == "DT-5" and p.get("trial") == trial.TRIAL,
                "only the fresh approved private trial")
    require(p["row"] != "DT-6", "consumer live post needs a separate owner decision")


# Local owner decision #134/7664728731: this TM-2 preparation executes on S.
# Exact packets only: the original, and the amendment of Lead ruling
# #133/7671482084 rebound at 0e96d57 (#134/7675208096). Any other digest stays X.
_TM2_ON_S = {
    "4b83bbf5aacb5a3633752f2af01658da8003db84a8224b6c930f6b081e83dc52",
    "360a2a71434cf23adb91f84c53c14ca5c3b88ac88c07021bf0dbf18ebd02ca6f",
}


# Lead ruling #134/7677259629: a fresh S author carries the retained TM-2
# preparation forward at the current base. Only these exact packets, only
# while the retained row stays closed at its original head.
_TM2_RETAINED = "dea0d54dd9014f324fc19d1fa5730f316909546c"
_TM2_FRESH = {"cbc2be8231b88bdbad586bff8c318a3be1f81811c7e3de16658aff29d8308a34"}


_OVERRIDABLE = {"organisation-templates", "software-development-template"}


def configure_proof_gate(cfg):
    """host.json "proof_lock" serialises every proof on this host, launch and
    reprove alike, with the lock that manual suites take through
    scripts/proof_lock.py; "proof_min_free_gib" refuses a proof below that free
    disk. Without "proof_lock" proofs run as before."""
    lock = cfg.get("proof_lock")
    if lock is None:
        dispatch_workspace.PROOF_GATE = None
        return None
    floor, wait = cfg.get("proof_min_free_gib", 0), cfg.get("proof_lock_wait_min", 120)
    require(isinstance(lock, str) and lock.strip() and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 for v in (floor, wait)),
        "invalid proof gate in host.json")
    dispatch_workspace.PROOF_GATE = dispatch_workspace.ProofGate(
        Path(lock).expanduser(), int(floor * 2**30), wait * 60)
    return dispatch_workspace.PROOF_GATE


def route_overrides(cfg):
    """Owner-approved execution routes per project and classification, from host.json.

    Eligibility, reservation and the card's classification stay on the packet
    route; only the author host changes. Absent means no override.
    """
    table = (cfg or {}).get("route_overrides", {})
    require(type(table) is dict and all(
        type(k) is str and type(v) is str and v in ("N", "S", "X")
        and k.partition(":")[0] in _OVERRIDABLE and k.partition(":")[2] in ("N", "S", "X")
        and k.count(":") == 1 for k, v in table.items()), "invalid route overrides")
    return table


def author_binding(p, digest, cfg=None):
    # Keep eligibility and reservation on X.
    if (p["project"], p["row"], p["route"]) == ("organisation-templates", "TM-2", "X") \
            and digest in _TM2_ON_S | _TM2_FRESH:
        return "S"
    return route_overrides(cfg).get(f'{p["project"]}:{p["route"]}', p["route"])


def fresh_preparation(p, digest, task, rows):
    """Admit one fresh TM-2 author beside the untouched retained preparation."""
    if (p["project"], p["row"], p["route"]) != ("organisation-templates", "TM-2", "X") \
            or digest not in _TM2_FRESH:
        return False
    prior = [r for r in rows if r["task"] == task]
    return (len(prior) == 1 and prior[0]["phase"] == "closed"
            and prior[0]["head"] == _TM2_RETAINED)


MAX_AUTHORS = 10


def predecessor_binding(job, store, choice, grant, verify, args, cfg):
    """Close out a handoff bound under a recorded predecessor controller or limit.

    A handoff's journal binding covers the controller revision and the host
    limit in force at launch. Activation therefore no longer needs every lane
    idle: settle, park and retire also try each exact (revision, limit) pair
    the custodian recorded in host.json "lineage". The binding must still match
    exactly. New launches always bind to the live revision and limit.
    """
    row = next((r for r in inspect_handoffs(store) if r["operation"] == choice.grant), None)
    if row is None or row["binding"] == job._digest(grant):
        return job
    current = cfg["revision"] + "-"
    if not grant.policy.startswith(current):
        return job
    maximum = MAX_AUTHORS if getattr(choice, "lane", None) == "lane:fleet-operations" else 6
    for prior in cfg.get("lineage", ()):
        require(type(prior) is dict and set(prior) == {"revision", "limit"}
                and type(prior["revision"]) is str and re.fullmatch("[0-9a-z]{1,64}", prior["revision"])
                and type(prior["limit"]) is int and 1 <= prior["limit"] <= maximum,
                "invalid controller lineage")
        old = replace(grant, policy=prior["revision"] + "-" + grant.policy[len(current):])
        candidate = ReservedDispatch(store, choice, permit=old, verify=verify,
                                     scratch=args.state_dir, limit=prior["limit"])
        if row["binding"] == candidate._digest(old):
            return candidate
    return job


def replacement_guard(cfg, p, go, reserve, digest=None):
    # Fleet may admit up to ten. Other hosts keep the previous ceiling.
    # This never raises the configured limit on an installed host.
    maximum = MAX_AUTHORS if p["project"] in LANES["fleet-dispatcher"][1] else 6
    require(type(cfg.get("limit")) is int and 1 <= cfg["limit"] <= maximum, "host limit out of range")
    require(cfg.get("grants_after") == "2026-12-13T02:02:11Z", "unexpected epoch")
    board_scope(p)
    if p["row"] == "SW-7":
        require((go["id"], reserve["id"]) == (7664196388, 7664206757), "preserve incumbent")
        since = cfg["grants_after"]
    elif shapes_edit(p):
        since = "2026-12-13T03:13:26Z"
    elif digest and author_binding(p, digest, cfg) != p["route"]:
        since = "2026-12-13T02:54:45Z"
    else:
        since = "2026-12-13T02:16:22Z"
    require(all(datetime.fromisoformat(x["created_at"]) > datetime.fromisoformat(since)
                for x in (go, reserve)), "superseded grant or reservation")


def execute(args, cfg, store, coord, *, observe_exit=None, pool=None, recheck=None):
    if args.operation == "launch" and pool is None:
        with closing(store._index_open()) as db:
            require(not has_inbox(db), "use the sole Fleet intake for new launches")
    admission = replacement_guard if "grants_after" in cfg else None
    raw = args.packet.read_bytes()
    p, digest = packet(raw, args.role)
    if admission:
        board_scope(p)
    if admission and p["row"] == "SW-7":
        require(args.operation == "park" and digest == "7b8927db66c68fde3b8a225447e724113246a978a3c1283af61e148c06f983e9", "preserve existing SW-7")
    lane, projects = LANES[args.role]
    board = projects[p["project"]]
    agent = f"{args.session}-{args.reserve}"
    branch = "task/" + p["project"] + "/" + p["row"]
    root = args.state_dir / f"author-{args.reserve}"
    witness = "trial" in p
    if witness:
        source, ref = coord.parent / "switch/dt5/source.git", "refs/heads/main"
        python = str(trial.runtime(coord))
        command = trial.PROOF
    else:
        source, ref = coord, "refs/remotes/origin/" + p["branch"]
        python, command = sys.executable, TEST
    choice = Reservation(RUN, "task:" + branch[5:], "lane:" + _SCOPES[lane][1], p["route"],
                         trial.REPO if witness else REPO, p["base"], f"go-{args.go}", f"reserve-{args.reserve}")
    proof = (python, "-I", "-B", "-c", command, *p["tests"])
    if args.role == "fleet-dispatcher" and (pool is not None or "fleet_parent" in cfg):
        with closing(store._index_open()) as db:
            queued = has_inbox(db) and db.execute(
                "SELECT 1 FROM fleet_intake WHERE operation=?", (choice.grant,)).fetchone()
        # Prior synchronous grants retain their exact historical proof command.
        if queued or pool is not None:
            from scripts.fleet_proof import isolated
            proof = isolated(proof)
    grant = Permit(root / "source", p["branch"], branch, tuple(p["paths"]),
                   proof,
                   ("f53555893b8c9051fabdcac566cfd8065cb214c9" if admission and p["row"] == "SW-7" else cfg["revision"]) + "-" + digest)

    def authority():
        guard(args)
        go, reserve = read_comment(args.go), read_comment(args.reserve)
        verify_grant(go, reserve, board=board, role=args.role, session=args.session,
                     task=p["row"], route=p["route"], base=p["base"], packet=digest)
        if admission:
            admission(cfg, p, go, reserve, digest)
        return reserve

    latest = None

    def verify(_choice, _grant, launch):
        nonlocal latest
        authority()
        if pool is not None:
            require(recheck is not None and recheck(p, digest) is True, "Fleet readiness changed")
        active = any(r["operation"] == choice.grant and r["launch"] for r in inspect_handoffs(store))
        latest = current(coord, p, branch, started=active)
        check_shapes_order(coord, p)
        eligible(coord, args.role, p["project"], p["row"], p["route"], trial_approved=witness,
                         owner_approvals=cfg.get("owner_approvals"))
        if not active:
            require(f"{board}={args.reserve}" in args.seen, "reservation must be latest on project")
            checkpoint(coord, args, p)
        return True

    job = ReservedDispatch(store, choice, permit=grant, verify=verify,
                           scratch=args.state_dir, limit=cfg["limit"])
    if args.operation != "launch":
        job = predecessor_binding(job, store, choice, grant, verify, args, cfg)
    if args.operation == "recover-exited":
        authority()
        return recover_exited_author(job, agent, args, store, choice, p)
    if args.operation == "release-landed":
        return release_landed_fleet(job, agent, args, coord, board, authority(), digest, p)
    if args.operation == "retire":
        return retire_empty(job, agent, args, coord, board, authority(), digest)
    if args.operation == "park":
        return park_preparation(job, agent, args, coord, board, authority(), digest, p)
    if args.operation == "supersede":
        return supersede(job, agent, args, coord, board, authority(), digest, p)
    if args.operation == "reprove":
        authority()
        return reprove(job, agent, args, store, choice)
    if args.operation == "settle":
        reserve = authority()
        event = read_comment(args.release)
        fields, when = _comment(event, board)
        expected = dict(run=RUN, type="RELEASE", task=p["row"], route=p["route"], base=p["base"],
                        packet_sha256=digest, reply_to=reserve["html_url"], to=_ORCHESTRATORS[args.role][0],
                        from_session=args.session, **{"from": args.role})
        require(all(fields.get(k) == v for k, v in expected.items())
                and when > _comment(reserve, board)[1], "wrong release")
        require(task_closed(coord, args.role, choice.task, p), "task still open")

        def released(_, row):
            require(f"Head {row['head']}" in event["body"].splitlines(), "wrong head")
            if witness:
                # A local Astrid trial has no remote landing. The accepted Otto evidence
                # must instead identify this exact private commit and candidate.
                evidence = _git(coord, "show", "HEAD:dev/projects/declared-transitions/evidence/dt-5.md")
                require(all(s in evidence for s in (row["head"], p["base"], trial.TRIAL["source"],
                                                     trial.TRIAL["wheel_sha256"])), "unmatched trial evidence")
                require(_git(job.path, "rev-parse", "HEAD") == row["head"], "private trial changed")
                trial.check_delta(job.path, p["base"], row["head"])
            else:
                landed_on_branch(coord, p, row["head"], event["body"])
            return event["html_url"]

        job.settle(agent, confirm_release=released)
        return dict(closed=choice.task, release=event["html_url"])

    require(args.operation == "launch", "unknown operation")
    if args.role == "fleet-dispatcher":
        require(not any(r["task"] == choice.task and r["phase"] == "closed"
                        and r["head"] and r["reply"] for r in inspect_handoffs(store)),
                "retain the original proved author")
    if preparation_packs(p["project"], p["row"]):
        rows = inspect_handoffs(store)
        require(not any(r["task"] == choice.task and r["head"] for r in rows)
                or fresh_preparation(p, digest, choice.task, rows),
                "retain the original preparation and author")

    verify(choice, grant, None)
    env = author_environment(author_binding(p, digest, cfg))
    root.mkdir(mode=0o700)
    (root / "packet.json").write_bytes(raw)
    prompt = root / "prompt"
    instruction = (f"Private Astrid trial. Use {python} -I -B. Keep the pin and every setting "
                   "outside [transitions] unchanged. No remote consumer writes. " if witness else "")
    prompt.write_text(instruction + "Otto dev author. Work only in this checkout on " + choice.task +
                      ". No push, publish, review, other worker, live post or production action. "
                      "Only change these files: " + json.dumps(p["paths"]) + "\n" + p["prompt"])
    argv = author_command(author_binding(p, digest, cfg), now=datetime.now(timezone.utc), prompt_file=prompt)
    _git(root, "init", "--bare", "--template=", "source")
    _git(grant.source, "fetch", "--no-tags", "--update-shallow", "--", str(source),
         f"{ref}:refs/heads/{p['branch']}")

    def started(take, pid):
        os.kill(pid, 0)
        return f"{agent}-pid-{pid}"

    def reply(take):
        head = commit_reply(take.workspace.path, paths=grant.paths, task=choice.task)
        changed = _git(take.workspace.path, "log", "--name-only", "--no-renames", "--format=",
                       "--diff-merges=first-parent", "-z", p["base"] + ".." + head)
        require(set(changed.split("\0")) - {""} <= set(grant.paths), "not an exact file change")
        if shapes_edit(p):
            check_shapes_delta(take.workspace.path, p["base"], head)
        if witness:
            trial.check_delta(take.workspace.path, p["base"], head)
        return head, f"local-{args.reserve}-{head}"

    if pool is not None:
        require(args.role=="fleet-dispatcher" and admission and not witness and callable(observe_exit),
                "supervised Fleet launches only")
        return pool.submit(job, agent, argv, env=env, reply=reply, timeout=3600,
                           read_effects=observe_exit, logs=root)

    def run(bound):
        return run_cli(bound, agent, argv, started=started, timeout=3600, reply=reply,
                       env=env)

    # The CLI streams JSONL. Keep the wrapper result a single trusted JSON object.
    sys.stdout.flush()
    sys.stderr.flush()
    with (root / "events.jsonl").open("xb") as events, (root / "author.log").open("xb") as errors:
        old_out, old_err = os.dup(1), os.dup(2)
        try:
            os.dup2(events.fileno(), 1)
            os.dup2(errors.fileno(), 2)
            outcome, = dispatch_pass(choice.lane, [job], routes={p["route"]: run}, parallelism=1)
        finally:
            os.dup2(old_out, 1)
            os.dup2(old_err, 2)
            os.close(old_out)
            os.close(old_err)
    if outcome.attention:
        raise outcome.attention
    result = dict(proof=asdict(outcome.result), workspace=str(job.path))
    # Trusted supervisor hook only. Never accept self-reported exit from packet, CLI or board.
    if observe_exit is not None:
        result["execution_receipt"] = release_execution(
            job, agent, outcome.result, observe_exit=observe_exit)
    if witness:
        result.update(trial=p["trial"], observed_main=latest, repeat_comparison=latest != p["base"],
                      private_only=True)
    return result


def shared_capacity(limit, rows):
    """Report the same host-wide count used by ReservedDispatch at take."""
    require(type(limit) is int and limit > 0, "invalid host limit")
    used = occupied(rows)
    return {"limit": limit, "occupied": used, "available": max(0, limit - used)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("operation", choices=("status", "packet", "launch", "settle", "journal", "retire", "park", "reprove", "supersede", "release-landed", "recover-exited"))
    parser.add_argument("--role", required=True, choices=LANES)
    parser.add_argument("--packet", type=Path)
    parser.add_argument("--session")
    parser.add_argument("--control", type=Path)
    for key in ("go", "reserve", "release", "stop", "pid", "generation"):
        parser.add_argument("--" + key, type=int)
    parser.add_argument("--seen", nargs=3)
    args = parser.parse_args()
    # Non-Fleet roles are limited to the separately guarded retirement override.
    require(args.role == "fleet-dispatcher" or args.control is not None,
            "Fleet-only Cloud installation")
    host = HERE
    if args.control is not None:
        # A checked maintenance build can read the original installation's
        # binding without switching the active bridge or serving new jobs.
        require(args.operation == "retire", "control override is retirement only")
        host = (args.control / "otto-current").resolve(strict=True)
    if args.operation == "packet":
        p, digest = packet(args.packet.read_bytes(), args.role)
        board_scope(p)
        require(p["row"] != "SW-7", "retain the original SW-7 author")
        live = json.loads((HERE / "host.json").read_text())
        coord = Path(live["root"]) / "otto"
        current(coord, p, "task/" + p["project"] + "/" + p["row"])
        if "trial" not in p:
            check_test_names(coord, p["base"], p["tests"], p["paths"])
        check_shapes_order(coord, p)
        eligible(coord, args.role, p["project"], p["row"], p["route"], trial_approved="trial" in p,
                    owner_approvals=live.get("owner_approvals"))
        author_environment(author_binding(p, digest, live))
        author_command(author_binding(p, digest, live), now=datetime.now(timezone.utc))
        return {"packet_sha256": digest}
    cfg = json.loads((host / "host.json").read_text())
    configure_proof_gate(cfg)
    root = Path(cfg["root"])
    args.state_dir = root / "control"
    if args.control is not None:
        require(args.control == args.state_dir.resolve(strict=True) and
                host == args.control / ("otto-" + cfg["revision"]), "wrong retirement host")
    store = HandoffIndex(args.state_dir / "author-handoffs.sqlite3")
    require(list(store.binding[1:]) == cfg["index"], "unexpected handoff index")
    rows = inspect_execution(store)
    if args.operation == "journal":
        return {"handoffs": rows, "shared_capacity": shared_capacity(cfg["limit"], rows)}
    coord = root / "otto"
    if args.operation == "status":
        args.action = "status"
        binding = guard(args)
        args.action = "check"
        args.pid, args.session, args.generation = (binding[k] for k in ("pid", "session", "generation"))
        guard(args)
        return {**observe(coord, args.role, handoffs=rows), "binding": binding, "revision": cfg["revision"],
                "shared_capacity": shared_capacity(cfg["limit"], rows),
                "shared_unsettled": [r for r in rows if r["phase"] != "closed"]}
    require((args.state_dir / "otto-current").resolve(strict=True) == host, "superseded bridge")
    args.action = "check"
    # A maintenance process can only retire a stopped attempt on its own
    # installation. Never point this replacement at a different journal.
    if args.control is not None:
        require(not (HERE / "host.json").exists(), "control override is retirement only for maintenance")
        return execute(args, cfg, store, coord)
    require(cfg.get("grants_after") == "2026-12-13T02:02:11Z", "wrong domain")
    return execute(args, cfg, store, coord)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), sort_keys=True))
    except Exception as exc:
        sys.exit(f"Hold and reconcile the same reservation: {exc}")
