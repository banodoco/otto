"""Cross-language cases shared with the two GitHub broker entrypoints."""
import hashlib
import json
from pathlib import Path
import unittest

from otto.packs.delivery.broker import verify_board_comment, verify_capability


class IdentityConformance(unittest.TestCase):
    def test_decisions(self):
        path = Path(__file__).parent / "fixtures" / "github_identity.json"
        cases = json.loads(path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 20)
        for case in cases:
            with self.subTest(case=case["name"]):
                verdict = verify_capability(case["decision"], principal=case["principal"],
                                            repository=case["repository"],
                                            capability=case["capability"])
                self.assertIs(verdict["ok"], case["ok"], verdict)

    def test_board_posts_need_an_independent_exact_job_grant(self):
        args = dict(principal="chairman", capability="merge", requested_repository="org/project",
                    allowed_repository="org/project", board_issues=[25], issue_number=25,
                    body="hello", job_board_issue=25, commit="a" * 40, job_board_commit="a" * 40, job_board_body_sha256=hashlib.sha256(b"hello").hexdigest())
        self.assertTrue(verify_board_comment(**args))
        for key, value in (("capability", "author"), ("principal", "worker"), ("body", "edited"),
                           ("board_issues", []), ("job_board_issue", 2), ("job_board_commit", "c" * 40), ("issue_number", True),
                           ("requested_repository", "other/project")):
            with self.subTest(key=key):
                self.assertFalse(verify_board_comment(**{**args, key: value}))
