"""CA-6: installed contribution controls and explicit scratch-only adoption.

No live GitHub transport, credentials, tag, released pin or actor/judge run.
The optional current-dev rehearsal requires a freshly verified local mirror
of upstream main and its exact SHA; it never substitutes the candidate tree.
"""
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
import venv

from tests.dev_candidate import prepare_candidate_dev

SOURCE = Path(__file__).resolve().parents[1]
OLD_VERSION = "0.0.0.dev6"
MARKER = "CA-6 synthetic predecessor shared guidance marker."
OLD_FRONT_DOOR_BLOB = "dfd6b9f99b36a1b1ef3eb41826975e2f03ef7b86"
STREAM = "otto:workstreams/queue-sweep"
MODULES = (
    "test_contribution", "test_contribution_legacy_controls",
    "test_contribution_intake", "test_contribution_auto_merge",
    "test_contribution_setup",
)

# Run the existing tests unmodified, with only their directory (not the
# source checkout) on the isolated installed interpreter's import path.
INSTALLED_CONTROLS = """
import json, sys, unittest
from pathlib import Path
import otto
assert Path(otto.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
sys.path.insert(0, sys.argv[1])
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[2:])
def ids(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from ids(test)
        else:
            yield test.id()
all_ids = list(ids(suite))
assert len(all_ids) == len(set(all_ids)), all_ids
print("CA-6 installed test IDs:", json.dumps(sorted(all_ids)), flush=True)
result = unittest.TextTestRunner(verbosity=2).run(suite)
assert result.wasSuccessful() and not result.skipped, result
print(f'CA-6 installed controls: {result.testsRun} run, 0 failures/errors/skips', flush=True)
"""

