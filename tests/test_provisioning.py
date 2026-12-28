"""HB-11: idempotent board provisioning from an explicit scope binding file.

The HTTPS boundary is faked; the safe-send store, credentials and the binding
file are the real product machinery.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_effects import FakeGitHub, ISSUES, REPO


class ProvisioningTests(unittest.TestCase):
    def setUp(self):
        from otto import effects
        from otto.packs.boards import provisioning
        self.effects = effects
        self.provisioning = provisioning
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.state = self.root / "state.json"
        self.save({"issues": [], "comments": [], "calls": []})
        self.bindings = self.root / "hosts" / "boards.json"
        self.bindings.parent.mkdir()
        env = patch.dict(os.environ, {"OTTO_BOARD_SEND_STORE": str(self.root / "send.sqlite"),
                                      "OTTO_BOARD_POSTER": "fixture-poster",
                                      "OTTO_BOARD_TRANSPORT": "",
                                      "GH_TOKEN": "fake-board-token"})
        env.start()
        self.addCleanup(env.stop)
        transport = patch.object(effects.http.client, "HTTPSConnection",
                                 side_effect=lambda host, timeout: FakeGitHub(self, host, timeout))
        transport.start()
        self.addCleanup(transport.stop)

    def load(self):
        return json.loads(self.state.read_text())

    def save(self, data):
        self.state.write_text(json.dumps(data))

    def seed(self, **values):
        self.save(dict(self.load(), **values))

    def calls(self):
        return self.load()["calls"]

    def post_count(self):
        return sum(args[0] == "POST" for args in self.calls())

    def document(self):
        return json.loads(self.bindings.read_text())

    def test_first_ensure_creates_one_issue_and_records_the_binding(self):
        result = self.provisioning.ensure_board(
            "lane:boards-and-hosts", self.bindings, REPO, "Boards and hosts")
        self.assertTrue(result["created"])
        self.assertEqual(result["repository"], REPO)
        self.assertEqual(result["url"], f"https://github.com/{REPO}/issues/1000")
        self.assertEqual(result["scope"], "lane:boards-and-hosts")
        self.assertEqual(self.post_count(), 1)
        self.assertEqual(self.document(), {
            "version": 1,
            "boards": {"lane:boards-and-hosts": {
                "repository": REPO, "issue": 1000,
                "url": f"https://github.com/{REPO}/issues/1000"}}})
        item = self.load()["issues"][-1]
        self.assertEqual(item["title"], "Boards and hosts")

    def test_bound_scope_returns_canonical_url_with_zero_github_calls(self):
        first = self.provisioning.ensure_board(
            "lane:boards-and-hosts", self.bindings, REPO, "Boards and hosts")
        before = list(self.calls())
        again = self.provisioning.ensure_board(
            "lane:boards-and-hosts", self.bindings, REPO, "A different title")
        self.assertFalse(again["created"])
        self.assertEqual(again["issue"], first["issue"])
        self.assertEqual(again["url"], first["url"])
        self.assertEqual(self.calls(), before)
        self.assertEqual(self.post_count(), 1)

    def test_bound_scope_is_read_only_and_returns_none_when_absent(self):
        self.assertIsNone(self.provisioning.read_binding("chairman", self.bindings))
        self.assertEqual(self.calls(), [])
        self.provisioning.ensure_board("chairman", self.bindings, REPO, "Chairman")
        self.assertEqual(self.provisioning.read_binding("chairman", self.bindings)["issue"],
                         self.load()["issues"][-1]["number"])

    def test_lost_create_reply_reconciles_without_a_second_issue(self):
        # The create reaches GitHub but its reply is lost: the second ensure
        # finds the durable marker and writes that same issue, never a second.
        self.seed(bad_post=True)
        with self.assertRaises(ValueError):
            self.provisioning.ensure_board("chairman", self.bindings, REPO, "Chairman")
        self.assertFalse(self.bindings.exists())
        self.assertEqual(self.post_count(), 1)
        recovered = self.provisioning.ensure_board("chairman", self.bindings, REPO, "Chairman")
        self.assertFalse(recovered["created"])
        self.assertEqual(recovered["issue"], 1000)
        self.assertEqual(self.document()["boards"]["chairman"], {
            "repository": REPO, "issue": 1000,
            "url": f"https://github.com/{REPO}/issues/1000"})
        self.assertEqual(self.post_count(), 1)

    def test_reconcile_never_starts_a_new_send(self):
        with self.assertRaises(ValueError):
            self.provisioning.ensure_board("chairman", self.bindings, REPO, "Chairman",
                                           reconcile=True)
        self.assertFalse(self.bindings.exists())
        self.assertEqual(self.post_count(), 0)

    def test_repository_mismatch_refuses_without_overwriting(self):
        self.provisioning.ensure_board("chairman", self.bindings, REPO, "Chairman")
        before = self.document()
        with self.assertRaises(ValueError):
            self.provisioning.ensure_board("chairman", self.bindings, "other/repo", "Chairman")
        self.assertEqual(self.document(), before)
        self.assertEqual(self.post_count(), 1)

    def test_malformed_or_versioned_binding_fails_closed(self):
        for document in ('not json', '[]', '{"version": 1}',
                         '{"version": 2, "boards": {}}',
                         '{"version": 1, "boards": {"chairman": {"repository": "%s"}}}' % REPO,
                         json.dumps({"version": 1, "boards": {"chairman": {
                             "repository": REPO, "issue": 0,
                             "url": f"https://github.com/{REPO}/issues/1000"}}}),
                         json.dumps({"version": 1, "boards": {"chairman": {
                             "repository": REPO, "issue": 1000,
                             "url": "https://example.com/elsewhere"}}}),
                         json.dumps({"version": 1, "boards": {"bad scope": {
                             "repository": REPO, "issue": 1000,
                             "url": f"https://github.com/{REPO}/issues/1000"}}})):
            with self.subTest(document=document):
                self.bindings.write_text(document)
                with self.assertRaises(ValueError):
                    self.provisioning.ensure_board("chairman", self.bindings, REPO, "Chairman")
                self.assertEqual(self.bindings.read_text(), document)
        self.assertEqual(self.post_count(), 0)

    def test_mixed_case_repository_is_canonicalised_and_idempotent(self):
        result = self.provisioning.ensure_board(
            "lane:test", self.bindings, "Example/Scratch", "Test Board")
        self.assertTrue(result["created"])
        self.assertEqual(result["repository"], "example/scratch")
        self.assertEqual(result["url"], "https://github.com/example/scratch/issues/1000")
        self.assertEqual(self.document()["boards"]["lane:test"], {
            "repository": "example/scratch", "issue": 1000,
            "url": "https://github.com/example/scratch/issues/1000"})
        self.assertEqual(self.post_count(), 1)
        before = list(self.calls())
        again = self.provisioning.ensure_board(
            "lane:test", self.bindings, "EXAMPLE/SCRATCH", "Test Board")
        self.assertFalse(again["created"])
        self.assertEqual(again["url"], result["url"])
        self.assertEqual(self.calls(), before)
        self.assertEqual(self.post_count(), 1)

    def test_bindings_version_type_and_extra_keys_fail_closed(self):
        for document in (json.dumps({"version": True, "boards": {}}),
                         json.dumps({"version": 1.0, "boards": {}}),
                         json.dumps({"version": 1, "boards": {}, "extra": "keep"}),
                         json.dumps({"version": 1, "boards": {}, "version_extra": 1})):
            with self.subTest(document=document):
                self.bindings.write_text(document)
                with self.assertRaises(ValueError):
                    self.provisioning.ensure_board("chairman", self.bindings, REPO, "Chairman")
                self.assertEqual(self.bindings.read_text(), document)
        self.assertEqual(self.post_count(), 0)

    def test_dangling_symlink_binding_fails_closed(self):
        self.bindings.symlink_to(self.root / "missing-board.json")
        with self.assertRaises(ValueError):
            self.provisioning.ensure_board("chairman", self.bindings, REPO, "Chairman")
        self.assertEqual(self.post_count(), 0)

    def test_invalid_scope_and_repository_are_refused_before_any_write(self):
        for scope in ("", " ", ":lane", "lane:", "lane::x", "lane/boards", "lane boards"):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                self.provisioning.ensure_board(scope, self.bindings, REPO, "T")
        for repository in ("", "owner", "owner/", "/name", "owner/name/extra"):
            with self.subTest(repository=repository), self.assertRaises(ValueError):
                self.provisioning.ensure_board("chairman", self.bindings, repository, "T")
        self.assertFalse(self.bindings.exists())
        self.assertEqual(self.calls(), [])

    def test_missing_bindings_directory_is_refused_before_sending(self):
        missing = self.root / "absent" / "boards.json"
        with self.assertRaises(ValueError):
            self.provisioning.ensure_board("chairman", missing, REPO, "Chairman")
        self.assertEqual(self.post_count(), 0)

    def test_cli_binds_then_re_reads_without_touching_github(self):
        from otto.cli import main
        self.assertEqual(main(["board", "ensure", "chairman", "--bindings", str(self.bindings),
                               "--repo", REPO, "--title", "Chairman"]), 0)
        self.assertEqual(self.post_count(), 1)
        before = list(self.calls())
        self.assertEqual(main(["board", "ensure", "chairman", "--bindings", str(self.bindings),
                               "--repo", REPO, "--title", "Chairman"]), 0)
        self.assertEqual(self.calls(), before)
        self.assertEqual(main(["board", "ensure", "chairman", "--bindings", str(self.bindings),
                               "--repo", "other/repo", "--title", "Chairman"]), 1)
        self.assertEqual(self.document()["boards"]["chairman"]["repository"], REPO)


if __name__ == "__main__":
    unittest.main()
