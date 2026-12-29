"""Isolated CA-2 combined-policy and GET-only transport tests.

Every repository, tree, permission and API response below is fabricated.
The fixture shapes correspond to nested Otto and Marketing's distinct piece
record; neither workspace, adapter, credential nor remote is opened.
"""
import base64
import copy
from dataclasses import replace
import hashlib
from pathlib import Path
import unittest

from otto.config import DeclarationSourceMap, Workspace, WorkspaceConfig
from otto.core.workspace import RecordKind
from otto.packs.delivery.contribution import EvidenceError, Target, decide, file_inventory, inventory, _pages
from otto.ids import IdPolicy, RecordRef, SourceLocation
from otto.core.records import Record
from otto.records import RecordBatch


BASE = "a" * 40
HEAD = "b" * 40
BASE_TREE = "c" * 40
HEAD_TREE = "d" * 40
DECLARATION = "e" * 40
DOC = "# Guide\n\n## Editorial\n\nOld wording.\n\n## Authority\n\nUnchanged.\n"
EDIT = DOC.replace("Old wording.", "New wording.")
DOC_PATH = "docs/guide.md"


def git_blob(text):
    raw = text.encode("utf-8")
    sha = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    return sha, {"sha": sha, "encoding": "base64",
                 "content": base64.b64encode(raw).decode("ascii"), "size": len(raw)}


def entry(text, mode="100644"):
    return mode, "blob", git_blob(text)[0]


def fixture(*, marketing=False, rules=None):
    root = Path("/trusted")
    paths = {name: root / path for name, path in {
        "agent": "agent", "skills_output": ".generated/skills",
        "projects": "projects", "releases": "releases",
    }.items()}
    if marketing:
        # Shape from astrid-marketing@c05b6c7, not its live workspace.
        kinds = (RecordKind("piece", "projects", ("*/README.md",)),
                 RecordKind("project", "projects", ("*/plan.md",), pack=True))
        ids = {"piece": IdPolicy("slug", "parent"), "project": IdPolicy("slug", "parent")}
        ref = RecordRef("piece", "astrid-extension-showcase")
        source = "projects/astrid-extension-showcase/README.md"
        name, rid, prefix, refname = "example/marketing", 42, ".", "editorial/review"
    else:
        kinds = (RecordKind("project", "projects", ("*/plan.md",), pack=True),
                 RecordKind("release", "releases", ("*.md",)))
        ids = {"project": IdPolicy("slug", "parent"), "release": IdPolicy("slug", "stem")}
        ref = RecordRef("project", "contribution-automation")
        source = "projects/contribution-automation/plan.md"
        name, rid, prefix, refname = "example/nested", 41, "dev", "main"
    records = [Record(ref, SourceLocation(source, 1))]
    sources = {kind.name: () for kind in kinds}
    sources[ref.kind] = (source,)
    if not marketing:
        release = "releases/workspace-delivery.md"
        sources["release"] = (release,)
        records.append(Record(RecordRef("release", "workspace-delivery"), SourceLocation(release, 1)))
    workspace = Workspace(root, WorkspaceConfig("fixture", "fixture-", paths, ids, kinds, ()),
                          DeclarationSourceMap("otto.toml", {(): 1}), sources)
    return Target(rid, name, refname, BASE, DECLARATION, prefix,
                  workspace, RecordBatch(tuple(records)), rules if rules is not None else {
                      DOC_PATH: ("Editorial",)
                  })


def repository(target):
    return {"id": target.repository_id, "full_name": target.repository}


def pull(target, count=1, **overrides):
    data = {"number": 7, "node_id": "PR_7", "state": "open", "draft": False,
            "user": {"id": 123, "login": "trusted", "type": "User"},
            "author_association": "CONTRIBUTOR", "labels": [], "body": None,
            "changed_files": count, "auto_merge": None, "updated_at": "snapshot",
            "base": {"repo": repository(target), "ref": target.base_ref, "sha": BASE},
            "head": {"repo": repository(target), "ref": "task/CA-2", "sha": HEAD}}
    data.update(overrides)
    return data


