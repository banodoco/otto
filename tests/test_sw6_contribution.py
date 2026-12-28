"""SW-6 source rehearsal. All PRs, branch protections and effects live in memory."""
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from otto.packs.delivery import contribution_auto_merge as planning
from otto.core.workspace import ContributionConfig
from test_contribution import (
    BASE, BASE_TREE, DOC, EDIT, HEAD, HEAD_TREE, FakeRead, changed, fixture, permission, tree_response,
)
from test_contribution_setup import ACTOR, CHECKS, SETTINGS


# The positive fixture exercises an actual declared record (the project plan),
# not an undeclared editorial document: the promised record-only route (R1.5).
RECORD = "projects/contribution-automation/plan.md"
MERGED = "8" * 40
BOT = {"id": ACTOR.user_id, "login": ACTOR.login, "type": "Bot"}
FOREIGN = {"enabled_by": {"id": 901, "login": "other[bot]", "type": "Bot"}}


def activation(target, auto_merge):
    """Re-bind a fixture's workspace activation without changing its identity."""
    workspace = replace(target.workspace,
                        config=replace(target.workspace.config,
                                       contribution=ContributionConfig(auto_merge=auto_merge)))
    return replace(target, workspace=workspace)


class DisposableVenue:
    """A protected branch with provisional squash requests and atomic settlement.

    Competing changes affect the authoritative state, never the temporary
    request. Losing the race discards only this invocation's private proposal.
    """

    disposable = True
    actor = ACTOR
    settings = SETTINGS
    staged = None
    lose_ack = False
    lose_readback = False

    def __init__(self, path=RECORD, before=DOC, after=EDIT):
        self.target = activation(fixture(rules={path: ("Editorial",)}), True)
        self.reader = r = FakeRead(self.target)
        r.responses[r.prefix]["default_branch"] = "main"
        base, head, files = changed(self.target, old_path=path, before=before, after=after)
        r.responses[r.files_path] = files
        r.responses[r.prefix + "/git/trees/" + BASE_TREE + "?recursive=1"] = tree_response(BASE_TREE, base)
        r.responses[r.prefix + "/git/trees/" + HEAD_TREE + "?recursive=1"] = tree_response(HEAD_TREE, head)
        self.trees = {BASE: base, HEAD: head}
        self.checks = [{"id": i, "head_sha": HEAD, "name": name, "conclusion": "success",
                        "app": {"id": 10}} for i, name in enumerate(CHECKS, 1)]
        r.responses[r.checks_path] = {"total_count": len(CHECKS), "check_runs": self.checks}
        self.review = {"id": 1, "state": "APPROVED", "commit_id": HEAD, "user": {"id": 456}}
        r.responses[r.reviews_path] = [self.review]
        self.other = deepcopy(r.pr)
        self.other.update(number=8, node_id="PR_8", auto_merge=deepcopy(FOREIGN))
        r.responses[r.prefix + "/pulls/8"] = self.other
        self.actions = []
        self.before = self.after = self.at_commit = lambda: None

    @property
    def branch(self):
        return self.reader.responses[self.reader.destination_path]["object"]

    def request(self, method, path):
        data = self.reader(method, path)
        if path == self.reader.pr_path and self.staged and data.get("auto_merge") is None:
            data["auto_merge"] = deepcopy(self.staged)
        return data

    def move_head(self):
        # A replacement with the same eligible tree, reviews and green checks.
        new = "9" * 40
        r = self.reader
        r.pr["head"]["sha"] = new
        self.trees[new] = self.trees[HEAD]
        r.responses[r.prefix + "/git/commits/" + new] = {"sha": new, "tree": {"sha": HEAD_TREE}}
        for check in self.checks:
            check["head_sha"] = new
        self.review["commit_id"] = new
        r.responses[r.checks_path.replace(HEAD, new)] = r.responses[r.checks_path]
        r.responses[r.status_path.replace(HEAD, new)] = dict(r.responses[r.status_path], sha=new)

    def enable_squash(self, identity, actor, ticket):
        if self.reader.pr["auto_merge"] is not None or actor != self.actor:
            raise ValueError("occupied or wrong principal")
        self.staged = {"enabled_by": BOT, "id": ticket, "merge_method": "squash"}
        self.actions.append(("enable", identity.number))
        self.after()

    @contextmanager
    def transaction(self, identity):
        self.before()
        r = self.reader
        original = deepcopy(r.responses)
        policy = self.target, self.settings, self.actor
        try:
            yield self
            self.at_commit()
            if r.responses != original or policy != (self.target, self.settings, self.actor):
                raise ValueError("concurrent change")
            # Independent venue enforcement includes check provider and reviewer.
            self.actions.append(("protect", identity.number))
            passed = {c["name"] for c in self.checks if c["app"]["id"] == 10
                      and c["head_sha"] == identity.head_sha and c["conclusion"] == "success"}
            if (not set(self.settings.required_checks) <= passed
                    or self.review["user"]["id"] == r.pr["user"]["id"]
                    or self.review["commit_id"] != identity.head_sha
                    or self.review["state"] != "APPROVED"):
                raise ValueError("branch protection")
            self.trees[MERGED] = deepcopy(self.trees[identity.head_sha])
            self.branch["sha"] = MERGED
            r.pr.update(state="closed", merged=True, merge_commit_sha=MERGED,
                        request_id=self.staged["id"], merged_by=BOT)
            self.actions.append(("merge", identity.number))
            if self.lose_ack:
                raise TimeoutError("private venue response")
        finally:
            self.staged = None

    def readback(self, identity, ticket):
        self.actions.append(("readback", identity.number))
        if self.lose_readback:
            raise TimeoutError("private venue response")
        return deepcopy(self.reader.pr)


