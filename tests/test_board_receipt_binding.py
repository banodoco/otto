import json
import unittest
from unittest.mock import Mock

from otto.bootstrap.board_receipts import configured_reader
from otto.core.trusted_receipts import ReceiptUnavailableError
from otto.packs.boards.receipt_reader import BoardCommentLocation


class BoardBindingTests(unittest.TestCase):
    def setUp(self):
        self.db = Mock()
        config = dict(reader_id="team", bucket="audit", index_table="assignments", region="us-east-1")
        self.env = {"OTTO_BOARD_RECEIPTS": json.dumps(config)}
        self.reader = configured_reader(env=self.env, clients={"s3": Mock(), "dynamodb": self.db}, clock=lambda: 10)
        self.location = BoardCommentLocation(123, 42, 456)
        self.record = dict(principal="arn:aws:sts::111122223333:assumed-role/Lead/session",
                           role="lead", job_id="job", generation=3, expires_at=20000,
                           receipt_id="v1/merge/lead/" + "a" * 64 + "/result.json")

    def record_item(self, **kw):
        self.db.get_item.return_value = {"Item": {"pk": {"S": "board/123/42/456"},
                                                  "record": {"S": json.dumps({**self.record, **kw})}}}

    def test_controller_binding_and_consistent_lookup(self):
        self.record_item()
        self.assertEqual(self.reader.resolve(self.location).principal, self.record["principal"])
        self.db.get_item.assert_called_once_with(TableName="assignments", Key={"pk": {"S": "board/123/42/456"}},
                                                 ConsistentRead=True)
        self.assertIsNone(configured_reader(env={}))
        for invalid in ("", "{}", "[]"):
            with self.assertRaises(ValueError):
                configured_reader(env={"OTTO_BOARD_RECEIPTS": invalid})

    def test_wrong_role_expiry_and_missing_bindings_never_fall_back_to_login(self):
        self.db.get_item.return_value = {}
        self.assertIsNone(self.reader.resolve(self.location))
        for kw in (dict(role="chairman"), dict(expires_at=10000), dict(principal="shared[bot]")):
            self.record_item(**kw)
            with self.assertRaises(ReceiptUnavailableError):
                self.reader.resolve(self.location)