def permission(role="write"):
    return {"user": {"id": 123, "login": "trusted"}, "permission": role}


def changed(target, old_path=DOC_PATH, new_path=None, before=DOC, after=EDIT):
    new_path = target.repo_path(new_path or old_path)
    old_path = target.repo_path(old_path)
    declaration = {target.repo_path("otto.toml"): ("100644", "blob", DECLARATION)}
    base, head = {**declaration, old_path: entry(before)}, {**declaration, new_path: entry(after)}
    f = {"filename": new_path, "status": "modified" if old_path == new_path else "renamed",
         "sha": git_blob(after)[0]}
    if old_path != new_path:
        f["previous_filename"] = old_path
    return base, head, [f]


def evaluate(target, *, old_path=DOC_PATH, new_path=None, before=DOC, after=EDIT,
             pr=None, auth=None, adjust=None):
    base, head, files = changed(target, old_path, new_path, before, after)
    if adjust:
        adjust(base, head, files)
    texts = {git_blob(text)[0]: text for text in (before, after)}
    return decide(target, pr if pr is not None else pull(target),
                  auth if auth is not None else permission(), files, base, head,
                  texts.__getitem__, texts.__getitem__)


def tree_response(sha, entries):
    result = []
    directories = set()
    for path, (mode, kind, object_sha) in entries.items():
        parts = path.split("/")
        directories.update("/".join(parts[:i]) for i in range(1, len(parts)))
        result.append({"path": path, "mode": mode, "type": kind, "sha": object_sha})
    result += [{"path": path, "mode": "040000", "type": "tree", "sha": "f" * 40}
               for path in sorted(directories)]
    return {"sha": sha, "truncated": False, "tree": result}


class FakeRead:
    """No fallback; unexpected endpoints and any non-GET fail the test."""
    def __init__(self, target):
        self.target = target
        self.calls = []
        prefix = "/repos/" + target.repository
        self.prefix = prefix
        self.pr_path = prefix + "/pulls/7"
        self.permission_path = prefix + "/collaborators/trusted/permission"
        self.destination_path = prefix + "/git/ref/heads/" + target.base_ref
        self.pr = pull(target)
        base, head, files = changed(target)
        self.files_path = self.pr_path + "/files?per_page=100&page=1"
        self.reviews_path = self.pr_path + "/reviews?per_page=100&page=1"
        self.checks_path = prefix + "/commits/" + HEAD + "/check-runs?filter=all&per_page=100&page=1"
        self.status_path = prefix + "/commits/" + HEAD + "/status?per_page=100&page=1"
        self.list_path = prefix + "/pulls?state=open&per_page=100&page=1"
        self.responses = {
            prefix: repository(target),
            self.list_path: [self.pr],
            self.pr_path: self.pr,
            self.permission_path: permission(),
            self.destination_path: {"ref": "refs/heads/" + target.base_ref,
                                    "object": {"type": "commit", "sha": target.source_commit}},
            self.files_path: files,
            prefix + "/git/commits/" + BASE: {"sha": BASE, "tree": {"sha": BASE_TREE}},
            prefix + "/git/commits/" + HEAD: {"sha": HEAD, "tree": {"sha": HEAD_TREE}},
            prefix + "/git/trees/" + BASE_TREE + "?recursive=1": tree_response(BASE_TREE, base),
            prefix + "/git/trees/" + HEAD_TREE + "?recursive=1": tree_response(HEAD_TREE, head),
            self.reviews_path: [],
            self.checks_path: {"total_count": 0, "check_runs": []},
            self.status_path: {"sha": HEAD, "total_count": 0, "statuses": []},
        }
        for text in (DOC, EDIT):
            sha, blob = git_blob(text)
            self.responses[prefix + "/git/blobs/" + sha] = blob
        self.sequences = {}

    def __call__(self, method, endpoint):
        assert method == "GET", (method, endpoint)
        self.calls.append((method, endpoint))
        if endpoint in self.sequences:
            result = self.sequences[endpoint].pop(0)
        else:
            assert endpoint in self.responses, endpoint
            result = self.responses[endpoint]
        if isinstance(result, Exception):
            raise result
        return copy.deepcopy(result)