class AutoMergeTests(unittest.TestCase):
    def setUp(self):
        self.venue = DisposableVenue()
        self.target = self.venue.target
        self.other = deepcopy(self.venue.other)

    def tearDown(self):
        self.assertEqual(self.venue.other, self.other)
        self.assertIsNone(self.venue.staged)

    def attempt(self, **overrides):
        args = dict(venue=self.venue, actor=ACTOR, expected_head=HEAD, required_checks=CHECKS)
        return planning.auto_merge(self.target, 7, **{**args, **overrides})

    def test_explicit_opt_in_and_dry_run(self):
        for value in (None, "true", 1, False):
            result = self.attempt() if value is None else self.attempt(enabled=value)
            self.assertEqual(result.status, "refused")
        self.assertFalse(self.venue.reader.calls)
        result = self.attempt(enabled=True, dry_run=True)
        self.assertEqual(result.status, "dry-run")
        self.assertIn(HEAD, result.planned_changes[0])
        self.assertFalse(self.venue.actions)

    def test_exact_record_reaches_protected_branch_once(self):
        result = self.attempt(enabled=True)
        self.assertEqual(result.status, "applied", result.render())
        self.assertIn(MERGED, result.changed[0])
        self.assertEqual(self.venue.actions, [("enable", 7), ("protect", 7), ("merge", 7), ("readback", 7)])
        self.assertEqual(self.venue.branch["sha"], MERGED)
        self.assertEqual(self.venue.trees[MERGED], self.venue.trees[HEAD])
        self.assertNotEqual(self.venue.trees[BASE], self.venue.trees[MERGED])
        self.assertFalse(self.attempt(enabled=True).ok)
        self.assertEqual(self.venue.actions.count(("enable", 7)), 1)

    def test_required_checks_fail_closed_and_venue_cannot_be_bypassed(self):
        for case in ("missing", "pending", "skipped", "failure", "wrong head", "wrong app", "self review"):
            with self.subTest(case=case):
                self.venue = v = DisposableVenue()
                if case == "missing":
                    v.checks.pop()
                    v.reader.responses[v.reader.checks_path]["total_count"] -= 1
                elif case == "wrong head":
                    v.checks[0]["head_sha"] = BASE
                elif case == "wrong app":
                    v.checks[0]["app"]["id"] = 11
                elif case == "self review":
                    v.review["user"] = v.reader.pr["user"]
                else:
                    v.checks[0]["conclusion"] = case
                self.assertFalse(self.attempt(enabled=True).ok)
                self.assertEqual(v.branch["sha"], BASE)
                self.assertIsNone(v.reader.pr["auto_merge"])
                if case in ("wrong app", "self review"):
                    self.assertIn(("protect", 7), v.actions)
                else:
                    self.assertFalse(v.actions)

    def test_foreign_owned_or_uncertain_requests_are_untouched(self):
        for request in (FOREIGN, {"enabled_by": BOT}, {}, {"enabled_by": {"login": "unknown"}}):
            with self.subTest(request=request):
                self.venue.reader.pr["auto_merge"] = deepcopy(request)
                self.assertFalse(self.attempt(enabled=True).ok)
                self.assertEqual(self.venue.reader.pr["auto_merge"], request)
                self.assertFalse(self.venue.actions)

    def test_declared_authority_path_is_not_authorized_by_an_editorial_rule(self):
        # tasks.md is a pack-local authority path, held even with an explicit rule.
        self.venue = DisposableVenue("projects/contribution-automation/tasks.md")
        self.target = self.venue.target
        self.assertFalse(self.attempt(enabled=True).ok)
        self.assertFalse(self.venue.actions)

    def test_declared_record_authority_field_edit_stays_held(self):
        # An actual declared record admits prose only; a structured authority
        # field or table inside it stays held (R1.5 fix, authority holds kept).
        for after in (DOC.replace("Old wording.", "**State:** Final"),
                      DOC.replace("Old wording.", "| Channel | Status |")):
            with self.subTest(after=after):
                self.venue = v = DisposableVenue(after=after)
                self.target = v.target
                self.assertFalse(self.attempt(enabled=True).ok)
                self.assertFalse(v.actions)

    def test_stale_authority_before_enable_after_enable_and_at_commit(self):
        changes = {
            "head": lambda v: v.move_head(),
            "head ref": lambda v: v.reader.pr["head"].update(ref="another-branch"),
            "base": lambda v: v.branch.update(sha="9" * 40),
            "hold": lambda v: v.reader.pr.update(labels=[{"name": "hold"}]),
            "foreign": lambda v: v.reader.pr.update(auto_merge=deepcopy(FOREIGN)),
            "replacement": lambda v: v.reader.pr.update(auto_merge={
                "enabled_by": BOT, "id": "f" * 32, "merge_method": "squash"}),
            "permission": lambda v: v.reader.responses.update({v.reader.permission_path: permission("read")}),
            "role": lambda v: v.reader.responses.update({v.reader.permission_path: permission("admin")}),
            "author": lambda v: v.reader.pr["user"].update(id=999),
            "policy": lambda v: setattr(v, "target", replace(v.target, editorial_sections={})),
            "actor": lambda v: setattr(v, "actor", replace(ACTOR, user_id=999)),
            "bypass": lambda v: setattr(v, "settings", replace(SETTINGS, no_bypass=False)),
            "checks": lambda v: v.checks[0].update(conclusion="failure"),
        }
        for when in ("before", "after", "at_commit"):
            for name, change in changes.items():
                with self.subTest(when=when, name=name):
                    self.venue = v = DisposableVenue()
                    setattr(v, when, lambda: change(v))
                    result = self.attempt(enabled=True)
                    self.assertFalse(result.ok, result.render())
                    self.assertNotIn(("merge", 7), v.actions)
                    self.assertEqual(("enable", 7) in v.actions, when != "before")
                    self.assertEqual(v.branch["sha"], "9" * 40 if name == "base" else BASE)
                    self.assertIsNone(v.staged)
                    self.assertEqual(v.other, self.other)
                    if name == "foreign":
                        self.assertEqual(v.reader.pr["auto_merge"], FOREIGN)
                    if name == "replacement":
                        self.assertEqual(v.reader.pr["auto_merge"]["id"], "f" * 32)

    def test_changed_head_and_wrong_repository_never_stage(self):
        self.assertFalse(self.attempt(enabled=True, expected_head="9" * 40).ok)
        self.venue.reader.responses[self.venue.reader.prefix]["id"] = 99
        self.assertFalse(self.attempt(enabled=True).ok)
        self.assertFalse(self.venue.actions)

    def test_lost_acknowledgement_uses_exact_readback_without_retry(self):
        for unknown in (True, False):
            with self.subTest(unknown=unknown):
                self.venue = v = DisposableVenue()
                v.lose_ack, v.lose_readback = True, unknown
                result = self.attempt(enabled=True)
                self.assertEqual(result.ok, not unknown)
                self.assertNotIn("private venue response", result.render())
                self.assertEqual(v.actions.count(("readback", 7)), 1)
                if unknown:
                    self.assertIn("reconcile", result.render())
                    self.assertFalse(result.changed)
                self.assertFalse(self.attempt(enabled=True).ok)
                self.assertEqual(v.actions.count(("enable", 7)), 1)

    def test_interrupted_enable_reconciles_once_and_preserves_a_replacement(self):
        def interrupt():
            self.venue.reader.pr["auto_merge"] = deepcopy(FOREIGN)
            raise TimeoutError("private venue response")

        self.venue.after = interrupt
        result = self.attempt(enabled=True)
        self.assertIn("reconcile", result.render())
        self.assertNotIn("private venue response", result.render())
        self.assertEqual(self.venue.actions, [("enable", 7), ("readback", 7)])
        self.assertEqual(self.venue.reader.pr["auto_merge"], FOREIGN)
        self.assertEqual(self.venue.branch["sha"], BASE)

    def test_unrelated_confirmation_never_claims_a_merge(self):
        for fault in ({"request_id": "unrelated"}, {"merge_commit_sha": "1" * 40},
                      {"merged_by": FOREIGN["enabled_by"]}, {"node_id": "PR_8"}):
            with self.subTest(fault=fault):
                self.venue = v = DisposableVenue()
                with patch.object(v, "readback", side_effect=lambda *_: {**v.reader.pr, **fault}):
                    result = self.attempt(enabled=True)
                self.assertFalse(result.changed)
                self.assertIn("reconcile", result.render())
                self.assertEqual(v.actions.count(("enable", 7)), 1)

    def test_inner_inspection_cannot_borrow_a_temporary_permission(self):
        r = self.venue.reader
        r.sequences[r.permission_path] = [
            permission("read"), permission("write"), permission("write"), permission("read"),
        ]
        self.assertFalse(self.attempt(enabled=True).ok)
        self.assertFalse(self.venue.actions)

    def test_missing_review_and_weakened_protections_refuse(self):
        for change in ({"no_bypass": False}, {"required_checks": ()},
                       {"installation_repository_ids": (41, 42)}, {"protected": False},
                       {"required_reviews": 2}, {"dedicated_actor": None}):
            with self.subTest(change=change):
                self.venue.settings = replace(SETTINGS, **change)
                self.assertFalse(self.attempt(enabled=True).ok)
                self.assertFalse(self.venue.actions)


