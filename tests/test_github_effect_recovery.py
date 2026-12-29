import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.github_effect_recovery import build_preview, digest


ROOT = Path(__file__).resolve().parents[1]


def fixture():
    return {
        "table": "broker-table", "capability": "author", "repository_id": 11,
        "action": "push", "head": "work/topic", "base": "main", "commit": "a" * 40,
        "pull_number": None, "input_digest": "b" * 64, "expected_state": "unknown", "attempt": 2,
        "writer_revision": "rev-42", "writer_record": '{"enabled":false,"repository_id":11,"writer":"candidate","writer_epoch":2}',
        "outcome": "applied", "operator": "operator@example.test",
        "evidence": {
            "github": {"bucket": "evidence", "key": "github.json", "version_id": "v1", "sha256": "c" * 64},
            "audit": {"bucket": "evidence", "key": "audit.json", "version_id": "v2", "sha256": "d" * 64},
        },
    }


class RecoveryPreviewTests(unittest.TestCase):
    def test_exact_conditions_and_terminal_record(self):
        data = fixture()
        items = build_preview(data)["TransactItems"]
        self.assertEqual(len(items), 4)
        writer, effect, lock, recovery = (items[0]["ConditionCheck"], items[1]["Update"], items[2]["Update"], items[3]["Put"])
        effect_key = "v1/author/effects/" + digest(["author", 11, "push", "work/topic", None, "a" * 40, None, None, None])
        self.assertEqual(writer["Key"]["pk"]["S"], "v1/author/control/writer/" + digest([11]))
        self.assertEqual(writer["ExpressionAttributeValues"][":record"]["S"], data["writer_record"])
        self.assertEqual(writer["ExpressionAttributeValues"][":revision"]["S"], "rev-42")
        self.assertEqual(effect["Key"]["pk"]["S"], effect_key)
        self.assertEqual(effect["ExpressionAttributeValues"][":digest"]["S"], data["input_digest"])
        self.assertEqual(effect["ExpressionAttributeValues"][":expected"]["S"], "unknown")
        self.assertEqual(effect["ExpressionAttributeValues"][":terminal"]["S"], "reconciled")
        self.assertIn("attribute_not_exists(#result)", effect["ConditionExpression"])
        self.assertEqual(lock["Key"]["pk"]["S"], "v1/author/effects/ref/" + digest([11, "work/topic"]))
        self.assertEqual(lock["ExpressionAttributeValues"][":effect"]["S"], effect_key)
        self.assertEqual(lock["ConditionExpression"], "held_by = :effect AND held_attempt = :attempt")
        self.assertEqual(lock["ExpressionAttributeValues"][":attempt"], {"N": "2"})
        self.assertEqual(effect["ExpressionAttributeValues"][":attempt"], {"N": "2"})
        self.assertEqual(recovery["Item"]["pk"]["S"], effect_key.replace("/effects/", "/recovery/") + "/2")
        self.assertEqual(recovery["ConditionExpression"], "attribute_not_exists(pk)")
        record = json.loads(recovery["Item"]["record"]["S"])
        self.assertEqual(record["evidence"], data["evidence"])
        self.assertEqual(record["outcome"], "applied")
        self.assertNotIn("quota", json.dumps(items))

    def test_only_confirmed_non_submission_releases_a_specific_attempt(self):
        for state in ("unknown", "reserved", "applying"):
            data = dict(fixture(), expected_state=state, outcome="not-applied", attempt=3)
            items = build_preview(data)["TransactItems"]
            values = items[1]["Update"]["ExpressionAttributeValues"]
            record = items[3]["Put"]["Item"]
            self.assertEqual(values[":terminal"]["S"], "released")
            self.assertEqual(record["outcome"]["S"], "not-applied")
            self.assertEqual(record["digest"]["S"], data["input_digest"])
            self.assertEqual(record["pk"], values[":recovery"])
            self.assertTrue(record["pk"]["S"].endswith("/3"))
            self.assertNotIn("/effects/", record["pk"]["S"])

    def test_refuses_unreconciled_or_mismatched_inputs(self):
        mutations = [
            ("attempt", 0), ("attempt", True), ("attempt", "1"),
            ("writer_record", '{"enabled":true,"repository_id":11}'),
            ("writer_record", '{"enabled":false,"repository_id":12}'),
            ("writer_revision", ""), ("expected_state", "complete"),
            ("input_digest", "not-a-digest"), ("outcome", "unknown"),
            ("expected_state", "held"), ("commit", "XYZ"), ("head", "bad..ref"),
            ("capability", "other"), ("repository_id", True), ("pull_number", 2),
        ]
        for name, value in mutations:
            with self.subTest(name=name, value=value):
                data = fixture()
                data[name] = value
                with self.assertRaises(ValueError):
                    build_preview(data)
        for mutate in (
            lambda x: x["evidence"]["audit"].update(x["evidence"]["github"]),
            lambda x: x["evidence"]["github"].update(version_id="null"),
            lambda x: x["evidence"]["audit"].update(sha256=""),
        ):
            data = fixture()
            mutate(data)
            with self.assertRaises(ValueError):
                build_preview(data)

    def test_preview_cli_does_not_execute(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.json"
            path.write_text(json.dumps(fixture()), encoding="utf-8")
            result = subprocess.run([sys.executable, "scripts/github_effect_recovery.py", str(path)], cwd=ROOT, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout), build_preview(fixture()))
            self.assertEqual(result.stderr, "")

    def test_request_merge_belongs_to_merge(self):
        data = fixture()
        data.update(capability="merge", action="request-merge", pull_number=7)
        self.assertEqual(len(build_preview(data)["TransactItems"]), 4)
        data["capability"] = "author"
        with self.assertRaises(ValueError):
            build_preview(data)

    def test_comment_identity_includes_body_digest_and_native_issue(self):
        data = fixture()
        data.update(capability="merge", action="post_board_comment", issue_number=17, board_body_sha256="b" * 64)
        effect = build_preview(data)["TransactItems"][1]["Update"]["Key"]["pk"]["S"]
        self.assertEqual(effect, "v1/merge/effects/" + digest(["merge", 11, "post_board_comment",
                         "work/topic", "main", "a" * 40, None, 17, "b" * 64]))

    def test_merge_identity_uses_pull_and_base(self):
        data = fixture()
        data.update(capability="merge", action="merge", pull_number=7)
        effect = build_preview(data)["TransactItems"][1]["Update"]["Key"]["pk"]["S"]
        self.assertEqual(effect, "v1/merge/effects/" + digest(["merge", 11, "merge", "work/topic", "main", "a" * 40, 7, None, None]))


if __name__ == "__main__":
    unittest.main()