class CombinedPolicyTests(unittest.TestCase):
    def test_explicit_nested_document_eligible_read_only(self):
        target = fixture()
        self.assertEqual(evaluate(target), (None, ()))
        self.assertEqual(target.repo_path(DOC_PATH), "dev/docs/guide.md")
        self.assertEqual(str(target.records.records[0].ref), "project:contribution-automation")
        self.assertEqual(target.base_ref, "main")

    def test_every_rounds_file_is_held_despite_an_editorial_rule(self):
        rounds = "projects/contribution-automation/rounds.md"
        live = "projects/contribution-automation/rounds-live.md"
        target = fixture(rules={rounds: ("Editorial",), live: ("Editorial",)})
        for path in (rounds, live):
            with self.subTest(path=path):
                reason, refs = evaluate(target, old_path=path)
                self.assertEqual(reason, "source or pack authority document held")
                self.assertEqual(refs, ())

    def test_marketing_piece_id_and_local_fields_held(self):
        target = fixture(marketing=True, rules={
            "projects/astrid-extension-showcase/README.md": ("Posts",),
        })
        path = "projects/astrid-extension-showcase/README.md"
        before = "# Astrid extension showcase\n\n**Owner:** POM\n\n## Posts\n\n| Channel | Status | Approved by |\n| --- | --- | --- |\n| astrid-x | draft | — |\n"
        after = before.replace("draft | —", "approved | POM")
        reason, refs = evaluate(target, old_path=path, before=before, after=after)
        self.assertIn("authority record held", reason)
        self.assertEqual(refs, (RecordRef("piece", "astrid-extension-showcase"),))
        self.assertEqual(target.base_ref, "editorial/review")
        self.assertEqual(target.repo_path(path), path)
        self.assertIsNotNone(evaluate(target, old_path="projects/astrid-extension-showcase/src/director.js")[0])

    def test_exact_repository_branch_and_source(self):
        target = fixture(marketing=True)
        for key, value in (("ref", "main"), ("sha", "9" * 40),
                           ("repo", {"id": 41, "full_name": target.repository}),
                           ("repo", {"id": target.repository_id, "full_name": "example/other"})):
            with self.subTest(key=key, value=value):
                pr = pull(target)
                pr["base"][key] = value
                self.assertIsNotNone(evaluate(target, pr=pr)[0])
        self.assertEqual(evaluate(target), (None, ()))
        pr = pull(target)
        pr["head"]["sha"] = "HEAD"
        with self.assertRaises(EvidenceError):
            evaluate(target, pr=pr)

    def test_permission_mismatch_and_revocation(self):
        target = fixture()
        self.assertIn("write access", evaluate(target, auth=permission("read"))[0])
        self.assertIn("write access", evaluate(target, auth=permission("none"))[0])
        for bad in ({"user": {"id": 999, "login": "trusted"}, "permission": "write"},
                    {"user": {"id": True, "login": "trusted"}, "permission": "write"},
                    {"user": {"id": 123, "login": "other"}, "permission": "admin"},
                    permission("maintain"), {}):
            with self.subTest(bad=bad), self.assertRaisesRegex(EvidenceError, "permission"):
                evaluate(target, auth=bad)

    def test_missing_duplicate_and_ambiguous_rename_paths(self):
        with self.assertRaisesRegex(EvidenceError, "incomplete"):
            file_inventory([[{"filename": "docs/x.md"}]], 2)
        with self.assertRaisesRegex(EvidenceError, "incomplete"):
            file_inventory([[{"filename": "docs/x.md"}], [{"filename": "docs/x.md"}]], 2)
        with self.assertRaisesRegex(EvidenceError, "missing rename source"):
            file_inventory([[{"filename": "docs/x.md", "status": "renamed"}]], 1)
        with self.assertRaisesRegex(EvidenceError, "ambiguous"):
            file_inventory([[{"filename": "docs/x.md", "status": "renamed", "previous_filename": "docs/y.md"},
                             {"filename": "docs/y.md"}]], 2)
        for path in ("../docs/x.md", "docs//x.md", "docs/../x.md", "docs\\x.md", "/docs/x.md", None):
            with self.subTest(path=path), self.assertRaisesRegex(EvidenceError, "non-canonical"):
                file_inventory([[{"filename": path}]], 1)

    def test_rename_requires_both_explicit_same_class_paths(self):
        target = fixture(rules={DOC_PATH: ("Editorial",), "docs/new.md": ("Editorial",)})
        self.assertEqual(evaluate(target, new_path="docs/new.md"), (None, ()))
        for new_path in ("docs/unknown.md", "projects/new.md", "scripts/new.py"):
            with self.subTest(path=new_path):
                self.assertIsNotNone(evaluate(target, new_path=new_path)[0])
        other = fixture(rules={DOC_PATH: ("Editorial",), "docs/new.md": ("Authority",)})
        self.assertIsNotNone(evaluate(other, new_path="docs/new.md")[0])

    def test_candidate_declaration_never_selects_policy(self):
        target = fixture()
        base, head, files = changed(target)
        path = target.repo_path("otto.toml")
        head[path] = ("100644", "blob", "9" * 40)
        files.append({"filename": path, "status": "modified", "sha": "9" * 40})
        def forbidden(_):
            self.fail("candidate policy blob must not be read")
        reason, _ = decide(target, pull(target, count=2), permission(), files, base, head,
                           forbidden, forbidden)
        self.assertEqual(reason, "candidate changes trusted declaration")
        self.assertIsNotNone(evaluate(target, old_path="projects/contribution-automation/scripts/workspace.py")[0])
        base[path] = ("100644", "blob", "8" * 40)
        reason, _ = decide(target, pull(target, count=2), permission(), files, base, head,
                           forbidden, forbidden)
        self.assertEqual(reason, "trusted declaration blob mismatch")

    def test_missing_patch_uses_exact_blob_and_outside_edit_refused(self):
        self.assertEqual(evaluate(fixture()), (None, ()))  # no API patch in the fixture
        for after in (EDIT.replace("Unchanged.", "Changed."),
                      EDIT.replace("New wording.", "**Owner:** other"),
                      EDIT.replace("New wording.", "| Approved by | other |"),
                      EDIT.replace("## Authority", "## Editorial")):
            with self.subTest(after=after):
                try:
                    reason, _ = evaluate(fixture(), after=after)
                except EvidenceError:
                    continue
                self.assertIsNotNone(reason)

    def test_modes_and_blob_identity_fail_closed(self):
        for mode in ("100755", "120000"):
            def adjust(base, head, files):
                head[files[0]["filename"]] = entry(EDIT, mode)
            with self.subTest(mode=mode), self.assertRaisesRegex(EvidenceError, "ordinary"):
                evaluate(fixture(), adjust=adjust)
        def wrong_sha(base, head, files):
            files[0]["sha"] = "9" * 40
        self.assertIn("identity mismatch", evaluate(fixture(), adjust=wrong_sha)[0])
        target = fixture()
        base, head, files = changed(target)
        with self.assertRaisesRegex(EvidenceError, "blob content mismatch"):
            decide(target, pull(target), permission(), files, base, head,
                   lambda sha: "not the blob", lambda sha: EDIT)

    def test_complete_tree_delta_and_exact_nested_path(self):
        target = fixture()
        def extra(base, head, files):
            head["dev/scripts/hidden.py"] = entry("hidden")
        self.assertIn("exact tree delta", evaluate(target, adjust=extra)[0])
        base, head, files = changed(target)
        old = files[0]["filename"]
        files[0]["filename"] = DOC_PATH
        head[DOC_PATH] = head.pop(old)
        reason, _ = decide(target, pull(target), permission(), files, base, head, lambda _: DOC, lambda _: EDIT)
        self.assertIn("outside configured workspace", reason)

    def test_release_authority_and_legacy_positive_dispositions(self):
        target = fixture()
        path = "releases/workspace-delivery.md"
        before = "# Release\n\n**State:** Draft\n\n## Approach\n\nOld.\n\n## Included plans\n"
        self.assertEqual(evaluate(target, old_path=path, before=before,
                                  after=before.replace("Draft", "Final"))[0],
                         "release brief changes **State:**")
        for after in (before.replace("Old.", "New."),
                      before.replace("Old.", "| repo | branch | issue |")):
            self.assertIn("authority record held", evaluate(target, old_path=path, before=before, after=after)[0])
        self.assertIsNotNone(evaluate(target, old_path="projects/a.md")[0])
        self.assertIsNotNone(evaluate(target, old_path="releases/workspace-delivery/briefs/green.md")[0])

    def test_draft_exact_holds_and_no_association_override(self):
        target = fixture()
        for changes, expected in (({"draft": True}, "draft pull request"),
                                  ({"labels": [{"name": "hold"}]}, "hold label"),
                                  ({"body": "Owner decision needed"}, "Owner decision needed in body")):
            with self.subTest(changes=changes):
                self.assertEqual(evaluate(target, pr=pull(target, **changes))[0], expected)
        self.assertIsNone(evaluate(target, pr=pull(target, labels=[{"name": "Hold"}]))[0])
        self.assertIsNotNone(evaluate(target, pr=pull(target, author_association="OWNER"),
                                      auth=permission("read"))[0])


