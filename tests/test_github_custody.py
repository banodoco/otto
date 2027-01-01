"""Offline host custody client validation tests."""
import base64
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from otto.runtime.github_custody import (
    CustodyError, MAX_BUNDLE, _safe_result, _url, build_request, create_bundle, trusted_request,
)


class GithubCustodyTests(unittest.TestCase):
    def base(self, **kw):
        values = dict(action="open-pull-request", repository="org/repo", base="main", head="work/x",
                      commit="a" * 40, lane="lane", job="job", generation=3,
                      draft=True, title="Change", body="Body")
        values.update(kw)
        return build_request(**values)

    def test_action_shape_and_author_merge_url_routing(self):
        self.assertEqual(self.base()["draft"], True)
        self.assertNotIn("identity", self.base())
        with self.assertRaisesRegex(CustodyError, "explicit draft"):
            self.base(draft=None)
        with self.assertRaisesRegex(CustodyError, "pull_number"):
            build_request("merge", repository="org/repo", base="main", head="x", commit="a" * 40,
                          lane="l", job="j", generation=1)
        env = {"OTTO_AUTHOR_BROKER_URL": "https://a.lambda-url.us-east-1.on.aws/",
               "OTTO_MERGE_BROKER_URL": "https://m.lambda-url.us-east-1.on.aws/",
               "OTTO_REPOSITORY": "org/repo", "OTTO_BASE": "main", "OTTO_HEAD": "h",
               "OTTO_COMMIT": "a" * 40, "OTTO_LANE": "lane", "OTTO_JOB": "job",
               "OTTO_GENERATION": "3"}
        url, _ = trusted_request("open-pull-request", env=env, title="Title", draft=True)
        self.assertTrue(url.startswith("https://a."))
        url, _ = trusted_request("request-merge", env=env, pull_number=12)
        self.assertTrue(url.startswith("https://m."))

    def test_bundle_is_bounded_and_matches_verified_head(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.git(root, "init", "-q", "-b", "main")
            (root / "a").write_text("base")
            self.git(root, "add", "a")
            self.git(root, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qm", "base")
            base = self.git(root, "rev-parse", "HEAD")
            (root / "a").write_text("head")
            self.git(root, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qam", "head")
            head = self.git(root, "rev-parse", "HEAD")
            encoded = create_bundle(root, base, head)
            self.assertLessEqual(len(base64.b64decode(encoded)), MAX_BUNDLE)
            with self.assertRaisesRegex(CustodyError, "does not match"):
                create_bundle(root, base, base)
            with self.assertRaisesRegex(CustodyError, "not an ancestor"):
                create_bundle(root, "b" * 40, head)

    def test_broker_response_allowlist_and_refusal_shape(self):
        result = _safe_result(200, {"schema": 1, "ok": True, "state": "published",
                                    "effect_id": "e1", "receipt": "signed-receipt",
                                    "github": {"commit": "a" * 40}})
        self.assertEqual(result["state"], "published")
        for state, github in (("opened", {"pull_number": 42}), ("merged", {"merge_commit": "b" * 40})):
            self.assertEqual(_safe_result(200, {**result, "state": state, "github": github})["github"], github)
        with self.assertRaises(CustodyError):
            _safe_result(403, result)
        pending = _safe_result(202, {"schema": 1, "ok": True, "state": "pending",
                                    "effect_id": "e2", "receipt": None})
        self.assertIn("No merge has occurred", pending["message"])
        with self.assertRaisesRegex(CustodyError, "unsupported fields"):
            _safe_result(200, {"schema": 1, "ok": True, "state": "published", "effect_id": "e",
                               "receipt": "r", "github": {"token": "never"}})
        refusal = _safe_result(403, {"schema": 1, "ok": False, "error": "denied", "message": "No"})
        self.assertFalse(refusal["ok"])

    def test_board_comment_has_no_claimed_sender_or_job_digest(self):
        data = build_request("post_board_comment", repository="org/repo", base="main", head="task/x",
                             commit="a" * 40, lane="lane", job="job", generation=3,
                             issue_number=1, body="Message")
        self.assertEqual(data["issue_number"], 1)
        self.assertNotIn("principal", data)
        self.assertNotIn("board_body_sha256", data)
        response = _safe_result(200, {"schema": 1, "ok": True, "state": "commented", "effect_id": "id",
                                     "github": {"comment_id": 25}, "receipt": "r"})
        self.assertEqual(response["github"]["comment_id"], 25)

    def test_function_url_is_strict(self):
        self.assertEqual(_url("https://abc.lambda-url.us-east-1.on.aws/"),
                         "https://abc.lambda-url.us-east-1.on.aws/")
        for value in ("http://abc.lambda-url.us-east-1.on.aws", "https://user@abc.lambda-url.us-east-1.on.aws",
                      "https://abc.lambda-url.us-east-1.on.aws:443", "https://abc.lambda-url.us-east-1.on.aws/path",
                      "https://abc.lambda-url.us-east-1.on.aws.evil"):
            with self.subTest(value=value), self.assertRaises(CustodyError):
                _url(value)

    def test_cli_and_build_request_reject_bad_inputs_without_identity_payload(self):
        request = build_request("merge", repository="org/repo", base="main", head="h", commit="a" * 40,
                                lane="l", job="j", generation=1, pull_number=2)
        self.assertEqual(set(request), {"schema", "action", "repository", "base", "head", "commit",
                                        "lane", "job", "generation", "pull_number"})
        for kwargs in ({"generation": True}, {"repository": "no-slash"}, {"pull_number": 0}):
            values = dict(action="merge", repository="org/repo", base="main", head="h", commit="a" * 40,
                          lane="l", job="j", generation=1, pull_number=2)
            values.update(kwargs)
            with self.assertRaises(CustodyError):
                build_request(**values)

    def git(self, root, *args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


if __name__ == "__main__":
    unittest.main()