# The release observation below is deliberately a fake *tag lookup* only.
# Keep the real installed-package fingerprint and require its refusal:
# the locally built wheel cannot establish a released VCS identity.
JOINED = """
import copy, json, subprocess, sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
import otto
from otto import cli
from otto.packs.delivery.contribution import EvidenceError, inventory
from otto.packs.delivery.contribution_intake import IntakePolicy, route_event
from otto.packs.delivery.contribution_auto_merge import PlanningActor, inspect_pull, _trusted_target
from otto.packs.delivery.contribution_setup import (
    CALLER_PATH, FUTURE_CREDENTIAL_NAMES, SettingsObservation,
    preview_contribution_setup,
)
assert Path(otto.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
sys.path.insert(0, sys.argv[1])
from test_contribution import BASE, DOC, EDIT, DOC_PATH, FakeRead, fixture, permission, git_blob
from test_contribution_intake import Remote, event
outer = Path(sys.argv[2])
targets, readers, repositories, heads = [], {}, {}, {}
def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
def put(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode("utf-8"))
def commit(repo):
    git(repo, "add", ".")
    git(repo, "-c", "user.name=CA-6 fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-qm", "scratch fixture")
    return git(repo, "rev-parse", "HEAD")
def add_tree(reader, repo, commit_id):
    tree = git(repo, "rev-parse", commit_id + "^{tree}")
    entries = []
    raw = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-r", "-t", "-z", tree])
    for item in raw.decode().split("\\0"):
        if item:
            meta, path = item.split("\\t", 1)
            mode, kind, sha = meta.split()
            entries.append({"path": path, "mode": mode, "type": kind, "sha": sha})
    reader.responses[reader.prefix + "/git/commits/" + commit_id] = {
        "sha": commit_id, "tree": {"sha": tree}}
    reader.responses[reader.prefix + "/git/trees/" + tree + "?recursive=1"] = {
        "sha": tree, "truncated": False, "tree": entries}
    return tree

# The release pin below is invented, not the Git source of either repository.
pin = {"commit": BASE, "tag": "v1.2.3"}
for shape in (fixture(), fixture(marketing=True)):
    rid = shape.repository_id
    repo = outer / str(rid)
    repo.mkdir()
    git(repo, "init", "-q", "-b", shape.base_ref)
    git(repo, "config", "core.autocrlf", "false")
    git(repo, "remote", "add", "origin", "https://github.com/" + shape.repository + ".git")
    root = repo / shape.workspace_root
    root.mkdir(parents=True, exist_ok=True)
    declaration = ('version = 1\\n[otto]\\ncommit = "' + BASE + '"\\ntag = "v1.2.3"\\n'
                   '[workspace]\\nname = "fixture"\\nskill_namespace = "fixture-"\\n')
    if shape.workspace_root == ".":
        declaration += '[kinds.piece]\\nname = "pieces"\\nfiles = ["pieces/*.md"]\\n'
        put(root, "pieces/astrid-extension-showcase.md", "# Extension showcase\\n")
        expected_refs = {"piece:astrid-extension-showcase"}
    else:
        declaration += ('[kinds.project]\\nname = "projects"\\nfolder = "projects"\\n'
                        '[kinds.release]\\nname = "releases"\\nfiles = ["releases/*.md"]\\n')
        # Actual authoritative fields are loaded from the committed project,
        # not supplied as a synthetic Record or inferred from the PR body.
        put(root, "projects/contribution-automation/plan.md",
            "# Contribution automation\\n\\n**Project:** Contribution automation\\n\\n"
            "**Goal:** Exercise review routing\\n\\n**Status:** queued\\n\\n"
            "**Owner:** @trusted\\n\\n**Estimate:** one day\\n\\n"
            "**Waiting on:** none\\n\\n## Scope\\n\\nScratch scope.\\n")
        put(root, "releases/workspace-delivery.md", "# Workspace delivery\\n")
        expected_refs = {"project:contribution-automation", "release:workspace-delivery"}
    put(root, "otto.toml", declaration)
    put(root, "owner.md", "# Owner\\n")
    put(root, "intake.md", "# Intake\\n")
    put(root, DOC_PATH, DOC)
    base = commit(repo)
    git(repo, "checkout", "-qb", "task/CA-6-fixture")
    put(root, DOC_PATH, EDIT)
    head = commit(repo)
    git(repo, "checkout", "-q", shape.base_ref)

    # Reuse the strict existing fake GET transport. Replace the synthetic
    # responses with evidence derived from these actual scratch Git objects.
    reader = FakeRead(shape)
    reader.pr["base"]["sha"] = base
    reader.pr["head"]["sha"] = head
    reader.pr["head"]["ref"] = "task/CA-6-fixture"
    reader.checks_path = reader.prefix + "/commits/" + head + "/check-runs?filter=all&per_page=100&page=1"
    reader.status_path = reader.prefix + "/commits/" + head + "/status?per_page=100&page=1"
    ref = reader.prefix + "/git/ref/heads/" + shape.base_ref
    old_sha, old_blob = git_blob(DOC)
    new_sha, new_blob = git_blob(EDIT)
    doc = shape.repo_path(DOC_PATH)
    assert git(repo, "rev-parse", base + ":" + doc) == old_sha
    assert git(repo, "rev-parse", head + ":" + doc) == new_sha
    reader.responses = {
        reader.prefix: {"id": rid, "full_name": shape.repository},
        reader.list_path: [reader.pr],
        reader.pr_path: reader.pr,
        reader.permission_path: permission(),
        reader.files_path: [{"filename": doc, "status": "modified", "sha": new_sha}],
        reader.reviews_path: [],
        reader.checks_path: {"total_count": 0, "check_runs": []},
        reader.status_path: {"sha": head, "total_count": 0, "statuses": []},
        ref: {"ref": "refs/heads/" + shape.base_ref, "object": {"type": "commit", "sha": base}},
        reader.prefix + "/git/blobs/" + old_sha: old_blob,
        reader.prefix + "/git/blobs/" + new_sha: new_blob,
    }
    base_tree = add_tree(reader, repo, base)
    add_tree(reader, repo, head)
    target = _trusted_target(repo, rid, shape.repository, shape.base_ref, base,
                             shape.workspace_root, (BASE, pin["tag"]), shape.editorial_sections,
                             lambda endpoint: reader("GET", endpoint))
    assert target.source_commit == base
    assert target.declaration_blob == git(repo, "rev-parse", base + ":" + shape.repo_path("otto.toml"))
    assert {str(record.ref) for record in target.records.records} == expected_refs
    actor = PlanningActor(rid, 900 + rid, "planning[bot]")
    settings = SettingsObservation(
        rid, target.repository, target.base_ref, default_branch=target.base_ref,
        allow_auto_merge=True, protected=True, rulesets_known=True,
        required_checks=("required",), required_reviews=1, dedicated_actor=actor,
        installation_repository_ids=(rid,), no_bypass=True,
        credential_names=FUTURE_CREDENTIAL_NAMES,
    )
    with patch("otto.engine.repo_setup._verify_release_pin", return_value=None):
        package = cli._setup_package(pin)
        assert package["qualification"] == "candidate", package
        assert package["installed_vcs_commit"] is None, package
        report = preview_contribution_setup(
            repo, root, repository_id=rid, repository=target.repository,
            base_ref=target.base_ref, owner="owner.md", intake="intake.md",
            package=package, actor=actor, expected_checks=("required",), settings=settings,
            editorial_sections=target.editorial_sections,
        )
    assert report["preflight"] == "refused", report
    assert "installed policy provenance not qualified" in report["holds"], report
    assert report["setup"]["source"]["head"] == base
    assert report["setup"]["source"]["tree"] == base_tree
    assert [(e["path"], e["state"]) for e in report["setup"]["effects"]] == [(CALLER_PATH, "create")]
    assert "disabled" in report["activation"] and ": write" not in report["caller"]
    assert not (repo / CALLER_PATH).exists()
    assert not git(repo, "status", "--porcelain", "--untracked-files=all")
    decision = inspect_pull(target, 7, request=reader, actor=actor)
    assert decision.policy_status == "eligible", decision
    assert "not qualified" in decision.required_gates and "disabled" in decision.activation
    targets.append(target)
    readers[rid], repositories[rid], heads[rid] = reader, repo, head
    print("CA-6 scratch setup", target.repository, target.workspace_root,
          base, base_tree, head, sorted(expected_refs), report["holds"])

rows = inventory(targets, transport_by_repository=readers)
assert len(rows) == 2
for target, row in zip(targets, rows):
    assert row.error is None and len(row.pulls) == 1, row
    decision = row.pulls[0]
    assert decision.status == "eligible", decision
    assert decision.identity.base_repository == (target.repository_id, target.repository)
    assert decision.identity.number == 7 and decision.identity.base_ref == target.base_ref
    assert decision.identity.base_sha == target.source_commit
    assert decision.identity.head_sha == heads[target.repository_id]
    assert all(m == "GET" and p.startswith(readers[target.repository_id].prefix)
               for m, p in readers[target.repository_id].calls)
a, b = [readers[t.repository_id] for t in targets]
a.responses[a.checks_path] = {"total_count": 1, "check_runs": [
    {"id": 1, "head_sha": heads[targets[0].repository_id],
     "name": "required", "conclusion": "failure"}]}
rows = inventory(targets, transport_by_repository=readers)
assert rows[0].pulls[0].status == "held" and rows[1].pulls[0].status == "eligible"
a.sequences[a.permission_path] = [permission(), permission("none")]
rows = inventory(targets, transport_by_repository=readers)
assert rows[0].pulls[0].status == "error" and rows[1].pulls[0].status == "eligible"
before = [len(r.calls) for r in (a, b)]
try:
    inventory(targets, transport_by_repository=readers, dry_run=False)
except EvidenceError:
    pass
else:
    raise AssertionError("write mode not refused")
assert before == [len(r.calls) for r in (a, b)]
assert all(m == "GET" for r in (a, b) for m, _ in r.calls)

# R-F4: exercise the installed intake through the very same trusted targets
# used above for inventory. Keep FakeRead's original GET-only controls intact;
# the existing CA-3 Remote handles only simulated queue-label/comment effects.
nested, piece = targets
assert nested.workspace_root == "dev" and piece.workspace_root == "."
assert nested.repository_id != piece.repository_id
policy = IntakePolicy(nested, review_enabled=True, reviewer="nested-reviewer",
                      assessment_word="Project")
project_path = "projects/contribution-automation/plan.md"
project = next(r for r in nested.records.records if str(r.ref) == "project:contribution-automation")
assert project.source.path == project_path
assert project.fields["Owner"] == "@trusted"
repo = repositories[nested.repository_id]
base = nested.source_commit
reader = readers[nested.repository_id]
repo_plan = nested.repo_path(project_path)
plan_text = (repo / repo_plan).read_text(encoding="utf-8")
plan_sha, plan_blob = git_blob(plan_text)
assert plan_sha == git(repo, "rev-parse", base + ":" + repo_plan)
git(repo, "checkout", "-qb", "task/CA-6-review-fixture")
updated_plan = plan_text.replace("Scratch scope.", "Reviewed scratch scope.")
assert updated_plan != plan_text
put(repo, repo_plan, updated_plan)
review_head = commit(repo)
review_sha = git(repo, "rev-parse", review_head + ":" + repo_plan)
assert review_sha == git_blob(updated_plan)[0]
assert git(repo, "diff", "--name-only", base, review_head) == repo_plan
git(repo, "checkout", "-q", nested.base_ref)
assert git(repo, "rev-parse", "HEAD") == base

def review_body(lane):
    body = f"Project: {project_path}\\nReview request: {lane}\\n"
    if lane == "completion":
        body += "## Completion assessment — Project contribution-automation\\n"
    return body

def joined_remote(lane, configured=policy):
    # Reuse the strict CA-3 effects fixture, replacing ALL its synthetic
    # read evidence with CA-6's actual Git object-derived responses.
    pr = copy.deepcopy(reader.pr)
    pr["body"] = review_body(lane)
    pr["head"].update(sha=review_head, ref="task/CA-6-review-fixture")
    remote = Remote((configured, {}, {}), pr=pr, existing=(configured.review_label,))
    remote.pr["changed_files"] = 1
    remote.responses = dict(reader.responses)
    remote.responses[remote.pr_path] = remote.pr
    remote.responses[remote.files_path] = [
        {"filename": repo_plan, "status": "modified", "sha": review_sha}]
    remote.responses[remote.prefix + "/git/blobs/" + plan_sha] = plan_blob
    add_tree(remote, repo, review_head)
    assert remote.policy.target is nested
    return remote

def assert_incomplete(remote, lane, head, reviewer):
    receipt = remote.review()
    assert "Incomplete review routing for PR #7" in receipt, receipt
    assert "Already queued" not in receipt, receipt
    assert f"{lane} candidate {head} against {base}" in receipt, receipt
    assert f"@{reviewer} must verify and reconcile" in receipt, receipt
    assert not remote.writes(), remote.calls
    assert ("GET", remote.comments_path, None) in remote.calls

for lane in ("scope", "implementation", "completion"):
    remote = joined_remote(lane)
    assert remote.review() == f"Queued PR #7 for {lane} review"
    assert ("GET", remote.prefix + "/git/blobs/" + plan_sha, None) in remote.calls
    assert len(remote.comments) == 1
    assert remote.pr["labels"] == [{"name": policy.review_label}]
    body = remote.comments[0]["body"]
    assert f"**{lane} review queue**" in body
    assert "Accountable review owner: @nested-reviewer." in body
    assert f"Review exact candidate {review_head} against {base}" in body
    assert "not approved for merge" in body
    assert remote.writes() == [
        ("POST", remote.issue_path + "/labels", {"labels": [policy.review_label]}),
        ("POST", remote.issue_path + "/comments", {"body": body})]
    assert all(path.startswith(remote.prefix + "/") or path == remote.prefix
               for _, path, _ in remote.calls)
    remote.calls.clear()
    repeat = remote.review()
    assert f"Already queued for {lane} review; matching acknowledgement" in repeat, repeat
    assert review_head in repeat and base in repeat and "@nested-reviewer" in repeat
    assert not remote.writes() and len(remote.comments) == 1
    assert ("GET", remote.comments_path, None) in remote.calls
    print("R-F4 nested routed", lane, nested.repository, project.ref, plan_sha,
          base, review_head, git(repo, "rev-parse", review_head + "^{tree}"))

# R-F1: a case-insensitive self reviewer is unresolved, including with a label.
for labels in ([], [{"name": policy.review_label}]):
    remote = joined_remote("implementation", replace(policy, reviewer="TRUSTED"))
    remote.pr["labels"] = labels
    assert "independent reviewer required" in remote.review()
    assert not remote.writes() and not remote.comments

# R-F2: label succeeds, acknowledgement fails; retry reports the unresolved
# exact candidate without duplicating effects or treating the label as proof.
remote = joined_remote("implementation")
remote.comment_error = 500
try:
    remote.review()
except HTTPError as exc:
    assert exc.code == 500 and exc.url == remote.issue_path + "/comments"
else:
    raise AssertionError("acknowledgement failure not surfaced")
assert remote.pr["labels"] == [{"name": policy.review_label}]
assert not remote.comments
assert [path for _, path, _ in remote.writes()] == [
    remote.issue_path + "/labels", remote.issue_path + "/comments"]
remote.comment_error = None
remote.calls.clear()
assert_incomplete(remote, "implementation", review_head, policy.reviewer)
assert not remote.comments

# Existing acknowledgement must bind exact head, lane and reviewer, not just
# PR number or queue label. The alternate head is the original CA-6 real Git
# candidate (documentation edit), never a fabricated commit or tree.
for changed in ("head", "lane", "reviewer"):
    remote = joined_remote("implementation")
    assert remote.review() == "Queued PR #7 for implementation review"
    old = copy.deepcopy(remote.comments)
    lane, candidate, reviewer = "implementation", review_head, policy.reviewer
    if changed == "head":
        candidate = heads[nested.repository_id]
        remote.pr["head"].update(sha=candidate, ref="task/CA-6-fixture")
        remote.responses[remote.files_path] = reader.responses[reader.files_path]
    elif changed == "lane":
        lane = "completion"
        remote.pr["body"] = review_body(lane)
    else:
        reviewer = "other-reviewer"
        remote.policy = replace(policy, reviewer=reviewer)
    remote.calls.clear()
    assert_incomplete(remote, lane, candidate, reviewer)
    assert remote.comments == old

# Reject a candidate's claimed ownership and a different repository's event.
remote = joined_remote("implementation")
remote.pr["user"]["login"] = "not-owner"
assert "Not an eligible" in remote.review()
assert not remote.writes() and not remote.comments
remote = joined_remote("implementation")
piece_policy = IntakePolicy(piece, reviewer="editorial-reviewer")
try:
    remote.review(event(piece_policy, review=True))
except EvidenceError as exc:
    assert str(exc) == "event repository differs from configured target"
else:
    raise AssertionError("wrong repository review event not refused")
assert not remote.calls

# Marketing-style root declares only a single-file piece kind, not a project
# pack. Test both explicit review opt-in attempts, including the actual kind.
assert {str(r.ref) for r in piece.records.records} == {"piece:astrid-extension-showcase"}
assert not any(k.pack for k in piece.workspace.record_kinds)
for kind in ("project", "piece"):
    try:
        IntakePolicy(piece, review_enabled=True, project_kind=kind, reviewer="editorial-reviewer")
    except EvidenceError as exc:
        assert str(exc) == "invalid review pack or label policy"
    else:
        raise AssertionError("piece-only workspace accepted project review opt-in")
piece_reader = readers[piece.repository_id]
before = len(piece_reader.calls)
assert route_event(piece_policy, event(piece_policy, review=True),
                   request=piece_reader) == "Review intake disabled"
assert len(piece_reader.calls) == before
assert all(m == "GET" for r in readers.values() for m, _ in r.calls)
print("R-F4 nested independent reviewer and exact acknowledgement controls;"
      " root piece-only review opt-in refused; disabled route made no calls;"
      " wrong repository refused before transport")

for target in targets:
    repo = repositories[target.repository_id]
    assert git(repo, "rev-parse", "HEAD") == target.source_commit
    assert not git(repo, "status", "--porcelain", "--untracked-files=all")
print("CA-6 two independent targets; equal PR numbers preserved; failed gate and revocation isolated; writes refused")
"""