class InventoryTests(unittest.TestCase):
    def test_exact_dry_run_no_mutation(self):
        target = fixture()
        transport = FakeRead(target)
        row = inventory([target], request=transport)[0]
        self.assertIsNone(row.error)
        decision = row.pulls[0]
        self.assertEqual(decision.status, "eligible")
        self.assertEqual(decision.identity.base_repository, (41, "example/nested"))
        self.assertEqual(decision.identity.head_sha, HEAD)
        self.assertIn("required checks", decision.reason)
        prefix = transport.prefix
        expected = [prefix, transport.list_path, transport.pr_path, prefix, transport.destination_path,
                    transport.permission_path, prefix,
                    transport.files_path,
                    prefix + "/git/commits/" + BASE,
                    prefix + "/git/trees/" + BASE_TREE + "?recursive=1",
                    prefix + "/git/commits/" + HEAD,
                    prefix + "/git/trees/" + HEAD_TREE + "?recursive=1",
                    prefix + "/git/blobs/" + git_blob(DOC)[0],
                    prefix + "/git/blobs/" + git_blob(EDIT)[0],
                    transport.reviews_path, transport.checks_path, transport.status_path,
                    transport.pr_path, transport.permission_path, prefix, transport.destination_path]
        self.assertEqual(transport.calls, [("GET", endpoint) for endpoint in expected])
        with self.assertRaisesRegex(EvidenceError, "read-only"):
            inventory([target], request=transport, dry_run=False)
        self.assertEqual(transport.calls, [("GET", endpoint) for endpoint in expected])

    def test_pagination_reads_terminal_and_refuses_incomplete(self):
        calls = []
        def get(endpoint):
            calls.append(endpoint)
            return [{"id": i} for i in range(100)] if endpoint.endswith("page=1") else [{"id": 100}]
        pages = _pages(get, "/files", cap=3)
        self.assertEqual([len(page) for page in pages], [100, 1])
        self.assertEqual(calls, ["/files?per_page=100&page=1", "/files?per_page=100&page=2"])
        with self.assertRaisesRegex(EvidenceError, "limit"):
            _pages(lambda _: [{}] * 100, "/files", cap=2)
        with self.assertRaisesRegex(EvidenceError, "incomplete"):
            _pages(lambda _: {"total_count": 3, "items": [{}]}, "/checks", cap=3, key="items")

    def test_repository_failure_isolated_and_transport_not_borrowed(self):
        first, second = fixture(), fixture(marketing=True)
        a, b = FakeRead(first), FakeRead(second)
        a.responses[a.prefix] = ValueError("not allowed")
        rows = inventory([first, second], transport_by_repository={41: a, 42: b})
        self.assertIn("read failed", rows[0].error)
        self.assertEqual(rows[0].pulls, ())
        self.assertIsNone(rows[1].error)
        self.assertEqual(rows[1].pulls[0].identity.base_ref, "editorial/review")
        self.assertEqual(rows[1].pulls[0].status, "eligible")
        self.assertEqual(a.calls, [("GET", a.prefix)])
        self.assertTrue(all(path.startswith(b.prefix) for _, path in b.calls))
        with self.assertRaisesRegex(EvidenceError, "mapping is incomplete"):
            inventory([first, second], transport_by_repository={41: a})
        with self.assertRaisesRegex(EvidenceError, "duplicate configured"):
            inventory([first, first], request=a)

    def test_stale_destination_ref_refuses_stable_pr_base(self):
        target = fixture()
        transport = FakeRead(target)
        transport.responses[transport.destination_path]["object"]["sha"] = "9" * 40
        result = inventory([target], request=transport)[0]
        self.assertIsNone(result.error)
        decision = result.pulls[0]
        self.assertEqual(decision.identity.base_repository, (41, "example/nested"))
        self.assertEqual(decision.identity.base_sha, target.source_commit)
        self.assertEqual(decision.status, "error")
        self.assertEqual(decision.reason, "trusted base branch moved or is unavailable")
        self.assertEqual(transport.calls, [
            ("GET", endpoint) for endpoint in
            (transport.prefix, transport.list_path, transport.pr_path,
             transport.prefix, transport.destination_path)
        ])

    def test_destination_ref_movement_isolated_from_second_repository(self):
        first, second = fixture(), fixture(marketing=True)
        a, b = FakeRead(first), FakeRead(second)
        current = copy.deepcopy(a.responses[a.destination_path])
        moved = copy.deepcopy(current)
        moved["object"]["sha"] = "9" * 40
        a.sequences[a.destination_path] = [current, moved]
        rows = inventory([first, second], transport_by_repository={41: a, 42: b})
        self.assertIsNone(rows[0].error)
        self.assertIsNone(rows[1].error)
        stale, independent = rows[0].pulls[0], rows[1].pulls[0]
        self.assertEqual(stale.identity.base_repository, (41, "example/nested"))
        self.assertEqual(stale.identity.base_sha, first.source_commit)
        self.assertEqual(stale.status, "error")
        self.assertEqual(stale.reason, "trusted base branch moved or is unavailable")
        self.assertEqual(a.calls.count(("GET", a.pr_path)), 2)
        self.assertEqual(a.calls.count(("GET", a.permission_path)), 2)
        self.assertEqual(a.calls.count(("GET", a.destination_path)), 2)
        self.assertEqual(a.calls[-1], ("GET", a.destination_path))
        self.assertEqual(a.sequences[a.destination_path], [])
        self.assertEqual(independent.identity.base_repository, (42, "example/marketing"))
        self.assertEqual(independent.identity.base_ref, "editorial/review")
        self.assertEqual(independent.identity.base_sha, second.source_commit)
        self.assertEqual(independent.status, "eligible")
        self.assertEqual(b.calls.count(("GET", b.destination_path)), 2)
        self.assertTrue(all(path.startswith(a.prefix + "/") or path == a.prefix
                            for _, path in a.calls))
        self.assertTrue(all(path.startswith(b.prefix + "/") or path == b.prefix
                            for _, path in b.calls))

    def test_destination_ref_requires_exact_branch_and_commit(self):
        target = fixture()
        for change in ({"ref": "refs/heads/other"},
                       {"object": {"type": "tag", "sha": target.source_commit}}):
            with self.subTest(change=change):
                transport = FakeRead(target)
                transport.responses[transport.destination_path].update(change)
                decision = inventory([target], request=transport)[0].pulls[0]
                self.assertEqual(decision.status, "error")
                self.assertEqual(decision.reason, "trusted base branch moved or is unavailable")

    def test_permission_and_snapshot_changes_are_visible(self):
        target = fixture()
        transport = FakeRead(target)
        transport.sequences[transport.permission_path] = [permission(), permission("none")]
        row = inventory([target], request=transport)[0].pulls[0]
        self.assertEqual(row.status, "error")
        self.assertIn("permission changed", row.reason)
        transport = FakeRead(target)
        latest = pull(target)
        latest["head"]["sha"] = "9" * 40
        transport.sequences[transport.pr_path] = [transport.pr, latest]
        row = inventory([target], request=transport)[0].pulls[0]
        self.assertEqual(row.status, "error")
        self.assertIn("PR changed", row.reason)

    def test_tree_truncation_and_blob_mismatch_hold(self):
        target = fixture()
        transport = FakeRead(target)
        key = transport.prefix + "/git/trees/" + HEAD_TREE + "?recursive=1"
        transport.responses[key]["truncated"] = True
        row = inventory([target], request=transport)[0].pulls[0]
        self.assertEqual(row.status, "error")
        self.assertIn("Git tree incomplete", row.reason)
        transport = FakeRead(target)
        key = transport.prefix + "/git/blobs/" + git_blob(EDIT)[0]
        transport.responses[key]["content"] = base64.b64encode(DOC.encode()).decode()
        transport.responses[key]["size"] = len(DOC.encode())
        row = inventory([target], request=transport)[0].pulls[0]
        self.assertEqual(row.status, "error")
        self.assertIn("blob content mismatch", row.reason)

    def test_current_review_and_check_failure_are_held_not_approval(self):
        target = fixture()
        transport = FakeRead(target)
        transport.responses[transport.reviews_path] = [
            {"id": 1, "state": "APPROVED", "commit_id": "9" * 40},
            {"id": 2, "state": "CHANGES_REQUESTED", "commit_id": HEAD},
        ]
        row = inventory([target], request=transport)[0].pulls[0]
        self.assertEqual(row.status, "held")
        self.assertIn("review requested changes", row.reason)
        self.assertEqual(row.reviews, (("1", "APPROVED", "9" * 40), ("2", "CHANGES_REQUESTED", HEAD)))
        transport = FakeRead(target)
        transport.responses[transport.checks_path] = {
            "total_count": 1, "check_runs": [
                {"id": 1, "head_sha": HEAD, "name": "required", "conclusion": "failure"}
            ]}
        row = inventory([target], request=transport)[0].pulls[0]
        self.assertEqual(row.status, "held")
        self.assertEqual(row.checks, (("required", "failure"),))
        transport = FakeRead(target)
        transport.responses[transport.status_path] = {
            "sha": HEAD, "total_count": 1, "statuses": [
                {"id": 1, "context": "legacy", "state": "pending"}
            ]}
        row = inventory([target], request=transport)[0].pulls[0]
        self.assertEqual(row.status, "held")
        self.assertEqual(row.checks, (("status:legacy", "pending"),))

    def test_list_detail_identity_and_duplicate_pr_refusal(self):
        target = fixture()
        transport = FakeRead(target)
        transport.responses[transport.list_path] = [transport.pr, transport.pr]
        row = inventory([target], request=transport)[0]
        self.assertIn("duplicate PR identity", row.error)
        self.assertEqual(row.pulls, ())
        transport = FakeRead(target)
        detail = pull(target)
        detail["base"]["ref"] = "other"
        transport.responses[transport.pr_path] = detail
        row = inventory([target], request=transport)[0].pulls[0]
        self.assertEqual(row.status, "error")
        self.assertIn("list and detail identities differ", row.reason)


if __name__ == "__main__":
    unittest.main()