class ScopedCallerTests(unittest.TestCase):
    def setUp(self):
        self.venue = DisposableVenue()
        self.env = {
            "OTTO_REPOSITORY": "example/nested", "OTTO_REPOSITORY_ID": "41",
            "OTTO_BASE_REF": "main", "OTTO_PULL_NUMBER": "7", "OTTO_CODE_PIN": "c" * 40,
            "OTTO_CODE_TAG": "v1", "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REPOSITORY": "example/nested", "GITHUB_REPOSITORY_ID": "41",
            "GITHUB_REF": "refs/heads/main", "GITHUB_SHA": BASE,
            "GITHUB_WORKSPACE": "/fixture", "OTTO_WORKSPACE_ROOT": "dev",
            "OTTO_EDITORIAL_SECTIONS": json.dumps({RECORD: ["Editorial"]}),
            "OTTO_ACTOR_ID": str(ACTOR.user_id), "OTTO_ACTOR_LOGIN": ACTOR.login,
            "OTTO_EXPECTED_HEAD": HEAD, "OTTO_REQUIRED_CHECKS": json.dumps(CHECKS),
            "GH_TOKEN": "fixture-only",
        }
        self.enterContext(patch.object(planning.repo_setup, "_setup_git", return_value="c" * 40))
        self.pin = self.enterContext(patch.object(planning.repo_setup, "_verify_release_pin"))
        self.project = self.enterContext(patch.object(planning, "_trusted_target", return_value=self.venue.target))

    def call(self, **kwargs):
        output = StringIO()
        with redirect_stdout(output):
            code = planning.workflow_main(self.env, **kwargs)
        self.assertNotIn("fixture-only", output.getvalue())
        return code, output.getvalue()

    def test_pinned_caller_uses_only_the_bound_disposable_venue(self):
        with patch.object(planning, "github_api") as remote:
            code, output = self.call(disposable=self.venue)
            remote.assert_not_called()
        self.assertEqual(code, 0, output)
        self.pin.assert_called_once_with("c" * 40, "v1")
        self.assertEqual(self.project.call_args.args[1:-1],
                         (41, "example/nested", "main", BASE, "dev", ("c" * 40, "v1"),
                          {RECORD: ("Editorial",)}))
        self.assertIn(MERGED, output)
        self.assertEqual(self.venue.branch["sha"], MERGED)

    def test_workspace_config_binding_gates_the_effect(self):
        # Declared on: the scoped caller reads `[contribution] auto_merge` and
        # reaches the protected branch once, settling under venue guarantees.
        self.assertTrue(self.venue.target.workspace.config.contribution.auto_merge)
        code, output = self.call(disposable=self.venue)
        self.assertEqual(code, 0, output)
        self.assertIn(MERGED, output)
        self.assertEqual(self.venue.actions,
                         [("enable", 7), ("protect", 7), ("merge", 7), ("readback", 7)])
        self.assertEqual(self.venue.branch["sha"], MERGED)
        # Default off (the table absent, or `false`): the same caller refuses and
        # never stages a request, preserving RS1-F1's read-only behaviour.
        for auto_merge in (False,):
            with self.subTest(auto_merge=auto_merge):
                venue = DisposableVenue()
                before = deepcopy(venue.reader.pr)
                venue.target = activation(venue.target, auto_merge)
                with patch.object(planning, "_trusted_target", return_value=venue.target):
                    code, output = self.call(disposable=venue)
                self.assertEqual(code, 1, output)
                self.assertNotIn(MERGED, output)
                self.assertFalse(venue.actions)
                self.assertIsNone(venue.reader.pr["auto_merge"])
                self.assertEqual(venue.reader.pr, before)

    def test_ambient_input_cannot_activate_a_writer(self):
        self.env["OTTO_AUTO_MERGE"] = "true"

        def api(method, endpoint, *, credentials):
            self.assertEqual(credentials.destination.target, self.env["GITHUB_REPOSITORY"])
            self.assertEqual(dict(credentials.values)["token"], self.env["GH_TOKEN"])
            return self.venue.request(method, endpoint)

        with patch.object(planning, "github_api", side_effect=api):
            code, output = self.call()
            self.assertEqual(code, 0, output)
            self.assertEqual(json.loads(output)["activation"], "disabled by RS1-F1")
            self.env["OTTO_EXPECTED_HEAD"] = BASE
            self.assertEqual(self.call()[0], 1)
        self.assertFalse(self.venue.actions)
        workflow = (Path(__file__).resolve().parents[1] /
                    ".github/workflows/otto-contribution-auto-merge.yml").read_text(encoding="utf-8")
        self.assertIn("OTTO_EXPECTED_HEAD: ${{ inputs.expected_head }}", workflow)
        self.assertIn("workflow_main()", workflow)
        self.assertNotIn(": write", workflow)

    def test_mismatched_caller_and_non_disposable_binding_fail_closed(self):
        for field in ("GITHUB_SHA", "GITHUB_REF", "GITHUB_REPOSITORY_ID",
                      "OTTO_ACTOR_ID", "OTTO_REQUIRED_CHECKS", "OTTO_EXPECTED_HEAD"):
            with self.subTest(field=field), patch.dict(self.env, {field: ""}):
                self.assertEqual(self.call(disposable=self.venue)[0], 1)
        self.venue.disposable = False
        self.assertEqual(self.call(disposable=self.venue)[0], 1)
        self.assertFalse(self.venue.actions)


if __name__ == "__main__":
    unittest.main()