# Use the actual installed foundation preview/apply interface only for a
# reviewed scratch front-door edit. Never apply the CA-4 workflow caller.
ADOPT = """
import hashlib, json, subprocess, sys
from pathlib import Path
import otto
from otto.cli import _setup_package, _setup_observe, preview_setup, apply_setup
assert Path(otto.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
repo = Path(sys.argv[1]).resolve()
path = "dev/agent/start.md"
front = repo / path
original = front.read_bytes()
expected_blob = sys.argv[2]
assert hashlib.sha1(b"blob " + str(len(original)).encode() + b"\\0" + original).hexdigest() == expected_blob
starter = Path(otto.__file__).resolve().parent / "starter/agent/start.md"
def region(raw):
    start, stop = b"## Get the guidance\\n", b"## The rules also apply to non-code work\\n"
    assert raw.count(start) == raw.count(stop) == 1
    i, j = raw.index(start), raw.index(stop)
    assert i < j
    return raw[i:j]
desired = original.replace(region(original), region(starter.read_bytes()), 1)
assert desired != original
assert desired.split(b"## Get the guidance\\n")[0] == original.split(b"## Get the guidance\\n")[0]
assert desired.split(b"## The rules also apply to non-code work\\n")[1] == original.split(b"## The rules also apply to non-code work\\n")[1]
def git(*args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
package = _setup_package()
assert package["qualification"] == "candidate" and package["declared_pin"] is None
options = dict(owner="README.md", intake="agent/triage.md", package=package,
               context={"rehearsal": "CA-6 scratch only; no live authority or pin"},
               reviewed_updates={path: {"before": _setup_observe(front),
                   "owner": "scratch local front door", "authority": "CA-6 rehearsal only"}})
files = {path: desired}
preview = preview_setup(repo, repo / "dev", files, **options)
assert not preview["refusals"], preview["refusals"]
assert [(e["path"], e["state"]) for e in preview["effects"]] == [(path, "update")]
assert front.read_bytes() == original and not git("status", "--porcelain", "--untracked-files=all")
print("CA-6 exact dry-run effect", json.dumps(preview["effects"], sort_keys=True))
print("CA-6 preview", preview["preview_id"])
applied = apply_setup(repo, repo / "dev", files, preview_id=preview["preview_id"], **options)
assert applied["status"] == "applied", applied
assert applied["completed"] == [path] and not applied["preservation_changes"]
assert front.read_bytes() == desired
assert git("diff", "--name-only", "HEAD") == path
print("CA-6 applied scratch delta", git("diff", "--", path))
second = preview_setup(repo, repo / "dev", files, **options)
assert [(e["path"], e["state"]) for e in second["effects"]] == [(path, "unchanged")]
repeat = apply_setup(repo, repo / "dev", files, preview_id=second["preview_id"], **options)
assert repeat["status"] == "no-op" and not repeat["completed"] and not repeat["preservation_changes"], repeat
assert front.read_bytes() == desired and git("diff", "--name-only", "HEAD") == path
print("CA-6 second run no-op", second["preview_id"])
# Restore only the observed scratch target, only while the intended bytes
# remain. Git metadata, project records, external refs and boards are untouched.
assert front.read_bytes() == desired
git("restore", "--source=HEAD", "--worktree", "--", path)
assert front.read_bytes() == original and not git("status", "--porcelain", "--untracked-files=all")
print("CA-6 selected rollback restored original bytes")
"""


class InstalledContributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory(prefix="otto-ca6-")
        cls.addClassCleanup(directory.cleanup)
        cls.scratch = Path(directory.name).resolve()
        cls.env = dict(os.environ)
        for key in ("PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_USER",
                    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            cls.env.pop(key, None)
        cls.env.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1",
                       PIP_DISABLE_PIP_VERSION_CHECK="1",
                       GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
                       GIT_CONFIG_GLOBAL=os.devnull, SOURCE_DATE_EPOCH="1700000000")

        def command(*args, cwd=cls.scratch):
            result = subprocess.run([str(x) for x in args], cwd=cwd, env=cls.env,
                                    capture_output=True, timeout=600, check=False)
            if result.returncode:
                raise AssertionError(f"{args}: exit {result.returncode}\n"
                                     f"{result.stdout.decode(errors='replace')}\n"
                                     f"{result.stderr.decode(errors='replace')}")
            return result.stdout

        cls.command = staticmethod(command)
        cls.head = command("git", "-C", SOURCE, "rev-parse", "HEAD").decode().strip()
        cls.tree = command("git", "-C", SOURCE, "rev-parse", "HEAD^{tree}").decode().strip()
        command("git", "-C", SOURCE, "diff", "--quiet", "HEAD", "--",
                "otto", "guidance", "templates", "docs", "pyproject.toml", "README.md",
                "LICENSE", "tests", ".github", "dev")
        archive = command("git", "-C", SOURCE, "archive", "--format=tar", cls.head)
        cls.checkout = cls.scratch / "exact-source"
        cls.checkout.mkdir()
        with tarfile.open(fileobj=BytesIO(archive)) as tar:
            tar.extractall(cls.checkout, filter="data")
        cls.wheelhouse = cls.scratch / "wheelhouse"
        cls.wheelhouse.mkdir()
        cls.venv = cls.scratch / "venv"
        venv.EnvBuilder(with_pip=True).create(cls.venv)
        scripts = cls.venv / ("Scripts" if os.name == "nt" else "bin")
        cls.python = scripts / ("python.exe" if os.name == "nt" else "python")
        cls.otto = scripts / ("otto.exe" if os.name == "nt" else "otto")
        # No package index access: the proof host must already have the
        # project's build backend and wheel tooling installed.
        cls.wheels = {}
        for variant in ("candidate", "predecessor"):
            build = cls.scratch / variant
            build.mkdir()
            for filename in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copyfile(cls.checkout / filename, build / filename)
            for folder in ("otto", "templates", "guidance", "docs"):
                shutil.copytree(cls.checkout / folder, build / folder)
            version_path = build / "otto/__init__.py"
            original = version_path.read_text(encoding="utf-8")
            versions = re.findall(r'^__version__ = "([^"]+)"$', original, re.M)
            if len(versions) != 1:
                raise AssertionError("candidate version unavailable")
            version = versions[0]
            if variant == "predecessor":
                version_path.write_text(original.replace(f'"{version}"', f'"{OLD_VERSION}"'),
                                        encoding="utf-8")
                stream = build / "guidance/workstreams/queue-sweep.md"
                with stream.open("ab") as out:
                    out.write(("\n" + MARKER + "\n").encode())
                version = OLD_VERSION
            command(sys.executable, "-m", "pip", "wheel", "--no-build-isolation", "--no-index",
                    "--no-deps", "--wheel-dir", cls.wheelhouse, build)
            wheels = list(cls.wheelhouse.glob(f"banodoco_otto-{version}-*.whl"))
            if len(wheels) != 1:
                raise AssertionError(wheels)
            wheel = wheels[0]
            digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
            cls.wheels[variant] = (version, wheel, digest)
            print(f"CA-6 source={cls.head} tree={cls.tree} {variant} wheel={wheel.name} sha256={digest}")

    def install(self, variant):
        version, wheel, digest = self.wheels[variant]
        self.assertEqual(hashlib.sha256(wheel.read_bytes()).hexdigest(), digest)
        pin = self.scratch / "requirements.txt"
        pin.write_text(f"banodoco-otto=={version} --hash=sha256:{digest}\n", encoding="utf-8")
        self.command(self.python, "-m", "pip", "install", "--no-index", "--no-deps",
                     "--require-hashes", "--find-links", self.wheelhouse, "--force-reinstall", "-r", pin)
        self.assertEqual(self.command(self.otto, "--version").decode().strip(), "otto " + version)
        probe = ("import importlib.metadata, otto, sys; from pathlib import Path; "
                 "from otto.packs.delivery import contribution, contribution_intake, contribution_setup, contribution_auto_merge; "
                 "from otto.templates import PACKAGE_ROOT; "
                 "assert importlib.metadata.version('banodoco-otto') == otto.__version__; "
                 "assert all(Path(m.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()) "
                 "for m in (otto, contribution, contribution_intake, contribution_setup, contribution_auto_merge)); "
                 "assert PACKAGE_ROOT.resolve().is_relative_to(Path(sys.prefix).resolve()); "
                 "print(PACKAGE_ROOT / 'guidance/workstreams/queue-sweep.md')")
        located = Path(self.command(self.python, "-I", "-c", probe).decode().strip())
        self.assertTrue(located.is_relative_to(self.venv.resolve()))
        return located.read_bytes()

    def tracked(self, repo):
        # The clean scratch clone is the only venue for this manifest.
        names = self.command("git", "-C", repo, "ls-files", "-z").decode().split("\0")
        result = {}
        for name in filter(None, names):
            path = repo / name
            if path.is_symlink():
                result[name] = ["link", os.readlink(path)]
            else:
                result[name] = ["file", stat.S_IMODE(path.stat().st_mode),
                                hashlib.sha256(path.read_bytes()).hexdigest()]
        return result

    def test_installed_contribution_and_clean_upgrade(self):
        older = self.install("predecessor")
        self.assertIn(MARKER.encode(), older)
        candidate = self.install("candidate")
        self.assertNotEqual(candidate, older)
        self.assertNotIn(MARKER.encode(), candidate)
        self.assertEqual(candidate, (self.checkout / "guidance/workstreams/queue-sweep.md").read_bytes())
        # Existing contribution fixtures (including failure, race, gate, and
        # literal workflow checks) run as-is using the actual installed wheel.
        print(self.command(self.python, "-I", "-c", INSTALLED_CONTROLS,
                           self.checkout / "tests", *MODULES).decode())
        joined = self.scratch / "joined"
        joined.mkdir()
        print(self.command(self.python, "-I", "-c", JOINED, self.checkout / "tests", joined).decode())
        # Exercise the candidate catalogue on a second copy, preserving
        # the exact export and the separate current-dev adoption proof.
        dev_pin = (self.checkout / "dev/otto.toml").read_bytes()
        consumer = shutil.copytree(self.checkout, self.scratch / "consumer", symlinks=True)
        dev = consumer / "dev"
        prepare_candidate_dev(dev)
        candidate_pin = (dev / "otto.toml").read_bytes()
        for root in (dev, consumer / "tests/fixtures/marketing"):
            self.command(self.otto, "--root", root, "skills", "build")
            self.command(self.otto, "--root", root, "views", "generate")
            self.command(self.otto, "--root", root, "check")
        # Compact is a declaration/pipeline specimen, not a complete project
        # pack; use its existing read-only positive control, not a new
        # assertion that the deliberately partial corpus passes all checks.
        compact = self.checkout / "tests/fixtures/compact"
        self.assertEqual(self.command(self.otto, "--root", compact, "pipeline", "list"),
                         b"editorial\npitching\n")
        for pipeline in ("editorial", "pitching"):
            self.assertIn(b"project:launch-note", self.command(
                self.otto, "--root", compact, "pipeline", "show", pipeline, "project:launch-note"))
        for action in ("list", "coverage"):
            print(self.command(self.otto, "--root", dev, "agent-test", action).decode())
        self.assertIn(b"Sweep the contribution queue",
                      self.command(self.otto, "--root", dev, "guidance", "show", STREAM))
        self.assertEqual((dev / "otto.toml").read_bytes(), candidate_pin)
        self.assertEqual((self.checkout / "dev/otto.toml").read_bytes(), dev_pin)

    def test_current_dev_scratch_adoption(self):
        source, head = os.environ.get("OTTO_CA6_ADOPTION_SOURCE"), os.environ.get("OTTO_CA6_ADOPTION_HEAD")
        if not source and not head:
            self.skipTest("current-dev rehearsal requires explicit verified main clone source and SHA")
        self.assertTrue(source and head and re.fullmatch(r"[0-9a-f]{40}", head))
        source = Path(source).resolve(strict=True)
        self.assertEqual(self.command("git", "-C", source, "rev-parse", "refs/remotes/origin/main")
                         .decode().strip(), head, "refresh and verify actual upstream main first")
        clone = self.scratch / "current-dev"
        self.command("git", "clone", "--no-hardlinks", "--no-checkout", source, clone)
        self.command("git", "-C", clone, "checkout", "--detach", head)
        self.assertEqual(self.command("git", "-C", clone, "rev-parse", "HEAD").decode().strip(), head)
        tree = self.command("git", "-C", clone, "rev-parse", "HEAD^{tree}").decode().strip()
        self.assertFalse(self.command("git", "-C", clone, "status", "--porcelain", "--untracked-files=all"))
        baseline = self.tracked(clone)
        print("CA-6 current dev source", head, tree)
        print("CA-6 preservation manifest (tracked dev paths; all tracked files compared)",
              json.dumps({p: v for p, v in baseline.items() if p.startswith("dev/")}, sort_keys=True))
        front = "dev/agent/start.md"
        self.assertEqual(self.command("git", "-C", clone, "hash-object", front).decode().strip(),
                         OLD_FRONT_DOOR_BLOB, "local front door changed: obtain a fresh reviewed delta")
        root = clone / "dev"
        self.install("predecessor")
        self.assertIn(MARKER.encode(), self.command(self.otto, "--root", root, "guidance", "show", STREAM))
        self.install("candidate")
        current = self.command(self.otto, "--root", root, "guidance", "show", STREAM)
        self.assertNotIn(MARKER.encode(), current)
        self.assertIn(b"Sweep the contribution queue", current)
        self.assertEqual(baseline, self.tracked(clone), "package upgrade altered authored workspace")
        print(self.command(self.python, "-I", "-c", ADOPT, clone, OLD_FRONT_DOOR_BLOB).decode())
        self.assertEqual(baseline, self.tracked(clone))
        self.assertFalse(self.command("git", "-C", clone, "status", "--porcelain", "--untracked-files=all"))
        for action in ("list", "coverage"):
            print(self.command(self.otto, "--root", root, "agent-test", action).decode())
        self.assertEqual(baseline, self.tracked(clone), "read-only runner altered tracked files")
        self.assertFalse(self.command("git", "-C", clone, "status", "--porcelain", "--untracked-files=all"))


if __name__ == "__main__":
    unittest.main()
