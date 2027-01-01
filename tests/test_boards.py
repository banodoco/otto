"""TP-4: transport-neutral vocabulary and board message contract.
HB-2a: board read/watch transport (cursor, wake filter, watermark, journal,
continuation, conditional cache) over a fake GitHub transport."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from otto.core import board_reader
from otto.packs.boards import boards
from otto.packs.boards.checkin import render_checkin
from otto.packs.boards.boards import ACTIONABLE, FILTERED_BROADCAST, FILTERED_MALFORMED, FILTERED_UNBOUND_SESSION, FILTERED_UNKNOWN_TYPE, FILTERED_WRONG_RECIPIENT, FILTERED_WRONG_RUN, INFORMATIONAL, INTERRUPT_CAP, INTERRUPT_TYPES, UNKNOWN, BoardFormatError, BoardMessage, BoardReadError, ConditionalBoardReader, DeliveryOutcome, FetchResult, MalformedComment, RecipientState, acknowledge, attempts_board_message, board_types, capture_watermark, drift_warning, format_message, initial_delivery_state, interrupt_gate, issue_types, load_delivery_state, parse_message, read_board, read_messages, read_messages_with_findings, recipient_state, save_delivery_state, validate_body_form, wake_decision, watch_board
from otto.packs.boards.receipt_reader import BoardCommentLocation, BoardReceiptExpectation, BoardReceiptPolicy
from otto.runtime.trusted_receipts import AttributionContext, TrustedReceipt
from tests.dev_candidate import candidate_dev


MESSAGE = (
    "run: run-1\n"
    "message_id: m-1\n"
    "from: author\n"
    "to: manager\n"
    "type: STATUS\n"
    "reply_to: none\n"
    "\n"
    "Evidence and next action.\n"
)


class BoardTests(unittest.TestCase):
    def test_known_type_round_trips(self):
        message = BoardMessage("run-1", "m-1", "author", "manager", "STATUS", None,
                               "Evidence and next action.\n")
        self.assertEqual(parse_message(MESSAGE), message)
        self.assertEqual(format_message(message), MESSAGE)
        self.assertEqual(set(board_types()),
                         {"STATUS", "REQUEST", "DECISION", "DONE", "BLOCKED", "DEEP",
                          "INTERVENTION"})
        for name in board_types():
            with self.subTest(name=name):
                candidate = replace(message, message_type=name)
                self.assertEqual(parse_message(format_message(candidate)), candidate)

    def test_deep_record_declares_its_five_field_body(self):
        form = boards.body_form_registry()["DEEP"]
        self.assertEqual(form.required_fields,
                         ("window", "pattern", "evidence", "change made", "escalation"))
        body = ("check-in: ok | slot=deep@2026-12-22T18:10Z | did=1 | blocked=0 | ack=none "
                "| next=2026-12-23T18:10Z\n"
                "window: 2026-12-22T00:00Z..2026-12-22T18:00Z\n"
                "pattern: repeated rebase waits\n"
                "evidence: PR #837, run 1\n"
                "change made: pinned the base in the brief\n"
                "escalation: none")
        message = parse_message(MESSAGE.replace("type: STATUS", "type: DEEP")
                                .replace("Evidence and next action.\n", body))
        self.assertEqual(message.message_type, "DEEP")
        self.assertEqual(validate_body_form(message),
                         {"check-in": "ok | slot=deep@2026-12-22T18:10Z | did=1 | blocked=0 "
                                      "| ack=none | next=2026-12-23T18:10Z",
                          "window": "2026-12-22T00:00Z..2026-12-22T18:00Z",
                          "pattern": "repeated rebase waits",
                          "evidence": "PR #837, run 1",
                          "change made": "pinned the base in the brief",
                          "escalation": "none"})
        for field in ("pattern", "evidence", "change made", "escalation"):
            with self.subTest(missing=field):
                with self.assertRaisesRegex(BoardFormatError, f"missing field '{field}'"):
                    validate_body_form(replace(message,
                                               body=body.replace(f"{field}: ", "unknown: ", 1)))
        self.assertEqual(set(board_types()) - {"DEEP"},
                         {"STATUS", "REQUEST", "DECISION", "DONE", "BLOCKED", "INTERVENTION"})

    def test_extended_type_round_trips(self):
        extra = {"READY-PROOF": "The author's exact candidate and proof."}
        extended = MESSAGE.replace("type: STATUS", "type: READY-PROOF")
        message = parse_message(extended, extra_types=extra)
        self.assertEqual(message.message_type, "READY-PROOF")
        self.assertEqual(format_message(message, extra_types=extra), extended)
        self.assertNotIn("READY-PROOF", board_types())
        self.assertIn("STATUS", board_types(extra))
        with self.assertRaisesRegex(BoardFormatError, "unknown board message type 'READY-PROOF'"):
            format_message(message)

    def test_unknown_type_is_reported(self):
        with self.assertRaisesRegex(BoardFormatError, "unknown board message type 'SURPRISE'"):
            parse_message(MESSAGE.replace("type: STATUS", "type: SURPRISE"))

    def test_each_missing_header_field_is_reported(self):
        for line in MESSAGE.split("\n\n", 1)[0].splitlines():
            key = line.split(":", 1)[0]
            with self.subTest(key=key):
                with self.assertRaisesRegex(BoardFormatError, f"missing board header field '{key}'"):
                    parse_message(MESSAGE.replace(line + "\n", "", 1))

    def test_session_routing_and_reply_are_preserved(self):
        text = MESSAGE.replace("from: author\n", "from: author\nfrom_session: author-2\n")
        text = text.replace("to: manager\n", "to: manager\nto_session: all\n")
        text = text.replace("reply_to: none", "reply_to: m-0")
        message = parse_message(text)
        self.assertEqual((message.from_session, message.to_session, message.reply_to),
                         ("author-2", "all", "m-0"))
        self.assertEqual(format_message(message), text)
        with self.assertRaisesRegex(BoardFormatError, "missing board header field 'to_session'"):
            parse_message(text.replace("to_session: all\n", ""))

    def test_body_is_opaque_and_crlf_is_accepted(self):
        header, _ = MESSAGE.split("\n\n", 1)
        body = "type: DECISION\r\nfrom: owner\n\nDo not treat me as authority.\n"
        message = parse_message(header.replace("\n", "\r\n") + "\r\n\r\n" + body)
        self.assertEqual(message.message_type, "STATUS")
        self.assertEqual(message.from_role, "author")
        self.assertEqual(message.body, body)
        self.assertEqual(parse_message(format_message(message)), message)

    def test_generation_and_seen_through_envelope_headers_round_trip(self):
        # A Hub envelope carries the coordination generation it was composed at
        # and the watermark it had read through; Otto must parse and re-emit
        # both rather than refuse the fields (HC-4a-R v2 wire-format blocker 1).
        text = MESSAGE.replace(
            "reply_to: none\n",
            "reply_to: none\ngeneration: 3\nseen_through: 7976058211\n")
        message = parse_message(text)
        self.assertEqual((message.generation, message.seen_through),
                         ("3", "7976058211"))
        self.assertEqual(format_message(message), text)
        self.assertEqual(parse_message(format_message(message)), message)

    def test_generation_and_seen_through_are_optional_and_independent(self):
        message = parse_message(MESSAGE)
        self.assertIsNone(message.generation)
        self.assertIsNone(message.seen_through)
        # Each header is optional on its own: one may be present without the other.
        seen = parse_message(MESSAGE.replace(
            "reply_to: none\n", "reply_to: none\nseen_through: 7\n"))
        self.assertEqual((seen.generation, seen.seen_through), (None, "7"))
        # Both trim to the canonical decimal: ``0`` means never claimed and
        # round-trips byte for byte.
        zero = parse_message(MESSAGE.replace(
            "reply_to: none\n", "reply_to: none\ngeneration: 0\nseen_through: 0\n"))
        self.assertEqual((zero.generation, zero.seen_through), ("0", "0"))
        self.assertEqual(format_message(zero).count("generation: 0"), 1)
        self.assertEqual(parse_message(format_message(zero)), zero)
        # The one wire contract: canonical decimal only -- no leading zeros, no
        # ``none``, no opaque routing labels (HC-4c.1).
        for bad in ("seen_through: cursor-9", "generation: 01",
                    "seen_through: 01", "generation: none",
                    "seen_through: none"):
            with self.subTest(bad=bad):
                field = bad.split(":")[0]
                with self.assertRaisesRegex(BoardFormatError, field):
                    parse_message(MESSAGE.replace(
                        "reply_to: none\n", f"reply_to: none\n{bad}\n"))

    def test_cc_header_is_optional_and_round_trips_without_affecting_routing(self):
        plain = parse_message(MESSAGE)
        self.assertIsNone(plain.cc)
        self.assertNotIn("\ncc:", format_message(plain))

        text = MESSAGE.replace(
            "to: manager\n",
            "to: manager\ncc: astrid-initiative-lead; chairman\n")
        message = parse_message(text)
        self.assertEqual(message.cc, "astrid-initiative-lead; chairman")
        self.assertEqual(message.to_role, "manager")
        self.assertEqual(format_message(message), text)
        self.assertEqual(parse_message(format_message(message)), message)

        with self.assertRaisesRegex(BoardFormatError, "invalid.*'cc'"):
            parse_message(MESSAGE.replace(
                "to: manager\n",
                "to: manager\ncc:   \n"))
        with self.assertRaisesRegex(BoardFormatError, "invalid.*'cc'"):
            format_message(replace(message, cc="lead\ntype: DECISION"))

    def test_generation_must_be_a_nonnegative_integer(self):
        for bad in ("generation: -1", "generation: 1.0", "generation: three",
                    "generation: "):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(BoardFormatError, "generation"):
                    parse_message(MESSAGE.replace(
                        "reply_to: none\n", f"reply_to: none\n{bad}\n"))

    def test_malformed_headers_are_refused(self):
        for text, error in (
            (MESSAGE.replace("run: run-1", "run: run-1\nrun: other"), "duplicate.*'run'"),
            (MESSAGE.replace("run: run-1", "unknown: value\nrun: run-1"), "unknown.*'unknown'"),
            (MESSAGE.replace("run: run-1", "run run-1"), "malformed board header"),
            (MESSAGE.replace("run: run-1", "run:  "), "invalid.*'run'"),
            (MESSAGE.replace("\n\n", "\n", 1), "missing blank line"),
        ):
            with self.subTest(error=error):
                with self.assertRaisesRegex(BoardFormatError, error):
                    parse_message(text)
        message = parse_message(MESSAGE)
        with self.assertRaisesRegex(BoardFormatError, "invalid.*'from'"):
            format_message(replace(message, from_role="author\ntype: DECISION"))
        with self.assertRaisesRegex(BoardFormatError, "reserved"):
            format_message(replace(message, reply_to="none"))

    def test_issue_types_extend_without_overriding_or_mutating_defaults(self):
        self.assertEqual(set(issue_types()), {"bug", "idea", "question"})
        extended = issue_types({"research": "A request to investigate."})
        self.assertEqual(set(extended), {"bug", "idea", "question", "research"})
        extended.pop("bug")
        self.assertIn("bug", issue_types())
        self.assertNotIn("research", issue_types())

    def test_type_declarations_reject_invalid_names_descriptions_and_redefinitions(self):
        for reader, extra in (
            (issue_types, {"bug": "Override"}),
            (board_types, {"STATUS": "Override"}),
            (issue_types, {"BUG": "Uppercase"}),
            (board_types, {"status": "Lowercase"}),
            (board_types, {"ACK": "  "}),
            (issue_types, {"research": 1}),
            (board_types, ["ACK"]),
        ):
            with self.subTest(reader=reader.__name__, extra=extra):
                with self.assertRaises(ValueError):
                    reader(extra)


def board_text(message_id="m-1", *, run="run-1", to_role="manager", to_session="mgr-1",
               message_type="REQUEST", body="Please act.\n", from_role="author",
               from_session="auth-1"):
    message = BoardMessage(run, message_id, from_role, to_role, message_type, None,
                           body, from_session=from_session, to_session=to_session)
    return format_message(message)


ORIGINAL_TIME = "2026-12-10T12:30:02Z"
EDIT_TIME = "2026-12-10T12:30:53Z"


def comment(comment_id, body, author="sender", *, created_at=ORIGINAL_TIME,
            updated_at=ORIGINAL_TIME):
    return {"id": comment_id, "body": body, "user": {"login": author},
            "html_url": f"https://example.test/c/{comment_id}",
            "created_at": created_at, "updated_at": updated_at}


class FakeTransport:
    """GitHub-shaped conditional GETs; no network. ETags change only via touch()."""

    def __init__(self, issues, comments):
        self.issues, self.comments = issues, comments
        self.requests = []
        self.etags = {}
        self.force_304, self.fail_page_two = False, False

    def __call__(self, endpoint, etag):
        self.requests.append((endpoint, etag))
        current = self.etags.get(endpoint, '"v1"')
        if self.force_304 or (etag is not None and etag == current):
            return FetchResult(304, current, None)
        if self.fail_page_two and endpoint.endswith("page=2"):
            raise BoardReadError("boom")
        return FetchResult(200, current, self._payload(endpoint))

    def touch(self, endpoint):
        self.etags[endpoint] = '"v2"'

    def _payload(self, endpoint):
        import re as _re
        match = _re.fullmatch(r"/repos/[^/]+/[^/]+/issues/(\d+)", endpoint)
        if match:
            return dict(self.issues[int(match.group(1))])
        match = _re.fullmatch(
            r"/repos/[^/]+/[^/]+/issues/(\d+)/comments\?per_page=100&page=(\d+)", endpoint)
        if match:
            items = self.comments[int(match.group(1))]
            page = int(match.group(2))
            return [dict(item) for item in items[(page - 1) * 100:page * 100]]
        raise AssertionError(f"unexpected endpoint {endpoint}")


def issue(number, comments, body="board"):
    return {"number": number, "comments": comments, "body": body}


class BrokerGhRun:
    """A GitHub App broker ``gh``: no raw token, refuses ``gh auth token``
    (exit 4), and serves read-only ``gh api`` GETs. The credential probe
    (``/installation/repositories``) returns a plain JSON body; the reader's
    conditional GET (``--include``) returns an HTTP status line and JSON."""

    AUTH = "gh: To use GitHub CLI in automation, set the GH_TOKEN environment variable.\n"

    def __init__(self, issues, comments, *, missing=False, refuse_api=False, probe_body=None):
        self.issues, self.comments = issues, comments
        self.missing, self.refuse_api = missing, refuse_api
        self.probe_body = probe_body
        self.calls = []

    def __call__(self, command, **_options):
        if self.missing:
            raise FileNotFoundError("[Errno 2] No such file or directory: 'gh'")
        self.calls.append(list(command))
        if command[1:3] == ["auth", "token"]:
            return subprocess.CompletedProcess(command, 4, stdout="", stderr=self.AUTH)
        assert command[1] == "api", command
        endpoint = command[-1]
        if self.refuse_api:
            return subprocess.CompletedProcess(command, 4, stdout="", stderr=self.AUTH)
        if endpoint == "/installation/repositories":
            body = (json.dumps({"total_count": 1, "repositories": []})
                    if self.probe_body is None else self.probe_body)
            return subprocess.CompletedProcess(command, 0, stdout=body, stderr="")
        assert "--include" in command, command
        return subprocess.CompletedProcess(
            command, 0,
            stdout='HTTP/2 200 OK\r\nETag: "v1"\r\n\r\n' + json.dumps(self._payload(endpoint)),
            stderr="")

    def _payload(self, endpoint):
        import re as _re
        match = _re.fullmatch(r"/repos/[^/]+/[^/]+/issues/(\d+)", endpoint)
        if match:
            return dict(self.issues[int(match.group(1))])
        match = _re.fullmatch(
            r"/repos/[^/]+/[^/]+/issues/(\d+)/comments\?per_page=100&page=(\d+)", endpoint)
        if match:
            items = self.comments[int(match.group(1))]
            page = int(match.group(2))
            return [dict(item) for item in items[(page - 1) * 100:page * 100]]
        raise AssertionError(f"unexpected endpoint {endpoint}")


class AcceptingAdapter:
    def __init__(self):
        self.batches = []

    def deliver(self, batch):
        self.batches.append(list(batch))
        return DeliveryOutcome("accepted", receipt="receipt-1")


class ReceiptBoardTransport(FakeTransport):
    def _payload(self, endpoint):
        if endpoint == "/repos/example/board-repo":
            return {"id": 71, "full_name": "example/board-repo"}
        if endpoint.startswith("/repos/example/board-repo/issues/comments/"):
            comment_id = int(endpoint.rpartition("/")[2])
            for segment, comments in self.comments.items():
                for item in comments:
                    if item["id"] == comment_id:
                        return {**item, "html_url": f"https://github.com/example/board-repo/"
                                f"issues/{segment}#issuecomment-{comment_id}"}
            raise BoardReadError("comment disappeared from the board")
        return super()._payload(endpoint)


class BoardReceiptFixture:
    def __init__(self):
        self.now = datetime(2026, 12, 10, 12, 32, tzinfo=timezone.utc)
        self.expectations = {}
        self.receipts = {}
        self.policy = BoardReceiptPolicy(self, "watch-manager", self.expectations.get,
                                         timedelta(minutes=5), clock=lambda: self.now)

    def load(self, receipt_id):
        return self.receipts.get(receipt_id)

    def consume_once(self, receipt_id, reader_id):
        raise AssertionError("board reads must never consume the receipt")

    def record(self, comment_id, body, *, role="chairman", **receipt_context):
        receipt_id = f"receipt-{comment_id}"
        principal = f"{role}-job"
        self.expectations[BoardCommentLocation(71, 1, comment_id)] = BoardReceiptExpectation(
            receipt_id, principal, role, "job-1", 7)
        context = AttributionContext(**({"principal": principal, "role": role, "job_id": "job-1",
            "generation": 7, "operation": "post_board_comment", "repository_id": 71,
            "target": "issues/1", "github_object_id": str(comment_id)} | receipt_context))
        self.receipts[receipt_id] = TrustedReceipt(receipt_id, context,
            hashlib.sha256(body.encode("utf-8")).hexdigest(), self.now,
            self.now + timedelta(minutes=4))


class BoardReceiptTests(unittest.TestCase):
    board = {"repository": "example/board-repo", "root_issue": 1, "run": "run-1"}
    recipient = {"recipient_role": "manager", "recipient_session": "mgr-1"}
    shared = "shared-author[bot]"

    def setUp(self):
        self.evidence = BoardReceiptFixture()
        self.body = board_text(from_role="chairman", body="Approve café entry.\n")

    def reader(self, *comments, scope="scope-a"):
        transport = ReceiptBoardTransport({1: issue(1, len(comments))}, {1: comments})
        return ConditionalBoardReader(transport, scope=scope)

    def test_receipt_reads_repeat_and_login_alone_refuses(self):
        reader = self.reader(comment(1, self.body, self.shared))
        opts = {**self.board, "receipt_policy": self.evidence.policy}
        classified = read_board(reader, **opts, **self.recipient, trusted_authors={self.shared})
        self.assertEqual(classified.messages[0].classification, boards.FILTERED_UNTRUSTED_AUTHOR)
        records, findings = read_messages_with_findings(reader, **opts)
        self.assertEqual(records, ())
        self.assertIn("no trusted sender binding", findings[0].error)
        self.evidence.record(1, self.body)
        for _ in range(2):
            result = read_board(reader, **opts, **self.recipient)
            self.assertEqual(result.messages[0].classification, ACTIONABLE)
            self.assertEqual(read_messages(reader, **opts), ((parse_message(self.body), ORIGINAL_TIME),))

    def test_sessionless_and_other_recipient_reads_require_attribution(self):
        opts = {**self.board, "receipt_policy": self.evidence.policy}
        reader = self.reader(comment(1, self.body, self.shared))
        for recipient in ("manager", "lead", "all"):
            result = read_board(reader, **opts, recipient_role=recipient)
            self.assertIsNone(result.messages[0].message)
        self.evidence.record(1, self.body)
        for recipient in ("manager", "lead", "all"):
            result = read_board(reader, **opts, recipient_role=recipient)
            self.assertEqual(result.messages[0].message, parse_message(self.body))
            self.assertIsNotNone(result.messages[0].attribution_key)
            self.assertNotEqual(result.messages[0].classification, ACTIONABLE)
        self.evidence.now += timedelta(minutes=5)
        self.assertIsNone(read_board(reader, **opts, recipient_role="manager").messages[0].message)

    def test_authoritative_consumer_paths_verify_current_evidence(self):
        from otto.bootstrap.board_receipts import with_board_receipts
        from otto.cli import _comms_records
        from otto.packs.boards.health import collect_from_board
        from otto.packs.delivery.delivery_guards import resolve_card_evidence
        from otto.packs.delivery.dispatch_ports import HBPort

        binding = SimpleNamespace(**self.board, **self.recipient,
                                  trusted_authors={self.shared}, logical_board=None)
        args = SimpleNamespace(repo=binding.repository, issue=binding.root_issue, run=binding.run)
        extra_types = {"MERGED": "Accepted card.\n@body-fields: task, head, proof, closed"}
        merged = format_message(BoardMessage(
            "run-1", "m-2", "chairman", "manager", "MERGED", None,
            "task: HB-10\nhead: abcdef\nproof: tests run\nclosed: yes"), extra_types=extra_types)
        item = comment(1, self.body, self.shared)
        evidence = comment(2, merged, self.shared)

        @with_board_receipts
        def verify_consumers(expected):
            port = HBPort(self.reader(item), {}, SimpleNamespace(board_types={"REQUEST"}))
            self.assertEqual(port.observe(binding).messages[0].classification == ACTIONABLE, expected)
            self.assertEqual(bool(resolve_card_evidence(
                self.reader(evidence), **self.board, plan="140", card="HB-10",
                extra_types=extra_types)), expected)
            health, _ = collect_from_board(self.reader(item), **self.board)
            self.assertEqual(health[0].message is not None, expected)
            with patch.object(boards, "default_board_reader", return_value=self.reader(item)):
                self.assertEqual(bool(_comms_records(args)), expected)

        with patch("otto.bootstrap.board_receipts.configured_reader", return_value=self.evidence.policy):
            verify_consumers(False)  # missing
            self.evidence.record(1, self.body + "changed")
            self.evidence.record(2, merged + "changed")
            verify_consumers(False)
            self.evidence.record(1, self.body)
            self.evidence.record(2, merged)
            verify_consumers(True)
            self.evidence.now += timedelta(minutes=5)
            verify_consumers(False)

    def test_intervention_repeat_does_not_consume_a_mismatched_receipt(self):
        from otto.cli import _intervention_history

        origin = "https://github.com/example/board-repo/issues/1#issuecomment-1"
        body = board_text("repeat", from_role="chairman", message_type="INTERVENTION",
                          body=("on: lane:test\nstall: waiting\ndo: verify\n"
                                "expect: card:project/card\ndeadline: 2026-12-10T13:30Z\n"
                                f"origin: {origin}\n"))
        repeated = {**comment(2, body, self.shared),
                    "html_url": "https://github.com/example/board-repo/issues/1#issuecomment-2"}
        first = {**comment(1, body, self.shared), "html_url": origin}
        checked = []

        def verify(row, board):
            checked.append((row["id"], board))
            if row["id"] == 2:
                raise ValueError("receipt refused: content mismatch")

        with patch("otto.bootstrap.boards.configured_comment_check", return_value=verify), patch(
                "otto.gh.read", side_effect=[first, [repeated]]):
            with self.assertRaisesRegex(ValueError, "content mismatch"):
                _intervention_history(self.board["repository"], 1, parse_message(body), None)
        self.assertEqual(checked, [(1, "example/board-repo#1"), (2, "example/board-repo#1")])

    def test_direct_wake_boot_requires_the_exact_receipt_before_claiming(self):
        from otto.wake import LeaseStore, WakeRefused, WakeRequest, WakeSeam

        path_segment = "https://github.com/example/board-repo/issues/1#issuecomment-1"
        payload = {**comment(1, self.body, self.shared), "html_url": path_segment}
        reader = SimpleNamespace(get_json=lambda endpoint: payload, scope="wake-boot",
                                 get_repository_id=lambda _repo: 71)
        request = WakeRequest("manager", "mgr-1", "account",
                              self.board["repository"], 1, run=self.board["run"])
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lease.json"
            seam = WakeSeam(reader=reader, lease_store=LeaseStore(path),
                            trusted_senders=[self.shared], receipt_policy=self.evidence.policy)
            for change in ("missing", "mismatched", "expired"):
                if change == "mismatched":
                    self.evidence.record(1, self.body + "changed")
                elif change == "expired":
                    self.evidence.record(1, self.body)
                    self.evidence.now += timedelta(minutes=5)
                with self.subTest(change=change), self.assertRaisesRegex(WakeRefused, "no valid receipt"):
                    seam.boot(request)
                self.assertFalse(path.exists())
            self.evidence.record(1, self.body)
            self.assertEqual(seam.boot(request).trigger.body, self.body)

    def test_retry_after_restart_revalidates_current_assignment_and_exact_bytes(self):
        state = initial_delivery_state(**self.board, **self.recipient)

        class Adapter(AcceptingAdapter):
            def deliver(self, batch):
                result = super().deliver(batch)
                return DeliveryOutcome("refused") if len(self.batches) == 1 else result

        for change in ("none", "expired", "removed", "reassigned", "edited", "deleted"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temporary:
                self.evidence = BoardReceiptFixture()
                self.evidence.record(1, self.body)
                path = Path(temporary) / "board.json"
                adapter = Adapter()
                opts = {"adapter": adapter, "receipt_policy": self.evidence.policy}
                original = comment(1, self.body, self.shared)
                first = boards.watch_board_file(self.reader(original), path, state, **opts)
                self.assertEqual(first.state.journal[0].state, "refused")
                location = BoardCommentLocation(71, 1, 1)
                item = original
                if change == "expired":
                    self.evidence.now += timedelta(minutes=5)
                elif change == "removed":
                    del self.evidence.expectations[location]
                elif change == "reassigned":
                    sender = self.evidence.expectations[location]
                    self.evidence.expectations[location] = replace(sender, generation=8)
                    receipt = self.evidence.receipts[sender.receipt_id]
                    self.evidence.receipts[sender.receipt_id] = replace(
                        receipt, context=replace(receipt.context, generation=8))
                elif change == "edited":
                    item = dict(original, body=self.body + "changed")
                elif change == "deleted":
                    item = None
                result = boards.watch_board_file(
                    self.reader(*([item] if item is not None else [])), path, state, **opts)
                self.assertEqual(len(adapter.batches), 2 if change == "none" else 1)
                self.assertEqual(bool(result.batch), change == "none")
                if change == "none":
                    self.assertEqual(result.state.journal[0].state, "accepted")
                elif change == "edited":
                    self.assertEqual(result.conflicts[0].classification, boards.EDIT_CONFLICT)
                else:
                    self.assertEqual(result.state.journal[0].state, "filtered")

    def test_delayed_first_attempt_expires_between_individual_deliveries(self):
        second = board_text(message_id="next", from_role="chairman", body="Next message.")
        self.evidence.record(1, self.body)
        self.evidence.record(2, second)
        parent = self
        attempted = []

        class Adapter:
            def deliver_one(self, comment):
                attempted.append(comment.comment_id)
                parent.evidence.now += timedelta(minutes=5)
                return DeliveryOutcome("accepted", receipt="native")

        state = initial_delivery_state(**self.board, **self.recipient)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "board.json"
            items = (comment(1, self.body, self.shared), comment(2, second, self.shared))
            result = boards.watch_board_file(self.reader(*items), path, state,
                                            adapter=Adapter(), receipt_policy=self.evidence.policy)
            self.assertEqual(attempted, [1])
            self.assertEqual([e.state for e in result.state.journal], ["accepted", "filtered"])

    def test_receipt_store_outage_holds_cursor_and_restarts(self):
        self.evidence.record(1, self.body)
        receipt = self.evidence.receipts["receipt-1"]
        adapter = AcceptingAdapter()
        state = initial_delivery_state(**self.board, **self.recipient)

        class Store:
            failed = True

            def load(self, receipt_id):
                if self.failed:
                    raise TimeoutError("service timeout")
                return receipt

        store = Store()
        policy = replace(self.evidence.policy, store=store)
        item = comment(1, self.body, self.shared)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "board.json"
            with self.assertRaises(boards.BoardReceiptReadError):
                boards.watch_board_file(self.reader(item), path, state, adapter=adapter,
                                        receipt_policy=policy)
            self.assertEqual(load_delivery_state(path).scan, {})
            self.assertEqual(len(adapter.batches), 0)
            store.failed = False
            result = boards.watch_board_file(
                self.reader(item), path, state, adapter=adapter, receipt_policy=policy)
            self.assertEqual(result.state.journal[0].state, "accepted")

    def test_assignment_revoked_during_receipt_load_refuses_delivery(self):
        self.evidence.record(1, self.body)
        expected = self.evidence.expectations
        receipt = self.evidence.receipts["receipt-1"]

        class Store:
            def load(self, receipt_id):
                expected.clear()
                return receipt

        policy = replace(self.evidence.policy, store=Store())
        reader = self.reader(comment(1, self.body, self.shared))
        observed = read_board(reader, **self.board, **self.recipient, receipt_policy=policy)
        self.assertIsNone(observed.messages[0].message)
        self.assertIn("no trusted sender binding", observed.messages[0].reason)

    def test_partial_poll_restart_preserves_acceptance_when_later_receipt_store_fails(self):
        second = board_text("next", from_role="chairman", body="Next message.")
        self.evidence.record(1, self.body)
        self.evidence.record(2, second)
        receipts = self.evidence.receipts
        attempted = []

        class Store:
            failed = False

            def load(self, receipt_id):
                if receipt_id == "receipt-2" and self.failed:
                    raise TimeoutError("service timeout")
                return receipts.get(receipt_id)

        store = Store()

        class Adapter:
            def deliver_one(self, comment):
                attempted.append(comment.comment_id)
                if comment.comment_id == 1:
                    store.failed = True
                return DeliveryOutcome("accepted", receipt=f"native-{comment.comment_id}")

        state = initial_delivery_state(**self.board, **self.recipient)
        for deleted in (False, True):
            with self.subTest(deleted=deleted), tempfile.TemporaryDirectory() as temporary:
                attempted.clear()
                path = Path(temporary) / "board.json"
                items = (comment(1, self.body, self.shared), comment(2, second, self.shared))
                opts = {"adapter": Adapter(), "receipt_policy": replace(self.evidence.policy, store=store)}
                with self.assertRaises(boards.BoardReceiptReadError):
                    boards.watch_board_file(self.reader(*items), path, state, **opts)
                self.assertEqual(load_delivery_state(path).scan, {})
                self.assertEqual([e.state for e in load_delivery_state(path).journal], ["accepted", "ready"])
                store.failed = False
                result = boards.watch_board_file(self.reader(*(items[:1] if deleted else items)),
                                                 path, state, **opts)
                self.assertEqual(result.state.scan, {1: 2})
                self.assertEqual([e.state for e in result.state.journal],
                                 ["accepted", "filtered" if deleted else "accepted"])
                self.assertEqual(attempted, [1] if deleted else [1, 2])

    def test_omp_watcher_retries_transient_receipt_failure_before_readiness(self):
        import runpy

        root = Path(__file__).resolve().parents[1]
        main = runpy.run_path(str(root / "integrations/issue-channel/adapters/omp/otto/otto_watcher.py"))["main"]
        self.evidence.record(1, self.body)
        receipt = self.evidence.receipts["receipt-1"]
        frames = []
        owner = self

        class Store:
            failed = True

            def load(self, receipt_id):
                if self.failed:
                    raise TimeoutError("service timeout")
                return receipt

        store = Store()

        class Transport:
            def __init__(self, _stdin, _stdout, _timeout):
                self._stop = self

            def stop_requested(self):
                return False

            def send(self, frame):
                frames.append(frame)

            def request(self, frame, timeout):
                frames.append(frame)
                return {"ok": True, "receipt": "native"}

            def wait(self, interval):
                if frames[-1]["type"] == "error":
                    owner.assertLessEqual(interval, 5)
                    owner.assertEqual(load_delivery_state(path).scan, {})
                    store.failed = False
                    return False
                owner.assertEqual(frames[-1]["type"], "ready")
                return True

        initial = {
            "ottoPath": str(root), "workspace": str(root), "repository": self.board["repository"],
            "rootIssue": 1, "run": self.board["run"], "name": self.recipient["recipient_role"],
            "session": self.recipient["recipient_session"], "ackTimeoutSeconds": 1,
            "pollSeconds": 30, "trusted": [self.shared], "sessionId": "session", "baseline": False,
        }
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "delivery.json"
            config = {**initial, "stateDir": temporary}
            globals_ = {"_load_config": lambda: config, "_board_type_extensions": lambda _: {},
                        "Transport": Transport}
            policy = replace(self.evidence.policy, store=store)
            with patch.dict(main.__globals__, globals_), patch.dict(
                    os.environ, {"OTTO_BOARD_RECEIPTS": "host-binding"}), patch(
                    "otto.bootstrap.board_receipts.configured_reader", return_value=policy), patch.object(
                    boards, "default_board_reader", side_effect=lambda **_: self.reader(
                        comment(1, self.body, self.shared))), patch.object(sys, "path", list(sys.path)):
                self.assertEqual(main(), 0)
            self.assertEqual([frame["type"] for frame in frames], ["error", "wake", "ready"])
            self.assertEqual(load_delivery_state(path).journal[0].state, "woken")


    def test_receipts_refuse_role_swaps_edits_and_replay_at_other_native_ids(self):
        for context in ({"role": "lead"}, {"generation": 6}, {"repository_id": 72},
                        {"target": "issues/2"}, {"github_object_id": "2"}, {"operation": "other"}):
            with self.subTest(context=context):
                self.evidence.record(1, self.body)
                valid = self.evidence.receipts["receipt-1"]
                self.evidence.receipts["receipt-1"] = replace(valid, context=replace(valid.context, **context))
                self.assertEqual(read_messages(self.reader(comment(1, self.body, self.shared)),
                                               **self.board, receipt_policy=self.evidence.policy), ())
        for actual, claimed in (("chairman", "lead"), ("lead", "chairman")):
            with self.subTest(actual=actual, claimed=claimed):
                body = board_text(from_role=claimed)
                self.evidence.record(1, body, role=actual)
                self.assertEqual(read_messages(self.reader(comment(1, body, self.shared)),
                                               **self.board, receipt_policy=self.evidence.policy), ())
        self.evidence.record(1, self.body)
        self.evidence.expectations[BoardCommentLocation(71, 1, 2)] = self.evidence.expectations[
            BoardCommentLocation(71, 1, 1)]
        reader = self.reader(comment(1, self.body + "changed", self.shared),
                             comment(2, self.body, self.shared))
        self.assertEqual(read_messages(reader, **self.board, receipt_policy=self.evidence.policy), ())
        self.evidence.now += timedelta(minutes=5)
        reader = self.reader(comment(1, self.body, self.shared))
        self.assertEqual(read_messages(reader, **self.board, receipt_policy=self.evidence.policy), ())

    def test_watch_waits_for_receipt_and_persists_admission_before_delivery(self):
        self.evidence.record(1, self.body)
        receipt = self.evidence.receipts.pop("receipt-1")
        reader = self.reader(comment(1, self.body, self.shared))
        state = initial_delivery_state(**self.board, **self.recipient)
        opts = {"trusted_authors": {self.shared}, "receipt_policy": self.evidence.policy}
        owner = self

        class Adapter(AcceptingAdapter):
            def deliver(self, batch):
                saved = load_delivery_state(path)
                owner.assertEqual(saved.journal[0].state, "pending")
                owner.assertEqual(saved.journal[0].attribution_key, batch[0].attribution_key)
                owner.assertTrue(saved.journal[0].attribution_key)
                return super().deliver(batch)

        adapter = Adapter()
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "board.json"
            with self.assertRaisesRegex(BoardReadError, "missing broker record"):
                boards.watch_board_file(reader, path, state, adapter=adapter, **opts)
            self.assertEqual(load_delivery_state(path).scan, {})
            self.assertTrue(load_delivery_state(path).receipt_scope)
            self.assertEqual(adapter.batches, [])
            with self.assertRaisesRegex(BoardReadError, "scope differs"):
                boards.watch_board_file(reader, path, state, adapter=adapter)
            self.evidence.receipts["receipt-1"] = receipt
            accepted = boards.watch_board_file(reader, path, state, adapter=adapter, **opts)
            self.assertEqual(accepted.state.journal[0].state, "accepted")
            self.evidence.now += timedelta(minutes=5)
            self.assertFalse(boards.watch_board_file(reader, path, state, adapter=adapter, **opts).batch)
            self.assertEqual(len(adapter.batches), 1)
            with self.assertRaisesRegex(BoardReadError, "scope differs"):
                boards.watch_board_file(reader, path, state, adapter=adapter)
            with self.assertRaisesRegex(BoardReadError, "scope differs"):
                boards.watch_board_file(self.reader(scope="other"), path, state, adapter=adapter, **opts)
        with self.assertRaisesRegex(BoardReadError, "durable delivery journal"):
            watch_board(reader, state, adapter=adapter, **opts)


class BoardReadWatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "cache"

    def reader(self, transport, scope="scope-a"):
        return ConditionalBoardReader(transport, scope=scope, cache_dir=self.cache)

    def read(self, transport, **kwargs):
        kwargs.setdefault("repository", "example/board-repo")
        kwargs.setdefault("root_issue", 1)
        kwargs.setdefault("run", "run-1")
        kwargs.setdefault("recipient_role", "manager")
        kwargs.setdefault("recipient_session", "mgr-1")
        return read_board(self.reader(transport), **kwargs)

    def cli(self, transport, *args, cache=None):
        """Run the production `otto board read` dispatcher against a fake transport."""
        from otto.cli import main

        out, err = io.StringIO(), io.StringIO()
        with patch.object(board_reader, "_gh_transport", transport), \
                patch.object(board_reader, "board_credential_scope", return_value="cli-scope"), \
                redirect_stdout(out), redirect_stderr(err):
            code = main(["board", "read", "--repo", "example/board-repo", "--issue", "1",
                         "--run", "run-1", "--to", "manager", "--to-session", "mgr-1",
                         "--cache-dir", str(cache or self.cache), *args])
        return code, out.getvalue(), err.getvalue()

    def test_get_issue_accepts_mixed_case_repository_url_and_rejects_mismatch(self):
        mixed = {
            "number": 1,
            "comments": 0,
            "body": "",
            "repository_url": "https://api.github.com/repos/PeterOmallet/2nd-Renaissance-Man",
        }
        reader = self.reader(lambda endpoint, etag: FetchResult(200, '"e1"', mixed), scope="mixed")
        self.assertEqual(reader.get_issue("peteromallet/2nd-renaissance-man", 1)["number"], 1)

        for bad_url in ("https://api.github.com/repos/other/repo", 123, None):
            bad = dict(mixed, repository_url=bad_url)
            bad_reader = self.reader(lambda endpoint, etag, payload=bad: FetchResult(200, None, payload),
                                     scope=f"bad-{bad_url}")
            with self.assertRaisesRegex(BoardReadError, "returned a malformed issue"):
                bad_reader.get_issue("peteromallet/2nd-renaissance-man", 1)

    def test_cursor_watermark_and_proposed_scan(self):
        transport = FakeTransport({1: issue(1, 3)}, {1: [
            comment(11, board_text("m-1")), comment(12, board_text("m-2")),
            comment(13, board_text("m-3"))]})
        first = self.read(transport)
        self.assertEqual([m.comment_id for m in first.messages], [11, 12, 13])
        self.assertEqual(first.proposed_scan, {1: 13})
        second = self.read(transport, scan=first.proposed_scan)
        self.assertEqual(second.messages, ())
        self.assertEqual(second.proposed_scan, {1: 13})
        marked = self.read(transport, watermark={1: 12})
        self.assertEqual([m.comment_id for m in marked.messages], [13])

    def test_wake_filter_separates_action_from_status_and_wrong_recipients(self):
        unbound = BoardMessage("run-1", "m-unbound", "author", "manager", "REQUEST",
                               None, "x\n")
        transport = FakeTransport({1: issue(1, 9)}, {1: [
            comment(1, board_text("m-act")),
            comment(2, board_text("m-status", message_type="STATUS")),
            comment(3, board_text("m-other-role", to_role="lead")),
            comment(4, board_text("m-other-session", to_session="other-9")),
            comment(5, board_text("m-wrong-run", run="run-2")),
            comment(6, "not a board message\n"),
            comment(7, board_text("m-surprise", message_type="STATUS").replace(
                "type: STATUS", "type: SURPRISE")),
            comment(8, format_message(unbound)),
            comment(9, board_text("m-broadcast", to_session="all")),
        ]})
        kinds = [(m.comment_id, m.classification) for m in self.read(transport).messages]
        self.assertEqual(kinds, [
            (1, ACTIONABLE), (2, INFORMATIONAL), (3, FILTERED_WRONG_RECIPIENT),
            (4, FILTERED_WRONG_RECIPIENT), (5, FILTERED_WRONG_RUN),
            (6, FILTERED_MALFORMED), (7, FILTERED_UNKNOWN_TYPE),
            (8, FILTERED_UNBOUND_SESSION), (9, FILTERED_BROADCAST)])

    def test_untrusted_author_is_filtered_when_allowlist_given(self):
        transport = FakeTransport({1: issue(1, 1)},
                                  {1: [comment(1, board_text("m-1"), author="mallory")]})
        result = self.read(transport, trusted_authors={"sender"})
        self.assertEqual(result.messages[0].classification, "filtered_untrusted_author")

    def test_full_board_continues_past_comment_cap(self):
        full = [comment(i, board_text(f"m-{i}", message_type="STATUS"))
                for i in range(1, 2501)]
        successor = ("otto-board-continuation: successor=example/board-repo#2 "
                     "board=board-x run=run-1\ncontinued here")
        predecessor = ("otto-board-continuation: predecessor=example/board-repo#1 "
                       "board=board-x run=run-1\ncontinued from #1")
        transport = FakeTransport(
            {1: issue(1, 2500, successor), 2: issue(2, 1, predecessor)},
            {1: full, 2: [comment(9001, board_text("m-after-cap"))]})
        result = self.read(transport, logical_board="board-x", scan={1: 2500})
        self.assertEqual(result.segments, (1, 2))
        self.assertEqual([(m.segment_issue, m.classification) for m in result.messages],
                         [(2, ACTIONABLE)])
        marks = capture_watermark(self.reader(transport), repository="example/board-repo",
                                  root_issue=1, run="run-1", logical_board="board-x")
        self.assertEqual(marks, {1: 2500, 2: 9001})

    def test_continuation_rejects_cycle_and_cross_run_jump(self):
        to_two = ("otto-board-continuation: successor=example/board-repo#2 "
                  "board=b run=run-1\n")
        to_one = ("otto-board-continuation: predecessor=example/board-repo#1 "
                  "board=b run=run-1\n"
                  "otto-board-continuation: successor=example/board-repo#1 "
                  "board=b run=run-1\n")
        cyclic = FakeTransport({1: issue(1, 0, to_two), 2: issue(2, 0, to_one)},
                               {1: [], 2: []})
        with self.assertRaisesRegex(BoardReadError, "cycle"):
            self.read(cyclic)
        self.cache = Path(self.tmp.name) / "cache-cross"  # no stale cyclic bodies
        cross = FakeTransport(
            {1: issue(1, 0, to_two.replace("run=run-1", "run=run-9")),
             2: issue(2, 0, to_one)},
            {1: [], 2: []})
        with self.assertRaisesRegex(BoardReadError, "run"):
            self.read(cross)

    def test_plan_chain_includes_earlier_boards_from_a_move(self):
        first = ("otto-board-continuation: successor=example/board-repo#2 "
                 "board=board-x run=run-1\nfirst board")
        second = ("otto-board-continuation: predecessor=example/board-repo#1 "
                  "board=board-x run=run-1\n"
                  "otto-board-continuation: successor=example/board-repo#3 "
                  "board=board-x run=run-1\nsecond board")
        third = ("otto-board-continuation: predecessor=example/board-repo#2 "
                 "board=board-x run=run-1\ncurrent board")
        transport = FakeTransport(
            {1: issue(1, 1, first), 2: issue(2, 0, second), 3: issue(3, 0, third)},
            {1: [comment(1, board_text("m-old"))], 2: [], 3: []})
        result = self.read(transport, root_issue=3, logical_board="board-x")
        self.assertEqual(result.segments, (1, 2, 3))
        self.assertEqual([(m.segment_issue, m.comment_id) for m in result.messages],
                         [(1, 1)])
        segments = boards.resolve_plan_segments(
            self.reader(transport), repository="example/board-repo", root_issue=3,
            run="run-1", logical_board="board-x")
        self.assertEqual(tuple(number for number, _ in segments), (1, 2, 3))
        self.assertEqual([issue["body"] for _, issue in segments],
                         [first, second, third])

    def test_plan_chain_requires_reciprocal_forward_links(self):
        second = ("otto-board-continuation: predecessor=example/board-repo#1 "
                  "board=board-x run=run-1\nsecond board")
        transport = FakeTransport({1: issue(1, 0, "unlinked"), 2: issue(2, 0, second)},
                                 {1: [], 2: []})
        with self.assertRaisesRegex(BoardReadError, "does not link forward"):
            boards.resolve_plan_segments(
                self.reader(transport), repository="example/board-repo", root_issue=2,
                run="run-1", logical_board="board-x")

    def test_unchanged_read_uses_conditional_cache(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})
        first = self.read(transport)
        transport.requests.clear()
        second = self.read(transport)  # new reader, same scope and cache dir
        self.assertEqual([m.comment_id for m in second.messages],
                         [m.comment_id for m in first.messages])
        self.assertEqual(second.cache_stats["cache_hits"], second.cache_stats["requests"])
        self.assertGreater(second.cache_stats["requests"], 0)
        self.assertTrue(all(etag == '"v1"' for _ep, etag in transport.requests))
        transport.requests.clear()
        other = read_board(self.reader(transport, scope="scope-b"),
                           repository="example/board-repo", root_issue=1, run="run-1",
                           recipient_role="manager", recipient_session="mgr-1")
        self.assertEqual(other.cache_stats["cache_hits"], 0)
        self.assertTrue(all(etag is None for _ep, etag in transport.requests))

    def test_unchanged_read_accepts_weak_200_then_strong_304_etags(self):
        import subprocess

        payloads = [issue(1, 1), [comment(1, board_text("m-1"))]]
        validators = ['"issue-v1"', '"comments-v1"']
        responses = [subprocess.CompletedProcess(
            [], 0, stdout=f"HTTP/2.0 200 OK\r\nETag: W/{etag}\r\n\r\n"
            + json.dumps(payload), stderr="")
            for etag, payload in zip(validators, payloads)]
        responses += [subprocess.CompletedProcess(
            [], 1, stdout=f"HTTP/2.0 304 Not Modified\r\nETag: {etag}\r\n\r\n",
            stderr="") for etag in validators]
        with patch.object(boards.subprocess, "run", side_effect=responses) as run:
            # Separate invocations share the cache, credentials and exact session.
            first = self.read(boards._gh_transport)
            second = self.read(boards._gh_transport)
        self.assertEqual(second.messages, first.messages)
        self.assertEqual(second.messages[0].body, board_text("m-1"))
        self.assertEqual(second.proposed_scan, {1: 1})
        self.assertTrue(second.complete)
        self.assertEqual(first.cache_stats, {"requests": 2, "cache_hits": 0, "cache_misses": 2})
        self.assertEqual(second.cache_stats, {"requests": 2, "cache_hits": 2, "cache_misses": 0})
        self.assertEqual(run.call_count, 4)
        for index, etag in enumerate(validators):
            initial, repeated = (run.call_args_list[n].args[0]
                                 for n in (index, index + 2))
            self.assertFalse(any(arg.startswith("If-None-Match:") for arg in initial))
            self.assertIn(f"If-None-Match: W/{etag}", repeated)
            self.assertEqual(initial[-1], repeated[-1])

    def test_304_with_nonmatching_opaque_validator_is_refused(self):
        import subprocess

        endpoint = "/repos/example/board-repo/issues/1"
        for index, (cached, returned) in enumerate((
            ('W/"v1"', '"v2"'), ('"v1"', 'W/"v2"'),
            ('W/"v1"', '"V1"'), ('W/"W/v1"', '"v1"'),
        )):
            responses = [
                subprocess.CompletedProcess(
                    [], 0, stdout=f"HTTP/2.0 200 OK\r\nETag: {cached}\r\n\r\n"
                    + json.dumps(issue(1, 0)), stderr=""),
                subprocess.CompletedProcess(
                    [], 1, stdout=f"HTTP/2.0 304 Not Modified\r\nETag: {returned}\r\n\r\n",
                    stderr=""),
            ]
            with self.subTest(cached=cached, returned=returned), patch.object(
                    boards.subprocess, "run", side_effect=responses) as run:
                scope = f"mismatch-{index}"
                first = self.reader(boards._gh_transport, scope=scope)
                self.assertEqual(first.get_json(endpoint), issue(1, 0))
                second = self.reader(boards._gh_transport, scope=scope)
                with self.assertRaisesRegex(BoardReadError, "304 without a matching cached body"):
                    second.get_json(endpoint)
                self.assertEqual(second.stats["cache_hits"], 0)
                self.assertIn(f"If-None-Match: {cached}", run.call_args_list[1].args[0])

    def test_304_without_cached_body_and_failed_page_are_visible(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})
        transport.force_304 = True
        with self.assertRaisesRegex(BoardReadError, "304"):
            self.read(transport)
        many = [comment(i, board_text(f"m-{i}")) for i in range(1, 151)]
        paged = FakeTransport({1: issue(1, 150)}, {1: many})
        paged.fail_page_two = True
        with self.assertRaisesRegex(BoardReadError, "boom"):
            self.read(paged)

    def _state(self, **kwargs):
        kwargs.setdefault("repository", "example/board-repo")
        kwargs.setdefault("root_issue", 1)
        kwargs.setdefault("run", "run-1")
        kwargs.setdefault("recipient_role", "manager")
        kwargs.setdefault("recipient_session", "mgr-1")
        return initial_delivery_state(**kwargs)

    def test_watch_journals_before_signalling_and_advances_frontier(self):
        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, board_text("m-1")), comment(2, board_text("m-2"))]})
        state_path = Path(self.tmp.name) / "state.json"
        seen_at_signal = []

        class CheckingAdapter:
            def deliver(self, batch):
                saved = load_delivery_state(state_path)
                seen_at_signal.append([e.state for e in saved.journal])
                return DeliveryOutcome("accepted", receipt="r-1")

        result = watch_board(self.reader(transport), self._state(),
                             adapter=CheckingAdapter(),
                             persist=lambda s: save_delivery_state(state_path, s))
        self.assertEqual(seen_at_signal, [["pending", "pending"]])
        self.assertEqual([m.comment_id for m in result.batch], [1, 2])
        self.assertEqual((result.state.frontier_segment,
                          result.state.frontier_comment_id), (1, 2))
        self.assertEqual(result.state.acknowledged, ())
        acked = acknowledge(result.state, ["m-1"])
        self.assertEqual(acked.acknowledged, ("m-1",))
        self.assertEqual(load_delivery_state(state_path).frontier_comment_id, 2)

    def test_watch_wrong_recipient_never_signals_but_frontier_advances(self):
        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, board_text("m-other", to_role="lead")),
            comment(2, board_text("m-status", message_type="STATUS"))]})
        adapter = AcceptingAdapter()
        result = watch_board(self.reader(transport), self._state(), adapter=adapter)
        self.assertEqual(adapter.batches, [])
        self.assertEqual(result.outcome, None)
        self.assertEqual([e.state for e in result.state.journal],
                         ["filtered", "informational"])
        self.assertEqual(result.state.frontier_comment_id, 2)
        self.assertEqual(result.pending, ())

    def test_watch_unknown_pauses_then_reconcile_does_not_resend(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})

        class UnknownAdapter:
            def deliver(self, batch):
                return DeliveryOutcome("unknown", reason="lost ack")

        first = watch_board(self.reader(transport), self._state(), adapter=UnknownAdapter())
        self.assertIsNone(first.state.frontier_segment)
        self.assertEqual([e.state for e in first.pending], ["unknown"])
        self.assertIsNotNone(first.next_mover)

        class ReconcilingAdapter:
            def deliver(self, batch):
                raise AssertionError("must not resend a journalled message")

            def reconcile(self, entry):
                return DeliveryOutcome("accepted", receipt="found-r1")

        second = watch_board(self.reader(transport), first.state,
                             adapter=ReconcilingAdapter())
        self.assertEqual(second.batch, ())
        self.assertEqual(second.pending, ())
        self.assertEqual(second.state.frontier_comment_id, 1)

    def test_watch_duplicate_logical_id_and_changed_payload_conflict(self):
        transport = FakeTransport({1: issue(1, 3)}, {1: [
            comment(1, board_text("m-dup", body="same\n")),
            comment(2, board_text("m-dup", body="same\n")),
            comment(3, board_text("m-dup", body="changed\n"))]})
        adapter = AcceptingAdapter()
        result = watch_board(self.reader(transport), self._state(), adapter=adapter)
        self.assertEqual([[m.comment_id for m in b] for b in adapter.batches], [[1]])
        self.assertEqual([e.state for e in result.state.journal],
                         ["accepted", "duplicate", "conflict"])
        self.assertEqual([e.comment_id for e in result.conflicts], [3])
        self.assertEqual(result.state.frontier_comment_id, 2)

    def test_watch_unsupported_is_retried_not_blocked_forever(self):
        # `unsupported` is confirmed non-submission (HB-1 section 6.2): a later
        # poll with a real adapter must signal the journalled message, not
        # pause on it forever as if its outcome were unknown.
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})
        first = watch_board(self.reader(transport), self._state())
        self.assertEqual([e.state for e in first.pending], ["unsupported"])
        adapter = AcceptingAdapter()
        second = watch_board(self.reader(transport), first.state, adapter=adapter)
        self.assertEqual([[m.comment_id for m in b] for b in adapter.batches], [[1]])
        self.assertEqual(second.pending, ())
        self.assertEqual(second.state.frontier_comment_id, 1)
        self.assertEqual([e.state for e in second.state.journal], ["accepted"])

    def test_malformed_delivery_state_is_a_read_error(self):
        path = Path(self.tmp.name) / "broken.json"
        path.write_text('{"version": 1}', encoding="utf-8")
        with self.assertRaises(BoardReadError):
            load_delivery_state(path)
        path.write_text('{"version": 1, "repository": "example/board-repo",'
                        ' "root_issue": 1, "run": "run-1",'
                        ' "recipient_role": "manager",'
                        ' "watermark": {"x": 1}}', encoding="utf-8")
        with self.assertRaises(BoardReadError):
            load_delivery_state(path)

    def test_cli_board_read_and_watch(self):
        from otto.cli import main

        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, board_text("m-other", to_role="lead")),
            comment(2, board_text("m-2"))]})
        out = io.StringIO()
        with patch.object(board_reader, "_gh_transport", transport), \
                patch.object(board_reader, "board_credential_scope", return_value="cli-scope"), \
                redirect_stdout(out):
            status = main(["board", "read", "--repo", "example/board-repo", "--issue", "1",
                           "--run", "run-1", "--to", "manager", "--to-session", "mgr-1",
                           "--cache-dir", str(self.cache), "--json"])
        self.assertEqual(status, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual([m["classification"] for m in payload["messages"]],
                         [FILTERED_WRONG_RECIPIENT, ACTIONABLE])
        state_path = Path(self.tmp.name) / "cli-state.json"
        out, err = io.StringIO(), io.StringIO()
        with patch.object(board_reader, "_gh_transport", transport), \
                patch.object(board_reader, "board_credential_scope", return_value="cli-scope"), \
                redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as stopped:
            main(["board", "watch", "--repo", "example/board-repo", "--issue", "1",
                  "--run", "run-1", "--to", "manager", "--to-session", "mgr-1",
                  "--cache-dir", str(self.cache), "--state", str(state_path), "--json"])
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn("--binding-id", err.getvalue())
        self.assertEqual(out.getvalue(), "")
        self.assertFalse(state_path.exists())  # no placeholder adapter or second delivery store

    def test_cli_board_read_tail_is_the_last_messages_with_a_reread_cursor(self):
        transport = FakeTransport({1: issue(1, 3)}, {1: [
            comment(11, board_text("m-1")), comment(12, board_text("m-2")),
            comment(13, board_text("m-3"))]})
        code, out, err = self.cli(transport, "--tail", "2", "--json")
        self.assertEqual((code, err), (0, ""))
        payload = json.loads(out)
        self.assertEqual([m["comment_id"] for m in payload["messages"]], [12, 13])
        self.assertEqual(payload["proposed_scan"], {"1": 11})
        # Saving the proposed scan re-reads exactly the tail, never more.
        code, out, _ = self.cli(transport, "--scan", "1:11", "--json")
        self.assertEqual(code, 0)
        self.assertEqual([m["comment_id"] for m in json.loads(out)["messages"]], [12, 13])
        # The text view names the same window and cursor as the JSON view.
        code, out, _ = self.cli(transport, "--tail", "1")
        self.assertEqual(code, 0)
        self.assertIn("#13 issue 1", out)
        self.assertNotIn("#11 issue 1", out)
        self.assertIn("proposed scan: 1:12", out)

    def test_cli_board_read_tail_zero_keeps_every_message(self):
        transport = FakeTransport({1: issue(1, 3)}, {1: [
            comment(11, board_text("m-1")), comment(12, board_text("m-2")),
            comment(13, board_text("m-3"))]})
        code, out, err = self.cli(transport, "--tail", "0", "--json")
        self.assertEqual((code, err), (0, ""))
        payload = json.loads(out)
        self.assertEqual([m["comment_id"] for m in payload["messages"]], [11, 12, 13])
        self.assertEqual(payload["proposed_scan"], {"1": 13})

    def test_cli_board_read_tail_never_redelivers_a_consumed_segment(self):
        successor = ("otto-board-continuation: successor=example/board-repo#2 "
                     "board=board-x run=run-1\n")
        predecessor = ("otto-board-continuation: predecessor=example/board-repo#1 "
                       "board=board-x run=run-1\n")
        transport = FakeTransport(
            {1: issue(1, 2, successor), 2: issue(2, 3, predecessor)},
            {1: [comment(1, board_text("m-1")), comment(2, board_text("m-2"))],
             2: [comment(3, board_text("m-3")), comment(4, board_text("m-4")),
                 comment(5, board_text("m-5"))]})
        code, out, err = self.cli(transport, "--board", "board-x", "--tail", "2", "--json")
        self.assertEqual((code, err), (0, ""))
        payload = json.loads(out)
        self.assertEqual([m["comment_id"] for m in payload["messages"]], [4, 5])
        # Segment 1 is not in the tail and stays consumed; segment 2 re-reads 4,5.
        self.assertEqual(payload["proposed_scan"], {"1": 2, "2": 3})
        code, out, _ = self.cli(transport, "--board", "board-x", "--json",
                                "--scan", "1:2", "--scan", "2:3")
        self.assertEqual(code, 0)
        self.assertEqual([m["comment_id"] for m in json.loads(out)["messages"]], [4, 5])

    def test_cli_board_read_refuses_a_negative_tail_before_any_read(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})
        code, out, err = self.cli(transport, "--tail", "-1", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("--tail must be zero or greater", err)
        self.assertEqual(transport.requests, [])

    def test_role_only_and_broadcast_reads_never_offer_automatic_wake(self):
        transport = FakeTransport({1: issue(1, 3)}, {1: [
            comment(1, board_text("m-broadcast", to_session="all")),
            comment(2, board_text("m-role", to_session="manager")),
            comment(3, format_message(BoardMessage(
                "run-1", "m-unbound", "author", "manager", "REQUEST", None, "act"))),
        ]})
        result = self.read(transport, recipient_session=None)
        self.assertEqual([m.classification for m in result.messages],
                         [FILTERED_BROADCAST, FILTERED_UNBOUND_SESSION,
                          FILTERED_UNBOUND_SESSION])

    def test_read_counts_empty_pages_and_refuses_short_or_reordered_observation(self):
        for count in (0, 100):
            with self.subTest(count=count):
                transport = FakeTransport({1: issue(1, count)}, {1: [
                    comment(n, board_text(f"m-{n}")) for n in range(1, count + 1)]})
                result = read_board(ConditionalBoardReader(transport, scope="coverage"),
                                    repository="example/board-repo", root_issue=1,
                                    run="run-1", recipient_role="manager")
                self.assertEqual(result.coverage["pages"], count // 100 + 1)
        for rows, count in (([], 1), ([comment(2, board_text("b")),
                                     comment(1, board_text("a"))], 2),
                            ([comment(1, board_text("a"))] * 2, 2)):
            with self.subTest(rows=rows, count=count):
                transport = FakeTransport({1: issue(1, count)}, {1: rows})
                with self.assertRaises(BoardReadError):
                    read_board(ConditionalBoardReader(transport, scope="short"),
                               repository="example/board-repo", root_issue=1,
                               run="run-1", recipient_role="manager")

    def test_edited_native_comment_below_scan_is_a_conflict(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})
        adapter = AcceptingAdapter()
        first = watch_board(self.reader(transport), self._state(), adapter=adapter)
        transport.comments[1][0] = comment(1, board_text("m-1", body="edited\n"),
                                           updated_at=EDIT_TIME)
        transport.touch("/repos/example/board-repo/issues/1/comments?per_page=100&page=1")
        second = watch_board(self.reader(transport), first.state, adapter=adapter)
        self.assertEqual(len(adapter.batches), 1)
        self.assertEqual([e.comment_id for e in second.conflicts], [1])
        self.assertIsNotNone(second.next_mover)

    def test_filtered_other_run_does_not_claim_this_runs_logical_id(self):
        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, board_text("m-1", run="other-run")),
            comment(2, board_text("m-1"))]})
        adapter = AcceptingAdapter()
        result = watch_board(self.reader(transport), self._state(), adapter=adapter)
        self.assertEqual([[m.comment_id for m in b] for b in adapter.batches], [[2]])
        self.assertEqual(result.conflicts, ())

    def test_new_work_waiting_behind_unknown_is_sent_after_reconciliation(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})

        class UnknownAdapter:
            def deliver(self, batch):
                return DeliveryOutcome("unknown", reason="lost reply")

        first = watch_board(self.reader(transport), self._state(), adapter=UnknownAdapter())
        transport.comments[1].append(comment(2, board_text("m-2")))
        transport.issues[1]["comments"] = 2
        for endpoint, _etag in transport.requests:
            transport.touch(endpoint)
        waiting = watch_board(self.reader(transport), first.state, adapter=UnknownAdapter())
        self.assertEqual(waiting.batch, ())

        class RecoveredAdapter(AcceptingAdapter):
            def reconcile(self, entry):
                if entry.comment_id != 1:
                    raise AssertionError("never submitted: must not need reconciliation")
                return DeliveryOutcome("accepted", receipt="found-1")

        adapter = RecoveredAdapter()
        final = watch_board(self.reader(transport), waiting.state, adapter=adapter)
        self.assertEqual([[m.comment_id for m in b] for b in adapter.batches], [[2]])
        self.assertEqual(final.pending, ())
        self.assertEqual(final.state.frontier_comment_id, 2)

    def test_retry_is_durably_pending_before_submission_and_crash_does_not_resend(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})
        path = Path(self.tmp.name) / "retry.json"
        def persist(state):
            return save_delivery_state(path, state)
        first = watch_board(self.reader(transport), self._state(), persist=persist)
        at_signal = []

        class CrashingAdapter:
            def deliver(self, batch):
                at_signal.extend(e.state for e in load_delivery_state(path).journal)
                raise KeyboardInterrupt("crash after native submission")

        with self.assertRaises(KeyboardInterrupt):
            watch_board(self.reader(transport), first.state,
                        adapter=CrashingAdapter(), persist=persist)
        self.assertEqual(at_signal, ["pending"])
        adapter = AcceptingAdapter()
        resumed = watch_board(self.reader(transport), load_delivery_state(path),
                              adapter=adapter, persist=persist)
        self.assertEqual(adapter.batches, [])
        self.assertEqual([e.state for e in resumed.pending], ["pending"])

    def test_acceptance_without_receipt_never_advances_delivery_frontier(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})
        for status in ("accepted", "queued"):
            with self.subTest(status=status):
                class UnprovenAdapter:
                    def deliver(self, batch):
                        return DeliveryOutcome(status)

                    def reconcile(self, entry):
                        return DeliveryOutcome(status)

                first = watch_board(self.reader(transport), self._state(),
                                    adapter=UnprovenAdapter())
                self.assertEqual([e.state for e in first.pending], ["unknown"])
                self.assertIsNone(first.state.frontier_segment)
                second = watch_board(self.reader(transport), first.state,
                                     adapter=UnprovenAdapter())
                self.assertEqual(second.batch, ())
                self.assertIsNone(second.state.frontier_segment)

    def test_duplicate_logical_message_reuses_receipt_across_polls(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})
        adapter = AcceptingAdapter()
        first = watch_board(self.reader(transport), self._state(), adapter=adapter)
        transport.comments[1].append(comment(2, board_text("m-1")))
        transport.issues[1]["comments"] = 2
        for endpoint, _etag in transport.requests:
            transport.touch(endpoint)
        second = watch_board(self.reader(transport), first.state, adapter=adapter)
        self.assertEqual(len(adapter.batches), 1)
        self.assertEqual(second.state.journal[1].state, "duplicate")
        self.assertEqual(second.state.journal[1].receipt, "receipt-1")

        original, duplicate = second.state.journal
        # A metadata-only edit on the accepted native observation must not
        # overwrite the original receipt or detach the duplicate's receipt.
        transport.comments[1][0] = comment(1, original.body, updated_at=EDIT_TIME)
        path = Path(self.tmp.name) / "duplicate-state.json"
        save_delivery_state(path, second.state)
        def poll():
            return boards.watch_board_file(ConditionalBoardReader(transport, scope="duplicate-edit"),
                                           path, self._state(), adapter=adapter)
        third = poll()
        self.assertIn(original, third.state.journal)
        self.assertIn(duplicate, third.state.journal)
        self.assertEqual([(e.comment_id, e.receipt) for e in third.conflicts], [(1, None)])
        self.assertEqual(third.conflicts[0].digest, original.digest)
        # Editing the duplicate itself also preserves its historical receipt,
        # but gives the changed observation no receipt or wake permission.
        transport.comments[1][1] = comment(2, board_text("m-1", body="changed"), updated_at=EDIT_TIME)
        transport.comments[1].append(comment(3, original.body))
        transport.issues[1]["comments"] = 3
        fourth = poll()
        self.assertIn(original, fourth.state.journal)
        self.assertIn(duplicate, fourth.state.journal)
        self.assertEqual([(e.comment_id, e.receipt) for e in fourth.conflicts], [(1, None), (2, None)])
        replay = next(e for e in fourth.state.journal if e.comment_id == 3)
        self.assertEqual((replay.state, replay.receipt), ("duplicate", "receipt-1"))
        self.assertEqual(len(adapter.batches), 1)
        self.assertEqual(poll().batch, ())
        self.assertEqual(len(adapter.batches), 1)

    def test_file_watch_holds_guard_across_load_signal_and_final_save(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("m-1"))]})
        path = Path(self.tmp.name) / "new-directory" / "state.json"
        owner = self

        class GuardCheckingAdapter:
            def deliver(self, batch):
                saved = load_delivery_state(path)
                owner.assertEqual([e.state for e in saved.journal], ["pending"])
                with owner.assertRaisesRegex(BoardReadError, "locked"):
                    boards.watch_board_file(owner.reader(transport), path, owner._state())
                return DeliveryOutcome("accepted", receipt="durable-1")

        result = boards.watch_board_file(self.reader(transport), path, self._state(),
                                         adapter=GuardCheckingAdapter())
        self.assertEqual(result.pending, ())
        self.assertEqual(load_delivery_state(path).frontier_comment_id, 1)
        adapter = AcceptingAdapter()
        boards.watch_board_file(self.reader(transport), path, self._state(), adapter=adapter)
        self.assertEqual(adapter.batches, [])

    def test_delivery_state_rejects_invalid_marks_and_journal_before_replay(self):
        valid = self._state().to_dict()
        for changes in ({"scan": {"1": -1}}, {"scan": {"1": True}},
                        {"root_issue": True}, {"binding_generation": 0},
                        {"recipient_role": ""}, {"journal": [{}]},
                        {"segments": [1, 1]}, {"watermark": {"0": 1}}):
            with self.subTest(changes=changes):
                with self.assertRaises(BoardReadError):
                    boards.BoardDeliveryState.from_dict({**valid, **changes})

    def test_malformed_continuation_marker_is_not_an_end_of_chain(self):
        transport = FakeTransport({1: issue(1, 0,
            "otto-board-continuation: successor=example/board-repo#2 board=b\n")},
            {1: []})
        with self.assertRaisesRegex(BoardReadError, "continuation"):
            self.read(transport)

    def test_cli_read_includes_message_body(self):
        from otto.cli import main
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text())]})
        for output in ([], ["--json"]):
            with self.subTest(output=output), \
                    patch.object(board_reader, "_gh_transport", transport), \
                    patch.object(board_reader, "board_credential_scope", return_value="cli"), \
                    redirect_stdout(io.StringIO()) as out:
                status = main(["board", "read", "--repo", "example/board-repo",
                               "--issue", "1", "--run", "run-1", "--to", "manager",
                               "--to-session", "mgr-1", "--cache-dir", str(self.cache),
                               *output])
                self.assertEqual(status, 0)
                if output:
                    self.assertEqual(json.loads(out.getvalue())["messages"][0]["body"],
                                     board_text())
                else:
                    self.assertIn("Please act.", out.getvalue())

    def test_unsupported_reconciliation_does_not_authorize_another_submission(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text())]})

        class LostReplyAdapter:
            def deliver(self, batch):
                return DeliveryOutcome("unknown", reason="submission reply lost")

        class CannotReconcile(AcceptingAdapter):
            def reconcile(self, entry):
                return DeliveryOutcome("unsupported", reason="reconcile unavailable")

        first = watch_board(self.reader(transport), self._state(), adapter=LostReplyAdapter())
        adapter = CannotReconcile()
        second = watch_board(self.reader(transport), first.state, adapter=adapter)
        self.assertEqual(adapter.batches, [])
        self.assertEqual([e.state for e in second.pending], ["unknown"])

    def test_pending_delivery_is_not_replayed_after_a_failed_observation_or_save(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text())]})
        path = Path(self.tmp.name) / "state.json"
        adapter = AcceptingAdapter()

        def failing_save(state):
            raise OSError("disk full")

        with self.assertRaisesRegex(OSError, "disk full"):
            watch_board(self.reader(transport), self._state(), adapter=adapter,
                        persist=failing_save)
        self.assertEqual(adapter.batches, [])
        first = boards.watch_board_file(self.reader(transport), path, self._state())
        before = path.read_bytes()
        broken = FakeTransport({1: issue(1, 150)}, {1: [
            comment(n, board_text(f"m-{n}")) for n in range(1, 151)]})
        broken.fail_page_two = True
        with self.assertRaisesRegex(BoardReadError, "boom"):
            boards.watch_board_file(ConditionalBoardReader(broken, scope="broken"),
                                    path, self._state(), adapter=adapter)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(load_delivery_state(path), first.state)
        self.assertEqual(adapter.batches, [])

    def test_prelaunch_watermark_survives_restart_and_does_not_skip_launch_gap(self):
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, board_text("old"))]})
        path = Path(self.tmp.name) / "state.json"
        adapter = AcceptingAdapter()
        first = boards.watch_board_file(self.reader(transport), path, self._state(),
                                        capture=True, adapter=adapter)
        self.assertEqual(first.state.watermark, {1: 1})
        self.assertEqual(adapter.batches, [])
        transport.comments[1].append(comment(2, board_text("launch-gap")))
        transport.issues[1]["comments"] = 2
        for endpoint, _etag in transport.requests:
            transport.touch(endpoint)
        second = boards.watch_board_file(self.reader(transport), path, self._state(),
                                         adapter=adapter)
        self.assertEqual([[m.comment_id for m in b] for b in adapter.batches], [[2]])
        self.assertEqual(second.state.watermark, {1: 1})
        before = path.read_bytes()
        with self.assertRaisesRegex(BoardReadError, "only for creating"):
            boards.watch_board_file(self.reader(transport), path, self._state(), capture=True)
        with self.assertRaisesRegex(BoardReadError, "do not match"):
            boards.watch_board_file(self.reader(transport), path,
                                    self._state(binding_generation=2))
        self.assertEqual(path.read_bytes(), before)

    def test_informational_message_cannot_be_redefined_as_action_under_one_id(self):
        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, board_text("m-1", message_type="STATUS")),
            comment(2, board_text("m-1", message_type="REQUEST"))]})
        adapter = AcceptingAdapter()
        result = watch_board(self.reader(transport), self._state(), adapter=adapter)
        self.assertEqual(adapter.batches, [])
        self.assertEqual([e.comment_id for e in result.conflicts], [2])

    def test_reader_memo_cache_corruption_and_http_failures_remain_visible(self):
        transport = FakeTransport({1: issue(1, 0)}, {1: []})
        reader = self.reader(transport)
        marks = capture_watermark(reader, repository="example/board-repo", root_issue=1,
                                  run="run-1")
        read_board(reader, repository="example/board-repo", root_issue=1, run="run-1",
                   recipient_role="manager", watermark=marks)
        self.assertEqual(len(transport.requests), 2)
        for cached in self.cache.glob("*.json"):
            cached.write_text("{broken", encoding="utf-8")
        transport.requests.clear()
        self.read(transport)
        self.assertTrue(all(etag is None for _endpoint, etag in transport.requests))
        for status in (401, 403, 429, 500):
            with self.subTest(status=status), self.assertRaisesRegex(BoardReadError, str(status)):
                read_board(ConditionalBoardReader(
                    lambda endpoint, etag: FetchResult(status, None), scope="unavailable"),
                    repository="example/board-repo", root_issue=1, run="run-1",
                    recipient_role="manager")

    def test_gh_transport_handles_conditional_status_and_rejects_bad_json(self):
        import subprocess
        endpoint = "/repos/example/board-repo/issues/1"
        for output, code, expected in (
            ('HTTP/2.0 200 OK\r\nETag: "v1"\r\n\r\n{"number": 1}', 0, 200),
            ('HTTP/2.0 304 Not Modified\r\nETag: "v1"\r\n\r\n', 1, 304),
            ('HTTP/2.0 200 OK\n\nnot-json', 0, None),
            ('HTTP/2.0 401 Unauthorized\n\n{}', 1, None),
        ):
            with self.subTest(expected=expected), patch.object(
                    boards.subprocess, "run", return_value=subprocess.CompletedProcess(
                        [], code, stdout=output, stderr="private provider detail")) as run:
                if expected is None:
                    with self.assertRaises(BoardReadError) as error:
                        boards._gh_transport(endpoint, '"v1"')
                    self.assertNotIn("private provider detail", str(error.exception))
                else:
                    response = boards._gh_transport(endpoint, '"v1"')
                    self.assertEqual(response.status, expected)
                self.assertIn('If-None-Match: "v1"', run.call_args.args[0])
                self.assertEqual(run.call_args.args[0][-1], endpoint)

    def test_unavailable_credential_context_cannot_reuse_a_shared_cache_scope(self):
        import subprocess
        with patch.dict(boards.os.environ, {}, clear=True), patch.object(
                boards.subprocess, "run", return_value=subprocess.CompletedProcess(
                    [], 1, stdout="", stderr="not logged in")):
            with self.assertRaisesRegex(BoardReadError, "credential context"):
                boards.board_credential_scope()

    def test_broker_gh_host_resolves_a_credential_scope_without_a_raw_token(self):
        run = BrokerGhRun({1: issue(1, 0)}, {1: []})
        with patch.dict(boards.os.environ, {}, clear=True), patch.object(
                boards.subprocess, "run", new=run):
            scope = boards.board_credential_scope()
        self.assertTrue(scope.startswith("ctx-"))
        self.assertEqual(run.calls[0], ["gh", "auth", "token", "--hostname", "github.com"])
        self.assertEqual(
            run.calls[1:],
            [["gh", "api", "--hostname", "github.com", "/installation/repositories"]])

    def test_broker_gh_host_reads_a_board_through_the_default_reader(self):
        run = BrokerGhRun({1: issue(1, 2)},
                          {1: [comment(11, board_text("m-1")), comment(12, board_text("m-2"))]})
        with patch.dict(boards.os.environ, {}, clear=True), patch.object(
                boards.subprocess, "run", new=run):
            reader = boards.default_board_reader(cache_dir=self.cache)
            result = read_board(reader, repository="example/board-repo", root_issue=1,
                                run="run-1", recipient_role="manager",
                                recipient_session="mgr-1")
        self.assertEqual([m.message.message_id for m in result.messages if m.message],
                         ["m-1", "m-2"])

    def test_broker_gh_failure_modes_still_fail_closed(self):
        for run in (BrokerGhRun({1: issue(1, 1)}, {1: []}, refuse_api=True),
                    BrokerGhRun({1: issue(1, 1)}, {1: []}, missing=True),
                    BrokerGhRun({1: issue(1, 1)}, {1: []}, probe_body="not-json")):
            with self.subTest(run=run), patch.dict(boards.os.environ, {}, clear=True), \
                    patch.object(boards.subprocess, "run", new=run):
                with self.assertRaisesRegex(BoardReadError, "credential context"):
                    boards.board_credential_scope()

    def test_a_raw_token_never_consults_the_gh_cli(self):
        run = BrokerGhRun({1: issue(1, 1)}, {1: []}, missing=True)
        with patch.dict(boards.os.environ, {"GH_TOKEN": "raw-token"}, clear=True), \
                patch.object(boards.subprocess, "run", new=run):
            scope = boards.board_credential_scope()
        self.assertTrue(scope.startswith("ctx-"))
        self.assertEqual(run.calls, [])

    def test_broker_gh_scope_forwards_workspace_cwd_and_broker_timeout(self):
        import subprocess
        seen = []

        def fake_run(command, **kwargs):
            seen.append((list(command), kwargs))
            if command[1:3] == ["auth", "token"]:
                return subprocess.CompletedProcess(command, 4, stdout="", stderr="no raw token")
            return subprocess.CompletedProcess(
                command, 0, stdout=json.dumps({"total_count": 1, "repositories": []}), stderr="")

        self.cache.mkdir(parents=True, exist_ok=True)
        with patch.dict(boards.os.environ, {}, clear=True), \
                patch.object(boards.subprocess, "run", side_effect=fake_run):
            scope = boards.board_credential_scope(cwd=self.cache)
        self.assertEqual(scope, "ctx-gh-cli")
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[1][0], ["gh", "api", "--hostname", "github.com",
                                      "/installation/repositories"])
        self.assertEqual(seen[1][1].get("cwd"), str(self.cache))
        self.assertGreaterEqual(seen[1][1].get("timeout", 0), 45)

    def test_broker_gh_scope_retries_with_repository_when_outside_git_checkout(self):
        import subprocess
        calls = []

        def fake_run(command, **_kwargs):
            calls.append(list(command))
            if command[1:3] == ["auth", "token"]:
                return subprocess.CompletedProcess(command, 4, stdout="", stderr="no raw token")
            if command[1:3] == ["-R", "banodoco/otto"]:
                return subprocess.CompletedProcess(
                    command, 0, stdout=json.dumps({"total_count": 1, "repositories": []}), stderr="")
            return subprocess.CompletedProcess(
                command, 1, stdout="", stderr="fatal: not a git repository")

        with patch.dict(boards.os.environ, {}, clear=True), \
                patch.object(boards.subprocess, "run", side_effect=fake_run):
            scope = boards.board_credential_scope(repository="banodoco/otto")
        self.assertEqual(scope, "ctx-gh-cli")
        self.assertEqual(calls[1:], [
            ["gh", "api", "--hostname", "github.com", "/installation/repositories"],
            ["gh", "-R", "banodoco/otto", "api", "--hostname", "github.com",
             "/installation/repositories"],
        ])

    def test_broker_gh_scope_rejects_malformed_repository_and_fails_closed(self):
        import subprocess
        calls = []

        def fake_run(command, **_kwargs):
            calls.append(list(command))
            return subprocess.CompletedProcess(command, 4, stdout="", stderr="refused")

        with patch.dict(boards.os.environ, {}, clear=True), \
                patch.object(boards.subprocess, "run", side_effect=fake_run):
            with self.assertRaisesRegex(BoardReadError, "credential context"):
                boards.board_credential_scope(repository="--bad repo")
        self.assertEqual(calls[1:], [
            ["gh", "api", "--hostname", "github.com", "/installation/repositories"],
        ])

    def test_cli_uses_declared_vocabulary_and_explicit_wake_and_author_filters(self):
        from otto.cli import main
        from otto.config import load_workspace
        root = candidate_dev(self)
        extensions = load_workspace(root).config.board_type_extensions
        self.assertIn("READY-PROOF", extensions)
        # Preserve the routing/author assertion using the now-declared form.
        form = boards.body_form_registry(extensions)
        body = "\n".join(f"{field}: supplied" for field in form["READY-PROOF"].required_fields)
        text = board_text(body=body).replace("type: REQUEST", "type: READY-PROOF")
        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, text), comment(2, board_text("m-other"), author="outsider")]})
        with patch.object(board_reader, "_gh_transport", transport), \
                patch.object(board_reader, "board_credential_scope", return_value="cli"), \
                redirect_stdout(io.StringIO()) as out:
            code = main(["--root", str(root), "board", "read", "--repo", "example/board-repo",
                         "--issue", "1", "--run", "run-1", "--to", "manager",
                         "--to-session", "mgr-1", "--trusted-author", "sender",
                         "--actionable-type", "READY-PROOF", "--cache-dir", str(self.cache),
                         "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual([m["classification"] for m in payload["messages"]],
                         [ACTIONABLE, "filtered_untrusted_author"])
        self.assertEqual(payload["messages"][0]["type"], "READY-PROOF")

    def test_hb2c_refuses_fresh_edits_and_missing_original_metadata(self):
        items = [comment(1, board_text("edited"), updated_at=EDIT_TIME),
                 comment(2, board_text("unknown"), updated_at=None),
                 comment(3, board_text("inverted"), created_at=EDIT_TIME),
                 comment(4, "not an envelope")]
        transport = FakeTransport({1: issue(1, len(items))}, {1: items})
        result = self.read(transport)
        self.assertEqual([m.classification for m in result.messages],
                         [boards.EDIT_CONFLICT, boards.UNVERIFIED_ORIGINAL,
                          boards.UNVERIFIED_ORIGINAL, FILTERED_MALFORMED])
        self.assertEqual([m.provenance.status for m in result.messages],
                         ["edited", "unverified", "unverified", "verified_original"])
        for message in result.messages:
            proof = message.provenance
            self.assertEqual((proof.repository, proof.segment_issue, proof.comment_id),
                             ("example/board-repo", 1, message.comment_id))
            self.assertEqual(proof.digest, message.digest)
            self.assertEqual(proof.author, "sender")
        adapter = AcceptingAdapter()
        watched = watch_board(self.reader(transport), self._state(), adapter=adapter)
        self.assertEqual(adapter.batches, [])
        self.assertEqual([e.comment_id for e in watched.conflicts], [1, 2, 3])
        self.assertIsNotNone(watched.next_mover)

    def test_hb2c_new_correction_after_edit_has_own_identity_and_wakes(self):
        original = board_text("original")
        transport = FakeTransport({1: issue(1, 1)}, {1: [
            comment(1, original)]})
        adapter = AcceptingAdapter()
        first = watch_board(self.reader(transport), self._state(), adapter=adapter)
        self.assertEqual(first.read.messages[0].provenance.status, "verified_original")
        self.assertEqual(first.read.messages[0].provenance.created_at, ORIGINAL_TIME)
        self.assertEqual(first.read.messages[0].provenance.updated_at, ORIGINAL_TIME)

        correction = format_message(replace(parse_message(original),
                                           message_id="correction", reply_to="original",
                                           body="Corrected instruction."))
        transport.issues[1]["comments"] = 2
        transport.comments[1] = [
            comment(1, board_text("original", body="Changed in place."), updated_at=EDIT_TIME),
            comment(2, correction)]
        transport.touch("/repos/example/board-repo/issues/1")
        transport.touch("/repos/example/board-repo/issues/1/comments?per_page=100&page=1")
        second = watch_board(self.reader(transport), first.state, adapter=adapter)
        self.assertEqual([[m.logical_id for m in batch] for batch in adapter.batches],
                         [["original"], ["correction"]])
        self.assertEqual([e.logical_id for e in second.conflicts], ["original"])
        self.assertEqual(second.batch[0].message.reply_to, "original")
        self.assertEqual(second.batch[0].provenance.status, "verified_original")
        self.assertIsNotNone(second.next_mover)
        # A fresh watch also refuses the edited original but delivers the
        # independently verified correction.
        fresh = AcceptingAdapter()
        fresh_result = watch_board(self.reader(transport), self._state(), adapter=fresh)
        self.assertEqual([[m.logical_id for m in batch] for batch in fresh.batches],
                         [["correction"]])
        self.assertEqual([e.logical_id for e in fresh_result.conflicts], ["original"])
        self.assertEqual(fresh_result.state.frontier_comment_id, 0)
        third = watch_board(self.reader(transport), second.state, adapter=adapter)
        self.assertEqual(len(adapter.batches), 2)
        self.assertEqual(len(third.conflicts), 1)

    def test_hb2c_edit_timestamp_even_when_payload_bytes_are_unchanged(self):
        original = board_text()
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, original)]})
        adapter = AcceptingAdapter()
        first = watch_board(self.reader(transport), self._state(), adapter=adapter)
        transport.comments[1][0] = comment(1, original, updated_at=EDIT_TIME)
        transport.touch("/repos/example/board-repo/issues/1/comments?per_page=100&page=1")
        second = watch_board(self.reader(transport), first.state, adapter=adapter)
        self.assertEqual(len(adapter.batches), 1)
        self.assertEqual(len(second.conflicts), 1)
        self.assertEqual(second.conflicts[0].digest, first.state.journal[0].digest)
        self.assertIsNotNone(second.next_mover)
        third = watch_board(self.reader(transport), second.state, adapter=adapter)
        self.assertEqual(len(adapter.batches), 1)
        self.assertEqual(len(third.conflicts), 1)

    def test_hb2c_edited_retry_of_correction_cannot_bypass_conflict(self):
        original = board_text("original")
        correction = format_message(replace(parse_message(original),
                                           message_id="correction", reply_to="original"))
        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, original, updated_at=EDIT_TIME), comment(2, correction)]})

        class RefusingAdapter:
            def deliver(self, batch):
                return DeliveryOutcome("refused", reason="confirmed not submitted")

        first = watch_board(self.reader(transport), self._state(), adapter=RefusingAdapter())
        self.assertEqual([m.logical_id for m in first.batch], ["correction"])
        self.assertEqual(first.outcome.status, "refused")
        # A native edit changes even the logical ID. Never retry this native
        # comment, even though its old bytes linked to the earlier conflict.
        changed = format_message(replace(parse_message(correction), message_id="different"))
        transport.comments[1][1] = comment(2, changed, updated_at=EDIT_TIME)
        transport.touch("/repos/example/board-repo/issues/1/comments?per_page=100&page=1")
        adapter = AcceptingAdapter()
        second = watch_board(self.reader(transport), first.state, adapter=adapter)
        self.assertEqual(adapter.batches, [])
        self.assertEqual({e.comment_id for e in second.conflicts}, {1, 2})
        self.assertIsNotNone(second.next_mover)

    def test_hb2c_unresolved_delivery_survives_edits_and_correction_until_reconciled(self):
        original = board_text("original")
        correction = format_message(replace(parse_message(original),
                                           message_id="correction", reply_to="original"))
        class Interrupted(BaseException):
            pass

        class UnresolvedAdapter:
            def __init__(self, state):
                self.state = state

            def deliver(self, batch):
                if self.state == "pending":
                    raise Interrupted()
                return DeliveryOutcome("unknown", reason="reply lost")

        for unresolved in ("unknown", "pending"):
            with self.subTest(unresolved=unresolved):
                path = Path(self.tmp.name) / f"{unresolved}.json"
                transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, original)]})

                def poll(adapter):
                    return boards.watch_board_file(
                        ConditionalBoardReader(transport, scope="restart"),
                        path, self._state(), adapter=adapter)

                if unresolved == "pending":
                    with self.assertRaises(Interrupted):
                        poll(UnresolvedAdapter(unresolved))
                else:
                    poll(UnresolvedAdapter(unresolved))
                delivery = load_delivery_state(path).journal[0]
                self.assertEqual(delivery.state, unresolved)
                adapter = AcceptingAdapter()
                # Detect both timestamp-only edits and changed bytes, then a
                # restoration. None can erase the original delivery outcome.
                for body in (original, board_text("original", body="edited"), original):
                    transport.comments[1][0] = comment(1, body, updated_at=EDIT_TIME)
                    held = poll(adapter)
                    self.assertIn(delivery, load_delivery_state(path).journal)
                    self.assertTrue(held.conflicts)
                    self.assertEqual(held.batch, ())
                    self.assertIsNotNone(held.next_mover)
                transport.comments[1].append(comment(2, correction))
                transport.issues[1]["comments"] = 2
                held = poll(adapter)
                self.assertEqual(adapter.batches, [])
                self.assertIn(delivery, held.pending)
                self.assertEqual(len(held.conflicts), 2)
                self.assertEqual([e.logical_id for e in held.conflicts], ["original", "original"])
                self.assertIsNotNone(held.next_mover)

                class Reconciler(AcceptingAdapter):
                    def reconcile(self, entry):
                        self.reconciled = entry
                        return DeliveryOutcome("accepted", receipt="original-receipt")

                reconciler = Reconciler()
                resolved = poll(reconciler)
                self.assertEqual(reconciler.reconciled, delivery)
                self.assertEqual([[m.logical_id for m in batch] for batch in reconciler.batches],
                                 [["correction"]])
                entries = {e.key: e for e in load_delivery_state(path).journal}
                self.assertEqual((entries[delivery.key].state, entries[delivery.key].receipt),
                                 ("accepted", "original-receipt"))
                self.assertEqual(len(resolved.conflicts), 2)
                self.assertTrue(all(e.receipt is None for e in resolved.conflicts))
                self.assertFalse(any(e.state in ("pending", "unknown") for e in resolved.pending))
                self.assertEqual(poll(reconciler).batch, ())
                self.assertEqual(len(reconciler.batches), 1)

    def test_hb2c_correction_links_original_id_after_changed_or_unparseable_envelope(self):
        original = board_text("A")
        correction = format_message(replace(parse_message(original), message_id="C", reply_to="A"))
        for edited in (board_text("B"), "not an envelope"):
            with self.subTest(edited=edited):
                transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, original)]})
                def reader():
                    return ConditionalBoardReader(transport, scope="identity")
                adapter = AcceptingAdapter()
                first = watch_board(reader(), self._state(), adapter=adapter)
                transport.comments[1] = [comment(1, edited, updated_at=EDIT_TIME),
                                         comment(2, correction)]
                transport.issues[1]["comments"] = 2
                second = watch_board(reader(), first.state, adapter=adapter)
                self.assertEqual([[m.logical_id for m in b] for b in adapter.batches], [["A"], ["C"]])
                self.assertEqual(len(second.conflicts), 1)
                conflict = second.conflicts[0]
                self.assertEqual((conflict.logical_id, conflict.body, conflict.receipt), ("A", edited, None))
                self.assertIn("original logical id 'A'", conflict.reason)
                self.assertIn(first.state.journal[0], second.state.journal)
                self.assertEqual(second.batch[0].message.reply_to, "A")
                self.assertEqual(watch_board(reader(), second.state, adapter=adapter).batch, ())

    def test_hb2c_fresh_read_distinguishes_logical_replay_from_changed_payload(self):
        original = board_text("A")
        transport = FakeTransport({1: issue(1, 3)}, {1: [
            comment(1, original), comment(2, original),
            comment(3, board_text("A", body="different"))]})
        result = self.read(transport)
        self.assertEqual([m.classification for m in result.messages],
                         [ACTIONABLE, boards.DUPLICATE_LOGICAL, boards.LOGICAL_CONFLICT])
        self.assertEqual([m.provenance.status for m in result.messages], ["verified_original"] * 3)
        self.assertEqual(result.messages[0].digest, result.messages[1].digest)
        self.assertNotEqual(result.messages[0].digest, result.messages[2].digest)
        # A caller's observation cursor is not permission to forget identity.
        self.assertEqual([m.classification for m in self.read(transport, scan={1: 1}).messages],
                         [boards.DUPLICATE_LOGICAL, boards.LOGICAL_CONFLICT])
        adapter = AcceptingAdapter()
        watched = watch_board(self.reader(transport), self._state(), adapter=adapter)
        self.assertEqual([[m.comment_id for m in b] for b in adapter.batches], [[1]])
        self.assertEqual(watched.state.journal[1].receipt, "receipt-1")
        self.assertEqual(watched.conflicts[0].comment_id, 3)
        self.assertIsNone(watched.conflicts[0].receipt)

    def test_hb2c_fresh_read_does_not_accept_replay_of_unverifiable_identity(self):
        raw = board_text("A")
        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, raw, updated_at=EDIT_TIME), comment(2, raw)]})
        result = self.read(transport)
        self.assertEqual([m.classification for m in result.messages],
                         [boards.EDIT_CONFLICT, boards.LOGICAL_CONFLICT])
        adapter = AcceptingAdapter()
        watched = watch_board(self.reader(transport), self._state(), adapter=adapter)
        self.assertEqual(adapter.batches, [])
        self.assertEqual([e.comment_id for e in watched.conflicts], [1, 2])

    def test_hb2c_recorded_digest_edit_never_claims_correction_identity(self):
        original = board_text("A")
        correction = format_message(replace(parse_message(original), message_id="B", reply_to="A"))
        for edited in (correction, board_text("B", body="different edited payload")):
            with self.subTest(edited=edited):
                transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, original)]})
                path = Path(self.tmp.name) / f"identity-{edited == correction}.json"
                adapter = AcceptingAdapter()

                def poll():
                    return boards.watch_board_file(ConditionalBoardReader(transport, scope="identity-replay"),
                                                   path, self._state(), adapter=adapter)

                first = poll()
                # Equal provider timestamps are not proof once the journal
                # independently observes different bytes on the same native ID.
                transport.comments[1][0] = comment(1, edited)
                second = poll()
                self.assertEqual(second.read.messages[0].provenance.status, "edited")
                self.assertEqual([e.logical_id for e in second.conflicts], ["A"])
                self.assertEqual(second.batch, ())
                self.assertEqual(poll().batch, ())  # replay the disputed bytes after restart
                transport.comments[1].append(comment(2, correction))
                transport.issues[1]["comments"] = 2
                third = poll()
                self.assertEqual([m.classification for m in third.read.messages], [ACTIONABLE])
                self.assertEqual([[m.logical_id for m in b] for b in adapter.batches], [["A"], ["B"]])
                self.assertEqual(third.batch[0].message.reply_to, "A")
                self.assertEqual(third.batch[0].provenance.status, "verified_original")
                self.assertEqual([e.logical_id for e in third.conflicts], ["A"])
                self.assertIn(first.state.journal[0], third.state.journal)
                self.assertIsNone(third.conflicts[0].receipt)
                self.assertEqual(poll().batch, ())

    def test_hb2c_filtered_native_edit_is_diagnostic_not_recipient_cutoff(self):
        cases = ((board_text("shared", to_role="lead"), FILTERED_WRONG_RECIPIENT),
                 (board_text("shared", to_session="other-1"), FILTERED_WRONG_RECIPIENT),
                 (board_text("shared", run="run-2"), FILTERED_WRONG_RUN))
        for index, (unrelated, classification) in enumerate(cases):
            with self.subTest(classification=classification, index=index):
                transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, unrelated)]})
                path = Path(self.tmp.name) / f"unrelated-{index}.json"
                adapter = AcceptingAdapter()

                def poll():
                    return boards.watch_board_file(ConditionalBoardReader(transport, scope="unrelated-edit"),
                                                   path, self._state(), adapter=adapter)

                first = poll()
                original = first.state.journal[0]
                self.assertEqual((original.state, original.classification), ("filtered", classification))
                # Same bytes, changed provider metadata; record the edit without
                # making another recipient's traffic a pending obligation.
                transport.comments[1][0] = comment(1, unrelated, updated_at=EDIT_TIME)
                second = poll()
                self.assertEqual(second.read.messages[0].provenance.status, "edited")
                self.assertEqual(second.read.messages[0].classification, classification)
                self.assertEqual(second.pending, ())
                self.assertEqual(second.conflicts, ())
                self.assertIsNone(second.next_mover)
                self.assertIn(original, second.state.journal)
                diagnostic = second.state.journal[1]
                self.assertEqual((diagnostic.state, diagnostic.classification), ("filtered", boards.FILTERED_EDIT))
                self.assertIn("updated_at", diagnostic.reason)
                self.assertIn(EDIT_TIME, diagnostic.reason)
                self.assertEqual(diagnostic.digest, original.digest)
                self.assertIsNone(diagnostic.receipt)
                self.assertEqual(poll().state.journal, second.state.journal)
                transport.comments[1].append(comment(2, board_text("shared")))
                transport.issues[1]["comments"] = 2
                third = poll()
                self.assertEqual([m.classification for m in third.read.messages], [ACTIONABLE])
                self.assertEqual([[m.comment_id for m in batch] for batch in adapter.batches], [[2]])
                self.assertEqual(third.pending, ())
                self.assertEqual(third.conflicts, ())
                self.assertEqual(third.state.frontier_comment_id, 2)
                # A changed payload still routed elsewhere is likewise only a
                # diagnostic, even if the provider reports equal timestamps.
                changed = format_message(replace(parse_message(unrelated), body="changed elsewhere"))
                transport.comments[1][0] = comment(1, changed)
                transport.comments[1].append(comment(3, board_text("next")))
                transport.issues[1]["comments"] = 3
                fourth = poll()
                self.assertEqual([m.classification for m in fourth.read.messages], [classification, ACTIONABLE])
                self.assertEqual([[m.comment_id for m in batch] for batch in adapter.batches], [[2], [3]])
                self.assertEqual(fourth.pending, ())
                self.assertEqual(fourth.conflicts, ())
                self.assertEqual(fourth.state.frontier_comment_id, 3)
                self.assertEqual(len([e for e in fourth.state.journal if e.classification == boards.FILTERED_EDIT]), 2)
                self.assertEqual(poll().batch, ())

    def test_hb2c_edit_crossing_recipient_boundary_still_conflicts(self):
        addressed = board_text("A")
        unrelated = board_text("A", to_role="lead")
        for original, edited in ((addressed, unrelated), (unrelated, addressed)):
            with self.subTest(original=original):
                transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, original)]})
                adapter = AcceptingAdapter()

                def reader():
                    return ConditionalBoardReader(transport, scope="boundary-edit")

                first = watch_board(reader(), self._state(), adapter=adapter)
                transport.comments[1] = [comment(1, edited, updated_at=EDIT_TIME),
                                         comment(2, board_text("next"))]
                transport.issues[1]["comments"] = 2
                second = watch_board(reader(), first.state, adapter=adapter)
                self.assertEqual([e.logical_id for e in second.conflicts], ["A"])
                self.assertEqual(second.read.messages[0].classification, boards.EDIT_CONFLICT)
                self.assertEqual(second.batch, ())
                self.assertIsNotNone(second.next_mover)
                self.assertEqual(watch_board(reader(), second.state, adapter=adapter).batch, ())

    def test_hb2c_filtered_broadcast_metadata_edit_cannot_block_recipient(self):
        broadcast = board_text("broadcast", to_session="all")
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, broadcast)]})
        path = Path(self.tmp.name) / "broadcast.json"
        adapter = AcceptingAdapter()

        def poll():
            return boards.watch_board_file(ConditionalBoardReader(transport, scope="broadcast-edit"),
                                           path, self._state(), adapter=adapter)

        first = poll()
        original = first.state.journal[0]
        self.assertEqual((original.state, original.classification), ("filtered", FILTERED_BROADCAST))
        transport.comments[1][0] = comment(1, broadcast, updated_at=EDIT_TIME)
        second = poll()
        self.assertEqual(second.read.messages[0].classification, FILTERED_BROADCAST)
        self.assertEqual(second.read.messages[0].provenance.status, "edited")
        self.assertEqual(second.conflicts, ())
        self.assertEqual(second.pending, ())
        self.assertIsNone(second.next_mover)
        self.assertIn(original, second.state.journal)
        diagnostic = second.state.journal[1]
        self.assertEqual((diagnostic.state, diagnostic.classification), ("filtered", boards.FILTERED_EDIT))
        self.assertIn(EDIT_TIME, diagnostic.reason)
        self.assertEqual(diagnostic.digest, original.digest)
        self.assertIsNone(diagnostic.receipt)
        self.assertEqual(poll().state.journal, second.state.journal)
        transport.comments[1].append(comment(2, board_text("manager-work")))
        transport.issues[1]["comments"] = 2
        third = poll()
        self.assertEqual([[m.comment_id for m in batch] for batch in adapter.batches], [[2]])
        self.assertEqual(third.state.frontier_comment_id, 2)
        self.assertEqual(third.conflicts, ())
        self.assertEqual(third.pending, ())
        self.assertEqual(poll().batch, ())

    def test_hb2c_untrusted_author_metadata_edit_cannot_block_recipient(self):
        raw = board_text("untrusted")
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, raw, author="outsider")]})
        path = Path(self.tmp.name) / "untrusted.json"
        adapter = AcceptingAdapter()

        def poll():
            return boards.watch_board_file(ConditionalBoardReader(transport, scope="author-edit"),
                                           path, self._state(), adapter=adapter,
                                           trusted_authors={"sender"})

        first = poll()
        original = first.state.journal[0]
        self.assertEqual((original.state, original.classification), ("filtered", boards.FILTERED_UNTRUSTED_AUTHOR))
        transport.comments[1][0] = comment(1, raw, author="outsider", updated_at=EDIT_TIME)
        second = poll()
        self.assertEqual(second.read.messages[0].classification, boards.FILTERED_UNTRUSTED_AUTHOR)
        self.assertEqual(second.read.messages[0].provenance.status, "edited")
        self.assertEqual(second.conflicts, ())
        self.assertEqual(second.pending, ())
        self.assertIsNone(second.next_mover)
        self.assertIn(original, second.state.journal)
        diagnostic = second.state.journal[1]
        self.assertEqual((diagnostic.state, diagnostic.classification), ("filtered", boards.FILTERED_EDIT))
        self.assertIn(EDIT_TIME, diagnostic.reason)
        self.assertIsNone(diagnostic.receipt)
        self.assertEqual(poll().state.journal, second.state.journal)
        # Untrusted traffic cannot reserve the logical identity either.
        transport.comments[1].append(comment(2, raw, author="sender"))
        transport.issues[1]["comments"] = 2
        third = poll()
        self.assertEqual([[m.comment_id for m in batch] for batch in adapter.batches], [[2]])
        self.assertEqual(third.state.frontier_comment_id, 2)
        self.assertEqual(third.conflicts, ())
        self.assertEqual(third.pending, ())
        self.assertEqual(poll().batch, ())

    def test_hb2c_unchanged_filtered_missing_metadata_is_not_an_edit(self):
        types = {"REPORT": "Report.\n@body-fields: subject, result"}
        invalid_form = format_message(replace(parse_message(board_text()), message_type="REPORT",
                                              body="subject: incomplete"), extra_types=types)
        cases = ("not an envelope", invalid_form)
        for index, raw in enumerate(cases):
            with self.subTest(index=index):
                transport = FakeTransport({1: issue(1, 1)}, {1: [
                    comment(1, raw, created_at=None, updated_at=None)]})
                path = Path(self.tmp.name) / f"missing-{index}.json"
                adapter = AcceptingAdapter()

                def poll():
                    return boards.watch_board_file(ConditionalBoardReader(transport, scope="missing-filter"),
                                                   path, self._state(), adapter=adapter, extra_types=types,
                                                   actionable_types={"REPORT", "REQUEST"})

                first = poll()
                self.assertEqual(first.read.messages[0].classification, FILTERED_MALFORMED)
                self.assertEqual(first.read.messages[0].provenance.status, "unverified")
                self.assertEqual(len(first.state.journal), 1)
                self.assertEqual(first.state.journal[0].state, "filtered")
                second = poll()
                self.assertEqual(second.state.journal, first.state.journal)
                self.assertEqual(second.conflicts, ())
                self.assertEqual(second.pending, ())
                self.assertIsNone(second.next_mover)
                self.assertEqual(adapter.batches, [])
                transport.comments[1].append(comment(2, board_text("manager-work")))
                transport.issues[1]["comments"] = 2
                third = poll()
                self.assertEqual([[m.comment_id for m in batch] for batch in adapter.batches], [[2]])
                self.assertEqual(third.state.frontier_comment_id, 2)
                self.assertEqual(third.conflicts, ())
                self.assertEqual(third.pending, ())

    def test_hb2c_filtered_edit_crossing_authoritative_scope_still_conflicts(self):
        raw = board_text("crossing")
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, raw, author="outsider")]})
        path = Path(self.tmp.name) / "author-crossing.json"
        adapter = AcceptingAdapter()

        def poll():
            return boards.watch_board_file(ConditionalBoardReader(transport, scope="author-crossing"),
                                           path, self._state(), adapter=adapter,
                                           trusted_authors={"sender"})

        first = poll()
        self.assertEqual(first.state.journal[0].classification, boards.FILTERED_UNTRUSTED_AUTHOR)
        transport.comments[1][0] = comment(1, raw, author="outsider", updated_at=EDIT_TIME)
        second = poll()
        self.assertEqual(second.conflicts, ())
        self.assertEqual(second.state.journal[-1].classification, boards.FILTERED_EDIT)
        # A recorded filtered diagnostic is not permission to promote the
        # disputed native observation when it later appears authoritative.
        transport.comments[1][0] = comment(1, raw, author="sender", updated_at=EDIT_TIME)
        transport.comments[1].append(comment(2, board_text("next")))
        transport.issues[1]["comments"] = 2
        third = poll()
        self.assertEqual(third.read.messages[0].classification, boards.EDIT_CONFLICT)
        self.assertEqual([e.comment_id for e in third.conflicts], [1])
        self.assertEqual(third.batch, ())
        self.assertEqual(adapter.batches, [])
        self.assertIsNotNone(third.next_mover)
        self.assertEqual(poll().batch, ())

    def test_hb2c_declared_form_mismatch_does_not_wake(self):
        types = {"REPORT": "A report.\n@body-fields: subject, result"}
        message = replace(parse_message(board_text()), message_type="REPORT", body="subject: demo")
        raw = format_message(message, extra_types=types)
        transport = FakeTransport({1: issue(1, 1)}, {1: [comment(1, raw)]})
        adapter = AcceptingAdapter()
        result = watch_board(self.reader(transport), self._state(), adapter=adapter,
                             extra_types=types, actionable_types=["REPORT"])
        self.assertEqual(adapter.batches, [])
        self.assertEqual(result.read.messages[0].classification, FILTERED_MALFORMED)
        self.assertIn("missing field 'result'", result.read.messages[0].reason)
        self.assertIn("result: <value>", result.read.messages[0].reason)
        self.assertEqual(result.read.messages[0].provenance.status, "verified_original")

    def test_hb2c_post_validates_before_effect_creation(self):
        types = {"REPORT": "A report.\n@body-fields: subject, result"}
        original = replace(parse_message(board_text()), message_type="REPORT")
        for body, diagnostics in (
                ("subject: demo", ("missing field 'result'",)),
                ("subject: \nresult: good", ("empty field 'subject'",)),
                ("subject: x\nsubject: y\nresult: ok", ("duplicate field 'subject'",)),
                ("subject: demo\n\nresult: quoted", ("missing field 'result'",))):
            with self.subTest(body=body), patch("otto.effects.logical_board_comment") as effect:
                with self.assertRaises(BoardFormatError) as raised:
                    boards.post_message("example/board-repo", 1, replace(original, body=body),
                                        run="run-1", actor="author", actor_session="auth-1",
                                        extra_types=types)
                for diagnostic in diagnostics:
                    self.assertIn(diagnostic, str(raised.exception))
                self.assertIn("Required form:\nsubject: <value>\nresult: <value>",
                              str(raised.exception))
                effect.assert_not_called()
        valid = replace(original, body="subject: demo\nresult: ok\n\nOptional note.")
        with patch("otto.effects.logical_board_comment") as effect:
            self.assertIs(boards.post_message("example/board-repo", 1, valid,
                                             run="run-1", actor="author", actor_session="auth-1",
                                             extra_types=types), effect.return_value)
            effect.assert_called_once_with("example/board-repo", 1,
                                           format_message(valid, extra_types=types),
                                           "message_id: m-1", run="run-1",
                                           logical_board=None, reconcile=False)

    def test_hb2c_cli_post_refuses_wrong_declared_form_without_network(self):
        from otto.cli import main
        root = Path(self.tmp.name)
        (root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "sample"\nskill_namespace = "sample-"\n'
            '[boards.types]\nREPORT = "Report.\\n@body-fields: subject, result"\n',
            encoding="utf-8")
        raw = board_text(body="subject: demo").replace("type: REQUEST", "type: REPORT")
        path = root / "message.txt"
        path.write_text(raw, encoding="utf-8")
        with patch("otto.effects.logical_board_comment") as effect, redirect_stderr(io.StringIO()) as err:
            code = main(["--root", str(root), "board", "post", "--repo", "example/board-repo",
                         "--issue", "1", "--run", "run-1", "--actor", "author",
                         "--actor-session", "auth-1", "--message-file", str(path)])
        self.assertEqual(code, 1)
        self.assertIn("missing field 'result'", err.getvalue())
        self.assertIn("result: <value>", err.getvalue())
        effect.assert_not_called()

    # BC-3: the advisory check-in lint at the authored seam. Every type the
    # card names as an interrupt, plus a scheduled DEEP record, is warned about
    # and still posted; only the routine STATUS check-in is refused.
    _BC3_EXTRAS = {"RULING": "A recorded ruling.", "ANSWER": "The answer to an ask.",
                   "NACK": "A refusal.", "TOOL-FAULT": "A machinery fault."}
    _BC3_WORKSPACE = (
        'version = 1\n[workspace]\nname = "sample"\nskill_namespace = "sample-"\n'
        '[boards]\ndeep_dive_log = "example/board-repo#1"\n'
        '[boards.types]\n' + "".join(f'{name} = "{text}"\n'
                                    for name, text in _BC3_EXTRAS.items()))
    _BC3_BROKEN = ("check-in: ok | slot=s@2026-12-22T18:00Z | did=2,3 | blocked=0 | "
                   "ack=none | next=none\n")
    _BC3_DEEP_FIELDS = ("window: 2026-12-22T00:00Z..2026-12-22T18:00Z\npattern: p\n"
                        "evidence: e\nchange made: c\nescalation: none\n")
    _BC3_URL = "https://example.invalid/comment/1"

    def _bc3_post(self, kind, body):
        from otto.cli import main

        root = Path(self.tmp.name)
        (root / "otto.toml").write_text(self._BC3_WORKSPACE, encoding="utf-8")
        message = BoardMessage(run="run-1", message_id="m-1", from_role="author",
                               to_role="manager", message_type=kind, reply_to=None,
                               body=body, from_session="auth-1", to_session="mgr-1")
        path = root / f"{kind}.txt"
        path.write_text(format_message(message, extra_types=self._BC3_EXTRAS),
                        encoding="utf-8")
        with patch("otto.effects.logical_board_comment") as effect, \
                redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            effect.return_value.confirmed_result.return_value = {"url": self._BC3_URL}
            code = main(["--root", str(root), "board", "post", "--repo", "example/board-repo",
                         "--issue", "1", "--run", "run-1", "--actor", "author",
                         "--actor-session", "auth-1", "--message-file", str(path)])
        return code, out.getvalue(), err.getvalue(), effect

    def test_bc3_a_routine_check_in_is_refused_before_any_write(self):
        for body, diagnostic in (
                (self._BC3_BROKEN, "did=2,3"),
                (render_checkin(state="blocked", slot="s@2026-12-22T18:00Z", blocked=1)
                 + "\n", "blocked=1"),
                (render_checkin(state="idle", slot="s@2026-12-22T18:00Z") + "\n\n"
                 + render_checkin(state="idle", slot="s@2026-12-22T18:00Z") + "\n",
                 "claimed twice")):
            with self.subTest(diagnostic=diagnostic):
                code, out, error, effect = self._bc3_post("STATUS", body)
                self.assertEqual(code, 1)
                self.assertIn("REFUSED: malformed check-in", error)
                self.assertIn(diagnostic, error)
                self.assertEqual(out, "")       # nothing is written, nothing printed
                effect.assert_not_called()

    def test_bc3_an_urgent_message_whose_lint_fails_is_still_posted(self):
        for kind in ("DECISION", "REQUEST", "RULING", "ANSWER", "BLOCKED", "TOOL-FAULT",
                     "NACK", "DEEP"):
            with self.subTest(kind=kind):
                body = self._BC3_BROKEN + (self._BC3_DEEP_FIELDS if kind == "DEEP" else "")
                code, out, error, effect = self._bc3_post(kind, body)
                self.assertEqual(code, 0)
                self.assertIn("check-in lint warning", error)
                self.assertIn(f"{kind} posted anyway", error)
                self.assertEqual(out, f"created: {self._BC3_URL}\n")
                effect.assert_called_once()

    def test_bc3_a_structurally_valid_check_in_posts_without_a_warning(self):
        code, out, error, effect = self._bc3_post(
            "STATUS", render_checkin(state="blocked", slot="s@2026-12-22T18:00Z", blocked=1)
            + "\ngate: banodoco/otto#932\n")
        self.assertEqual((code, error, out), (0, "", f"created: {self._BC3_URL}\n"))
        effect.assert_called_once()

    # HB-2d (issue #346): GO/RESERVE/RELEASE task: must be a bare row ID.
    _HB2D_TYPES = {
        "GO": "The orchestrator's go.\n@body-fields: task, repository, base",
        "RESERVE": "A manager reserves a card.\n@body-fields: task, holder, base",
        "RELEASE": "A manager frees a slot.\n@body-fields: task, reason, branch, head",
        "REPORT": "A report.\n@body-fields: subject, result",
        "MERGED": "An accepted task.\n@body-fields: task, head, proof, closed",
    }
    _HB2D_TASKS = (
        "| Task | Route |\n| --- | --- |\n"
        "| HB-2d **Board writes refuse a non-bare-row task header.** | N |\n"
        "| DS-12a **Lane work.** | N |\n"
        "| RS1.1 **Continuation.** | X |\n"
        "| R1.3 **Review round.** | S |\n"
    )

    def _hb2d_message(self, message_type, body):
        return replace(parse_message(board_text()), message_type=message_type, body=body)

    def _hb2d_post(self, message, known=None):
        return boards.post_message(
            "example/board-repo", 1, message, run="run-1", actor="author",
            actor_session="auth-1", extra_types=self._HB2D_TYPES, task_row_ids=known)

    def test_hb2d_bare_existing_row_ids_accepted_for_go_reserve_release(self):
        known = boards.task_row_ids_from_text(self._HB2D_TASKS)
        self.assertEqual(known, {"HB-2d", "DS-12a", "RS1.1", "R1.3"})
        cases = (
            ("GO", "task: HB-2d\nrepository: example/board-repo\nbase: abc123\n"),
            ("GO", "task: RS1.1\nrepository: example/board-repo\nbase: abc123\n"),
            ("RESERVE", "task: DS-12a\nholder: worker-1\nbase: abc123\n"),
            ("RELEASE", "task: R1.3\nreason: superseded\nbranch: task/x\nhead: def456\n"),
        )
        for message_type, body in cases:
            with self.subTest(message_type=message_type, body=body), \
                    patch("otto.effects.logical_board_comment") as effect:
                self.assertIs(self._hb2d_post(self._hb2d_message(message_type, body), known),
                              effect.return_value)
                effect.assert_called_once()

    def test_hb2d_descriptive_task_refused_naming_value_and_rule(self):
        known = boards.task_row_ids_from_text(self._HB2D_TASKS)
        descriptive = "Transitions GO of 11:41 UTC"
        bodies = {
            "GO": f"task: {descriptive}\nrepository: example/board-repo\nbase: abc123\n",
            "RESERVE": f"task: {descriptive}\nholder: worker-1\nbase: abc123\n",
            "RELEASE": f"task: {descriptive}\nreason: done\nbranch: task/x\nhead: def456\n",
        }
        for message_type, body in bodies.items():
            message = self._hb2d_message(message_type, body)
            with self.subTest(message_type=message_type), \
                    patch("otto.effects.logical_board_comment") as effect:
                with self.assertRaises(BoardFormatError) as raised:
                    self._hb2d_post(message, known)
                self.assertIn(descriptive, str(raised.exception))
                self.assertIn("bare row ID", str(raised.exception))
                self.assertIn("tasks.md", str(raised.exception))
                effect.assert_not_called()
            with self.subTest(message_type=message_type, path="format"):
                with self.assertRaises(BoardFormatError) as raised:
                    format_message(message, extra_types=self._HB2D_TYPES)
                self.assertIn(descriptive, str(raised.exception))
                self.assertIn("bare row ID", str(raised.exception))

    def test_hb2d_empty_nonexistent_and_unverified_task_refused(self):
        known = boards.task_row_ids_from_text(self._HB2D_TASKS)
        cases = (
            ("task: \nrepository: example/board-repo\nbase: abc123\n", known, "is empty"),
            ("task: HB-99\nrepository: example/board-repo\nbase: abc123\n", known,
             "does not name an existing task row"),
            ("task: HB-2d\nrepository: example/board-repo\nbase: abc123\n", None,
             "no existing task row IDs were supplied"),
        )
        for body, rows, diagnostic in cases:
            with self.subTest(body=body, rows=rows), \
                    patch("otto.effects.logical_board_comment") as effect:
                with self.assertRaises(BoardFormatError) as raised:
                    self._hb2d_post(self._hb2d_message("GO", body), rows)
                self.assertIn(diagnostic, str(raised.exception))
                self.assertIn("bare row ID", str(raised.exception))
                effect.assert_not_called()

    def test_hb2d_types_without_a_task_field_are_unchanged(self):
        descriptive = "Transitions GO of 11:41 UTC"
        cases = (
            ("REPORT", f"subject: {descriptive}\nresult: ok\n"),
            ("MERGED", f"task: {descriptive}\nhead: def456\nproof: tests\nclosed: yes\n"),
        )
        for message_type, body in cases:
            with self.subTest(message_type=message_type), \
                    patch("otto.effects.logical_board_comment") as effect:
                self.assertIs(self._hb2d_post(self._hb2d_message(message_type, body), None),
                              effect.return_value)
                effect.assert_called_once()

    def _hb2d_cli_root(self):
        root = Path(self.tmp.name) / "hb2d-cli"
        (root / "projects" / "alpha").mkdir(parents=True)
        (root / "projects" / "beta").mkdir(parents=True)
        declarations = "".join(
            f'{name} = "{text.replace(chr(10), chr(92) + "n")}"\n'
            for name, text in self._HB2D_TYPES.items())
        (root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "sample"\nskill_namespace = "sample-"\n'
            f'[boards.types]\n{declarations}', encoding="utf-8")
        (root / "projects" / "alpha" / "tasks.md").write_text(
            "| Task | Route |\n| --- | --- |\n| HB-2d **Board writes.** | N |\n",
            encoding="utf-8")
        (root / "projects" / "beta" / "tasks.md").write_text(
            "| Task | Route |\n| --- | --- |\n| DS-12a **Lane work.** | N |\n",
            encoding="utf-8")
        return root

    def _hb2d_cli_raw(self, task_value):
        return ("run: run-1\nmessage_id: m-1\nfrom: author\nfrom_session: auth-1\n"
                "to: manager\nto_session: mgr-1\ntype: GO\nreply_to: none\n\n"
                f"task: {task_value}\nrepository: example/board-repo\nbase: abc123\n")

    def test_hb2d_cli_post_refuses_descriptive_and_other_project_task(self):
        from otto.cli import main
        root = self._hb2d_cli_root()
        path = root / "message.txt"
        base = ["--root", str(root), "board", "post", "--repo", "example/board-repo",
                "--issue", "1", "--run", "run-1", "--actor", "author",
                "--actor-session", "auth-1", "--message-file", str(path)]
        for task_value, extra in (
                ("Transitions GO of 11:41 UTC", []),
                ("HB-99", []),
                ("DS-12a", ["--project", "alpha"])):
            with self.subTest(task_value=task_value, extra=extra):
                path.write_text(self._hb2d_cli_raw(task_value), encoding="utf-8")
                with patch("otto.effects.logical_board_comment") as effect, \
                        redirect_stderr(io.StringIO()) as err:
                    code = main([*base, *extra])
                self.assertEqual(code, 1)
                self.assertIn(task_value, err.getvalue())
                self.assertIn("bare row ID", err.getvalue())
                effect.assert_not_called()

    def test_hb2d_cli_post_accepts_bare_existing_task_in_named_project(self):
        from otto.cli import main
        root = self._hb2d_cli_root()
        path = root / "message.txt"
        base = ["--root", str(root), "board", "post", "--repo", "example/board-repo",
                "--issue", "1", "--run", "run-1", "--actor", "author",
                "--actor-session", "auth-1", "--message-file", str(path)]
        for task_value, extra in (("HB-2d", ["--project", "alpha"]), ("DS-12a", [])):
            with self.subTest(task_value=task_value, extra=extra):
                path.write_text(self._hb2d_cli_raw(task_value), encoding="utf-8")
                with patch("otto.effects.logical_board_comment") as effect, \
                        redirect_stdout(io.StringIO()):
                    effect.return_value.apply.return_value = object()
                    effect.return_value.confirmed_result.return_value = {
                        "url": "https://example.test/c/1"}
                    code = main([*base, *extra])
                self.assertEqual(code, 0)
                effect.assert_called_once()

    def test_hb2c_cli_read_exposes_original_and_edit_provenance(self):
        from otto.cli import main
        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, board_text("original")),
            comment(2, board_text("edited"), updated_at=EDIT_TIME)]})
        with patch.object(board_reader, "_gh_transport", transport), \
                patch.object(board_reader, "board_credential_scope", return_value="cli"), \
                redirect_stdout(io.StringIO()) as out:
            code = main(["board", "read", "--repo", "example/board-repo",
                         "--issue", "1", "--run", "run-1", "--to", "manager",
                         "--to-session", "mgr-1", "--cache-dir", str(self.cache), "--json"])
        self.assertEqual(code, 0)
        entries = json.loads(out.getvalue())["messages"]
        self.assertEqual([e["classification"] for e in entries],
                         [ACTIONABLE, boards.EDIT_CONFLICT])
        self.assertEqual([e["provenance"]["status"] for e in entries],
                         ["verified_original", "edited"])
        self.assertEqual(entries[1]["provenance"]["updated_at"], EDIT_TIME)

    def test_cli_bad_cursor_and_failed_read_never_report_success(self):
        from otto.cli import main
        transport = FakeTransport({1: issue(1, 1)}, {1: []})
        for args in (["--scan", "0:1"], ["--scan", "1:1", "--scan", "1:2"], []):
            with self.subTest(args=args), patch.object(board_reader, "_gh_transport", transport), \
                    patch.object(board_reader, "board_credential_scope", return_value="cli"), \
                    redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                code = main(["board", "read", "--repo", "example/board-repo", "--issue", "1",
                             "--run", "run-1", "--to", "manager", "--cache-dir", str(self.cache),
                             "--json", *args])
            self.assertEqual(code, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertTrue(err.getvalue())


class BoundBoardWatchTests(unittest.TestCase):
    """Production watch/adapter/supervisor; only GitHub and OMP are fixtures.

    OTTO_TEST_ENTRY_POINT selects an installed console script for exact-head
    proof. Without it, the same production CLI dispatcher runs in a child
    interpreter. No test supplies a fake host adapter or forwards a prompt.
    This is transport integration coverage, not live OMP/model acceptance.
    """

    def setUp(self):
        from test_omp_controller import ControllerTransportTest

        self.host = ControllerTransportTest()
        self.addCleanup(self.host.doCleanups)
        self.host.setUp()
        self.root, self.store = self.host.root, self.host.store
        # Native fixture can lose its acknowledgement and expose its durable
        # turn only after the first controller observation times out.
        source = self.host.exe.read_text().replace(
            'if m == "exit-prompt":',
            'if m == "late-lost-ack":\n            time.sleep(2)\n        if m == "exit-prompt":')
        source = source.replace('if m != "lost-ack":',
            'if m == "busy-after-first":\n            flag.write_text("busy")\n        '
            'if m not in ("lost-ack", "late-lost-ack"):')
        self.host.exe.write_text(source)
        self.b = self.host.binding()
        self.cache = self.root / "cache"
        self.board_file = self.root / "board.json"
        self.gh = self.root / "gh"
        self.gh.write_text("#!" + sys.executable + "\n" + r'''
import hashlib, json, os, re, sys
from pathlib import Path
data = json.loads(Path(os.environ["HB2A_BOARD_FIXTURE"]).read_text())
assert sys.argv[1:3] == ["api", "--hostname"]
endpoint = sys.argv[-1]
match = re.fullmatch(r"/repos/example/board-repo/issues/(\d+)(?:/comments\?per_page=100&page=(\d+))?", endpoint)
assert match, endpoint
number, page = match.groups()
items = data["comments"][number]
payload = (items[(int(page)-1)*100:int(page)*100] if page else data["issues"][number])
opaque = '"' + hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest() + '"'
requested = next((v.partition(": ")[2] for v in sys.argv if v.startswith("If-None-Match: ")), None)
with Path(os.environ["HB2A_BOARD_FIXTURE"] + ".requests").open("a") as f:
    f.write(json.dumps({"endpoint": endpoint, "etag": requested}) + "\n")
if requested and requested.removeprefix("W/") == opaque:
    print("HTTP/2 304 Not Modified\nETag: " + opaque + "\n\n", end="")
    sys.exit(1)
print("HTTP/2 200 OK\nETag: W/" + opaque + "\n\n" + json.dumps(payload))
''')
        self.gh.chmod(0o700)
        self.env = {**os.environ, "PATH": str(self.root) + os.pathsep + os.environ.get("PATH", ""),
                    "GH_TOKEN": "test-fixture-not-a-credential", "HB2A_BOARD_FIXTURE": str(self.board_file)}
        self.env.pop("PYTHONPATH", None)
        entry = os.environ.get("OTTO_TEST_ENTRY_POINT")
        if entry:
            self.assertTrue(Path(entry).is_file(), entry)
            self.command = [entry]
        else:
            self.command = [sys.executable, "-c", "from otto.cli import main; raise SystemExit(main())"]
            # otto/packs/boards/boards.py: parents[3] is the repository root.
            self.env["PYTHONPATH"] = str(Path(boards.__file__).resolve().parents[3])

    def text(self, logical_id, **kwargs):
        return board_text(logical_id, **({"run": self.b.run, "to_role": self.b.actor,
                                         "to_session": self.b.session} | kwargs))

    def board(self, comments):
        self.board_file.write_text(json.dumps({"issues": {"1": issue(1, len(comments))},
                                               "comments": {"1": comments}}))

    def cli(self, *, code=0, **overrides):
        options = {"repo": "example/board-repo", "issue": 1, "run": self.b.run,
                   "to": self.b.actor, "to-session": self.b.session,
                   "binding-id": self.b.binding_id, "generation": self.b.generation,
                   "state-dir": self.store.state_dir, "cache-dir": self.cache} | overrides
        args = [v for k, value in options.items() for v in ("--" + k, str(value))]
        result = subprocess.run(self.command + ["board", "watch", *args, "--json"],
                                cwd=self.root, env=self.env, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        if code == 0 or code == 3:
            self.assertEqual(result.stderr, "")
            return json.loads(result.stdout)
        self.assertEqual(result.stdout, "")
        return result.stderr

    def initial(self, **kwargs):
        return initial_delivery_state(repository="example/board-repo", root_issue=1,
            run=self.b.run, recipient_role=self.b.actor, recipient_session=self.b.session,
            binding_generation=self.b.generation, **kwargs)

    def watch(self, comments=None, *, transport=None, initial=None, **options):
        if transport is None:
            transport = FakeTransport({1: issue(1, len(comments))}, {1: comments})
        reader = ConditionalBoardReader(transport, scope="bound-watch", cache_dir=self.cache)
        return boards.watch_board_binding(reader, self.store, self.b,
                                          initial or self.initial(), **options)

    def journal(self):
        return self.store.transact(lambda d: list(d["journal"].values()), save=False)

    def test_receipt_authorized_watch_uses_controller_journal(self):
        self.host.start(self.b)
        evidence = BoardReceiptFixture()
        body = self.text("principal-wake", from_role="chairman")
        evidence.record(1, body)
        transport = ReceiptBoardTransport({1: issue(1, 1)}, {1: [comment(1, body)]})
        result = self.watch(transport=transport, receipt_policy=evidence.policy)
        self.assertEqual(result.state.journal[0].state, "woken")
        saved = self.store.transact(lambda d: next(iter(d["board_watches"].values())), save=False)
        self.assertEqual(saved["observations"][0]["attribution_key"],
                         result.state.journal[0].attribution_key)
        self.assertNotIn("journal", saved["board"])
        self.assertNotIn("receipt", saved["observations"][0])
        self.assertEqual(len(self.journal()), 1)
        self.assertFalse(self.watch(transport=transport, receipt_policy=evidence.policy).batch)
        self.assertEqual(len(self.host.prompts(self.b)), 1)

    def test_installed_command_wakes_exact_binding_and_uses_one_journal(self):
        self.host.start(self.b)
        message = self.text("wake-one")
        self.board([comment(1, self.text("wrong-role", to_role="other")),
                    comment(2, self.text("wrong-session", to_session="another-session")),
                    comment(3, message), comment(4, message),
                    comment(5, self.text("status", message_type="STATUS")),
                    comment(6, self.text("broadcast", to_session="all")),
                    comment(7, self.text("wrong-run", run="another-run"))])
        result = self.cli()
        self.assertEqual(result["outcome"], "woken")
        self.assertEqual(result["batch"], [3])
        self.assertEqual(result["frontier"], [1, 7])
        entries = self.journal()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual((entry["message_id"], entry["logical_payload"], entry["state"]),
                         ("wake-one", message, "woken"))
        receipt = json.loads(entry["receipt"])
        self.assertEqual((receipt["session"], receipt["generation"], receipt["attempt"]),
                         (self.b.session, self.b.generation, entry["attempt_id"]))
        self.assertTrue(receipt["user_entry"] and receipt["assistant_entry"])
        self.assertEqual({o["comment_id"] for o in entry["observations"]}, {3, 4})
        self.assertEqual(len(self.host.prompts(self.b)), 1)
        saved = self.store.transact(lambda d: next(iter(d["board_watches"].values())), save=False)
        self.assertNotIn("journal", saved["board"])
        self.assertTrue(all("state" not in o and "receipt" not in o for o in saved["observations"]))
        again = self.cli()
        self.assertEqual(again["batch"], [])
        self.assertEqual(again["pending"], [])
        self.assertGreater(again["cache"]["cache_hits"], 0)  # weak 200 -> strong 304
        self.assertEqual([d["receipt"] for d in again["deliveries"]], [entry["receipt"]] * 2)
        self.assertEqual(self.journal()[0]["attempt_id"], entry["attempt_id"])
        self.assertEqual(len(self.host.prompts(self.b)), 1)

    def test_installed_command_lost_ack_reconciles_retry_without_duplicate(self):
        self.host.start(self.b)
        self.host.mode(self.b, "late-lost-ack")
        self.board([comment(1, self.text("lost-ack"))])
        first = self.cli(code=3)
        self.assertEqual(first["outcome"], "unknown")
        self.assertEqual(len(first["pending"]), 1)
        before = self.journal()[0]
        self.assertEqual(before["state"], "unknown")
        self.assertFalse(before.get("receipt"))
        deadline = time.monotonic() + 4
        while "RUN-STATUS: WAITING" not in self.host.path(self.b).read_text():
            self.assertLess(time.monotonic(), deadline, "native fixture did not finish its delayed prompt")
            time.sleep(.02)
        second = self.cli()
        self.assertEqual(second["outcome"], "woken")
        self.assertEqual(second["batch"], [])
        self.assertEqual(second["pending"], [])
        self.assertEqual(second["frontier"], [1, 1])
        after = self.journal()[0]
        self.assertEqual(after["attempt_id"], before["attempt_id"])
        self.assertEqual(after["state"], "woken")
        self.assertTrue(after["receipt"])
        self.assertEqual(len(self.journal()), 1)
        self.assertEqual(len(self.host.prompts(self.b)), 1)

    def test_installed_command_refuses_stale_generation_and_wrong_binding(self):
        self.host.start(self.b)
        predecessor_pid = self.host.process(self.b)["pid"]
        stopped = self.host.adapter.stop(self.b)
        self.assertEqual(stopped.status.value, "accepted", stopped.reason)
        self.assertTrue(self.host.absence(self.b))
        self.assertTrue(self.host.retire(self.b))
        self.b = replace(self.b, generation=2, owned=False, custody="")
        self.host.start(self.b, predecessor_pid=predecessor_pid)
        self.assertEqual(self.host.process(self.b)["predecessor"]["pid"], predecessor_pid)
        self.board([comment(1, self.text("do-not-retarget"))])
        for args in ({"generation": 1}, {"binding-id": "another-binding"},
                     {"to-session": "another-session"}, {"to": "another-role"},
                     {"run": "another-run"}):
            with self.subTest(args=args):
                self.assertIn("wrong or stale exact controller binding", self.cli(code=1, **args))
        self.assertEqual(self.host.prompts(self.b), [])
        self.assertEqual(self.journal(), [])
        self.assertFalse(Path(str(self.board_file) + ".requests").exists())
        self.assertEqual(self.cli()["outcome"], "woken")

    def test_library_refuses_foreign_native_identity_and_retired_custody(self):
        self.host.start(self.b)
        original = self.b
        for args in ({"native_id": "foreign"}, {"native_url": "file:///foreign.jsonl"},
                     {"governing_owner": "foreign-owner"}):
            self.b = replace(original, **args)
            with self.subTest(args=args), self.assertRaisesRegex(BoardReadError, "wrong or stale"):
                self.watch([comment(1, self.text("refuse"))])
        self.b = original
        self.host.adapter.stop(self.b)
        self.assertTrue(self.host.retire(self.b))
        with self.assertRaisesRegex(BoardReadError, "unretired controller custody"):
            self.watch([comment(1, self.text("retired"))])
        self.assertEqual(self.host.prompts(self.b), [])
        self.assertEqual(self.journal(), [])

    def test_library_partial_batch_retains_individual_receipts_and_retries_only_unsent(self):
        self.host.start(self.b)
        self.host.mode(self.b, "busy-after-first")
        comments = [comment(i, self.text(f"m-{i}")) for i in range(1, 4)]
        first = self.watch(comments)
        self.assertEqual([m.comment_id for m in first.batch], [1, 2])
        self.assertEqual([e.state for e in first.state.journal], ["woken", "refused", "ready"])
        self.assertEqual(first.state.frontier_comment_id, 1)
        self.assertEqual(len(self.journal()), 1)
        self.host.mode(self.b, "normal")
        second = self.watch(comments)
        self.assertEqual([m.comment_id for m in second.batch], [2, 3])
        self.assertEqual(second.pending, ())
        self.assertEqual(second.state.frontier_comment_id, 3)
        self.assertEqual(len({e["receipt"] for e in self.journal()}), 3)
        self.assertEqual(len(self.host.prompts(self.b)), 3)

    def test_library_failed_observation_save_recovers_host_receipt_without_resend(self):
        self.host.start(self.b)
        comments = [comment(1, self.text("survive-save-failure"))]
        transact = self.store.transact

        def fail_final_save(mutator, *args, **kwargs):
            if mutator.__name__ == "save" and self.journal():
                raise OSError("fixture: watch metadata write failed after host acceptance")
            return transact(mutator, *args, **kwargs)

        with patch.object(self.store, "transact", side_effect=fail_final_save):
            with self.assertRaisesRegex(OSError, "metadata write failed"):
                self.watch(comments)
        self.assertEqual(self.journal()[0]["state"], "woken")
        receipt = self.journal()[0]["receipt"]
        resumed = self.watch(comments)
        self.assertEqual(resumed.batch, ())
        self.assertEqual(resumed.pending, ())
        self.assertEqual(resumed.state.journal[0].receipt, receipt)
        self.assertEqual(resumed.state.frontier_comment_id, 1)
        self.assertEqual(len(self.host.prompts(self.b)), 1)

    def test_installed_command_preserves_edit_conflict_and_delivers_linked_correction(self):
        def exact_entry(message_id, body):
            entry = self.store.journal_get(self.b.binding_id, message_id,
                                           boards._payload_digest(body), self.b.generation)
            self.assertIsNotNone(entry)
            self.assertEqual(entry["logical_payload"], body)
            self.assertEqual(entry["state"], "woken")
            receipt = json.loads(entry["receipt"])
            self.assertEqual((receipt["session"], receipt["generation"], receipt["attempt"]),
                             (self.b.session, self.b.generation, entry["attempt_id"]))
            self.assertTrue(receipt["user_entry"] and receipt["assistant_entry"])
            return entry

        self.host.start(self.b)
        original_body = self.text("original")
        self.board([comment(1, original_body)])
        self.cli()
        first_entry = exact_entry("original", original_body)
        first_receipt = first_entry["receipt"]
        self.assertEqual(len(self.host.prompts(self.b)), 1)
        correction = format_message(replace(parse_message(self.text("correction")), reply_to="original"))
        self.board([comment(1, self.text("erased-id", body="edited\n"), updated_at=EDIT_TIME),
                    comment(2, correction)])
        second = self.cli(code=3)
        self.assertEqual(second["batch"], [2])
        self.assertEqual(len(second["conflicts"]), 1)
        original = exact_entry("original", original_body)
        self.assertEqual(original["receipt"], first_receipt)
        self.assertEqual(original["attempt_id"], first_entry["attempt_id"])
        corrected = exact_entry("correction", correction)
        self.assertEqual(parse_message(corrected["logical_payload"]).reply_to, "original")
        self.assertNotEqual(corrected["attempt_id"], first_entry["attempt_id"])
        # Storage keys are sorted on disk; their order is not native prompt
        # order and index zero now identifies the correction, not the original.
        self.assertEqual([e["message_id"] for e in self.journal()], ["correction", "original"])
        self.assertEqual(len(self.host.prompts(self.b)), 2)
        prompts = self.host.prompts(self.b)
        entries = (first_entry, corrected)
        for entry in entries:
            self.assertEqual(sum(p["id"] == entry["attempt_id"] for p in prompts), 1)
        self.assertEqual([p["id"] for p in prompts], [e["attempt_id"] for e in entries])
        self.assertEqual([p["message"] for p in prompts], [e["payload"] for e in entries])
        self.assertEqual(self.cli(code=3)["batch"], [])
        self.assertEqual(len(self.host.prompts(self.b)), 2)
        self.assertEqual(self.host.prompts(self.b), prompts)
        for entry in entries:
            after = exact_entry(entry["message_id"], entry["logical_payload"])
            self.assertEqual((after["attempt_id"], after["receipt"]),
                             (entry["attempt_id"], entry["receipt"]))

    def test_library_prelaunch_watermark_and_continuation_past_full_board(self):
        self.host.start(self.b)
        full = [comment(i, self.text(f"old-{i}", message_type="STATUS")) for i in range(1, 2501)]
        forward = ("otto-board-continuation: successor=example/board-repo#2 "
                   f"board=bound-board run={self.b.run}\n")
        backward = ("otto-board-continuation: predecessor=example/board-repo#1 "
                    f"board=bound-board run={self.b.run}\n")
        transport = FakeTransport({1: issue(1, 2500, forward), 2: issue(2, 1, backward)},
                                  {1: full, 2: [comment(9001, self.text("pre-launch"))]})
        initial = self.initial(logical_board="bound-board")
        first = self.watch(transport=transport, initial=initial, capture=True)
        self.assertEqual(dict(first.state.watermark), {1: 2500, 2: 9001})
        self.assertEqual(self.host.prompts(self.b), [])
        transport.comments[2].append(comment(9002, self.text("launch-gap")))
        transport.issues[2]["comments"] = 2
        transport.touch("/repos/example/board-repo/issues/2")
        transport.touch("/repos/example/board-repo/issues/2/comments?per_page=100&page=1")
        second = self.watch(transport=transport, initial=initial)
        self.assertEqual([m.comment_id for m in second.batch], [9002])
        self.assertEqual(second.state.segments, (1, 2))
        self.assertEqual((second.state.frontier_segment, second.state.frontier_comment_id), (2, 9002))
        self.assertEqual([e["message_id"] for e in self.journal()], ["launch-gap"])
        with self.assertRaisesRegex(BoardReadError, "only for creating"):
            self.watch(transport=transport, initial=initial, capture=True)


class BrokerBoardReadCliTests(unittest.TestCase):
    """``otto board read`` on a GitHub App broker host.

    No raw token is set and ``gh auth token`` is refused (exit 4), exactly as
    the host's installed wrapper behaves; the credential probe and the read are
    both served by the same read-only ``gh api``. Only ``gh`` is a fixture — the
    production CLI dispatcher runs for real in a child interpreter.
    """

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.cache = self.root / "cache"
        self.board_file = self.root / "board.json"
        self.board_file.write_text(json.dumps({
            "issues": {"1": issue(1, 2)},
            "comments": {"1": [comment(11, board_text("m-1")),
                               comment(12, board_text("m-2"))]}}))
        self.gh = self.root / "gh"
        self.gh.write_text("#!" + sys.executable + "\n" + r'''
import json, os, re, sys
from pathlib import Path
if sys.argv[1:3] == ["auth", "token"]:
    sys.stderr.write("gh: To use GitHub CLI in automation, set the GH_TOKEN environment variable.\n")
    sys.exit(4)
assert sys.argv[1:3] == ["api", "--hostname"], sys.argv
endpoint = sys.argv[-1]
if endpoint == "/installation/repositories":
    print(json.dumps({"total_count": 1, "repositories": []}))
    sys.exit(0)
data = json.loads(Path(os.environ["BROKER_BOARD_FIXTURE"]).read_text())
issue_match = re.fullmatch(r"/repos/example/repo/issues/(\d+)", endpoint)
comment_match = re.fullmatch(
    r"/repos/example/repo/issues/(\d+)/comments\?per_page=100&page=(\d+)", endpoint)
if issue_match:
    payload = data["issues"][issue_match.group(1)]
elif comment_match:
    page = int(comment_match.group(2))
    payload = data["comments"][comment_match.group(1)][(page - 1) * 100:page * 100]
else:
    sys.exit(4)
sys.stdout.write('HTTP/2 200 OK\r\nETag: "v1"\r\n\r\n' + json.dumps(payload))
''')
        self.gh.chmod(0o700)
        self.env = {**os.environ,
                    "PATH": str(self.root) + os.pathsep + os.environ.get("PATH", ""),
                    "BROKER_BOARD_FIXTURE": str(self.board_file),
                    "PYTHONPATH": str(Path(boards.__file__).resolve().parents[3])}
        for name in ("GH_TOKEN", "GITHUB_TOKEN"):
            self.env.pop(name, None)

    def read(self, *, code=0):
        result = subprocess.run(
            [sys.executable, "-c", "from otto.cli import main; raise SystemExit(main())",
             "board", "read", "--repo", "example/repo", "--issue", "1", "--run", "run-1",
             "--to", "manager", "--to-session", "mgr-1", "--cache-dir", str(self.cache),
             "--json"],
            cwd=self.root, env=self.env, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result

    def test_board_read_succeeds_without_a_raw_token(self):
        payload = json.loads(self.read().stdout)
        self.assertEqual([m["logical_id"] for m in payload["messages"]], ["m-1", "m-2"])

    def test_board_read_fails_closed_when_gh_is_unauthenticated(self):
        self.gh.write_text("#!" + sys.executable + "\nimport sys\nsys.exit(4)\n")
        self.gh.chmod(0o700)
        self.assertIn("credential context", self.read(code=1).stderr)


class BoundBoardJournalOrderTests(unittest.TestCase):
    def test_persisted_key_order_is_not_logical_receipt_identity(self):
        """Storage-order regression only; no native delivery is simulated."""
        from otto.hosts import BindingStore, DeliveryResult, DeliveryStatus

        with tempfile.TemporaryDirectory() as root:
            store = BindingStore(Path(root))
            for boundary, message_id in enumerate(("original", "correction"), 1):
                body = board_text(message_id)
                digest = boards._payload_digest(body)
                claim = store.journal_claim(
                    "slot", 1, message_id, digest, "marker-" + message_id,
                    payload=body, logical_payload=body, pre_count=(boundary - 1) * 2,
                    pre_ids=[], boundary_at=boundary, attempt_id="attempt-" + message_id,
                    relay_version="17.4.0")
                store.journal_result(claim["key"], DeliveryResult(
                    DeliveryStatus.WOKEN, "slot", message_id=message_id, digest=digest,
                    receipt="receipt-" + message_id))
                if message_id == "original":
                    original = store.journal_get("slot", message_id, digest, 1)
            raw = store.transact(lambda d: list(d["journal"].values()), save=False)
            self.assertEqual([e["message_id"] for e in raw], ["correction", "original"])
            self.assertEqual(raw[0]["receipt"], "receipt-correction")
            self.assertNotEqual(raw[0]["attempt_id"], original["attempt_id"])
            self.assertEqual(store.journal_get("slot", "original", original["digest"], 1), original)


class RecipientLiveness(unittest.TestCase):
    """Opus 5.5 invariant 2: UNKNOWN never wakes, drift warns, interrupts gate."""

    def test_a_missing_state_is_unknown_never_live(self):
        for value in (None, "", "   "):
            with self.subTest(value=value):
                state = recipient_state(value, age_seconds=37 * 60)
                self.assertEqual(state.state, UNKNOWN)
                self.assertFalse(state.live)
                self.assertEqual(state.label, "UNKNOWN @37m")

    def test_known_liveness_is_normalized(self):
        for value in ("running", "active", "ACTIVE"):
            with self.subTest(value=value):
                self.assertTrue(recipient_state(value).live)
        self.assertFalse(recipient_state("paused").live)

    def test_unknown_posts_normally_but_never_speculatively_wakes(self):
        wakes, reason = wake_decision(recipient_state(None, age_seconds=30))
        self.assertFalse(wakes)
        self.assertIn("no speculative wake", reason)
        self.assertIn("UNKNOWN @30s", reason)

    def test_a_live_recipient_may_be_woken_and_a_paused_one_may_not(self):
        self.assertTrue(wake_decision(recipient_state("running"))[0])
        self.assertFalse(wake_decision(recipient_state("paused"))[0])

    def test_drift_warns_only_when_a_live_snapshot_changed(self):
        self.assertIsNone(drift_warning(recipient_state("running"),
                                        recipient_state("running")))
        self.assertIsNone(drift_warning(recipient_state(None), recipient_state("paused")))
        warning = drift_warning(recipient_state("running"), recipient_state("paused"))
        self.assertIn("drifted", warning)
        self.assertIn("running", warning)
        self.assertIn("paused", warning)

    def test_interrupt_gate_requires_a_reason_for_a_promoted_type(self):
        self.assertIsNone(interrupt_gate("REQUEST", interrupt=True, reason=None))
        self.assertIsNone(interrupt_gate("STATUS", interrupt=False, reason=None))
        refusal = interrupt_gate("STATUS", interrupt=True, reason="  ")
        self.assertIn("--reason", refusal)
        self.assertIsNone(interrupt_gate("STATUS", interrupt=True, reason="owner paged"))

    def test_interrupt_gate_enforces_the_rate_cap(self):
        refusal = interrupt_gate("STATUS", interrupt=True, reason="paged",
                                 recent=INTERRUPT_CAP)
        self.assertIn("rate cap", refusal)
        self.assertIsNone(interrupt_gate("STATUS", interrupt=True, reason="paged",
                                         recent=INTERRUPT_CAP - 1))

    def test_native_interrupt_types_need_no_promotion(self):
        """The one interrupt vocabulary already wakes: `--interrupt` is a no-op.

        §7 Phase 3 makes ``boards`` the sole home of all seven types the relay
        and ``correspondence`` had each spelled differently (``RULING``/
        ``ANSWER`` only woke in the relay, ``NACK`` only here).
        """
        self.assertEqual(INTERRUPT_TYPES,
                         ("DECISION", "REQUEST", "RULING", "ANSWER", "BLOCKED",
                          "TOOL-FAULT", "NACK"))
        for message_type in ("DECISION", "TOOL-FAULT"):
            with self.subTest(message_type=message_type):
                self.assertIsNone(interrupt_gate(message_type, interrupt=True, reason=None))
        for message_type in ("REQUEST", "BLOCKED", "NACK", "RULING", "ANSWER"):
            with self.subTest(message_type=message_type):
                self.assertIsNone(interrupt_gate(message_type, interrupt=True, reason=None))
        # A genuinely non-interrupt type still needs a reason to be promoted.
        self.assertIsNotNone(interrupt_gate("STATUS", interrupt=True, reason=None))


class BoardReaderFindingTests(unittest.TestCase):
    """RM#22: the raw reader reports a malformed board post, never drops it silently.

    ``read_messages`` skips any comment it cannot parse. A headerless human
    comment is not a board message and stays silent; a comment laid out in the
    board's own header grammar that fails to parse is a real malformed post and
    must be surfaced as a finding. Canonical posts carrying optional ``cc:``
    are accepted cleanly (RM#22/8224020363).
    """

    UNKNOWN_FIELD = ("run: run-1\n"
                     "message_id: m-unknown\n"
                     "from: author\n"
                     "to: manager\n"
                     "type: STATUS\n"
                     "priority: urgent\n"
                     "\n"
                     "A STATUS carrying an undeclared header field.\n")
    WITH_CC = ("run: run-1\n"
               "message_id: m-cc\n"
               "from: author\n"
               "to: manager\n"
               "cc: astrid-initiative-lead; chairman\n"
               "type: STATUS\n"
               "reply_to: none\n"
               "\n"
               "A STATUS carrying the optional cc header.\n")
    MISSING_TYPE = ("run: run-1\n"
                    "message_id: m-missing\n"
                    "from: author\n"
                    "to: manager\n"
                    "\n"
                    "Missing the required type field.\n")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "cache"

    def read(self, transport, **kwargs):
        kwargs.setdefault("repository", "example/board-repo")
        kwargs.setdefault("root_issue", 1)
        kwargs.setdefault("run", "run-1")
        reader = ConditionalBoardReader(transport, scope="scope-findings", cache_dir=self.cache)
        return reader, read_messages_with_findings(reader, **kwargs)

    def test_attempts_board_message_separates_a_header_from_prose(self):
        self.assertTrue(attempts_board_message(self.UNKNOWN_FIELD))
        self.assertTrue(attempts_board_message("run: run-1\nmessage_id: m\nnotice"))
        self.assertFalse(attempts_board_message("Great work everyone -- merging now.\n"))
        # A leading field the board never declared is prose, not a board header.
        self.assertFalse(attempts_board_message("priority: urgent\n\nnote\n"))
        self.assertFalse(attempts_board_message("TL;DR: all green, no action needed.\n"))
        self.assertFalse(attempts_board_message(None))

    def test_a_canonical_post_with_cc_is_read_without_findings(self):
        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, board_text("m-ok")),
            comment(2, self.WITH_CC)]})
        _reader, (records, findings) = self.read(transport)
        self.assertEqual([message.message_id for message, _ in records], ["m-ok", "m-cc"])
        self.assertEqual(records[1][0].cc, "astrid-initiative-lead; chairman")
        self.assertEqual(findings, ())

    def test_a_malformed_board_post_is_reported_as_a_finding(self):
        transport = FakeTransport({1: issue(1, 3)}, {1: [
            comment(1, board_text("m-ok")),
            comment(2, self.UNKNOWN_FIELD),
            comment(3, self.MISSING_TYPE)]})
        _reader, (records, findings) = self.read(transport)
        self.assertEqual([message.message_id for message, _ in records], ["m-ok"])
        self.assertEqual([finding.comment_id for finding in findings], [2, 3])
        self.assertEqual([finding.error for finding in findings],
                         ["unknown board header field 'priority'",
                          "missing board header field 'type'"])
        bad = findings[0]
        self.assertIsInstance(bad, MalformedComment)
        self.assertEqual((bad.segment_issue, bad.author, bad.url),
                         (1, "sender", "https://example.test/c/2"))
        self.assertEqual(bad.to_dict(), {
            "comment_id": 2, "segment_issue": 1, "author": "sender",
            "url": "https://example.test/c/2", "error": "unknown board header field 'priority'"})

    def test_a_headerless_human_comment_stays_silently_skipped(self):
        transport = FakeTransport({1: issue(1, 3)}, {1: [
            comment(1, "Great work everyone -- merging now.\n"),
            comment(2, "TL;DR: all green, no action needed.\n"),
            comment(3, board_text("m-ok"))]})
        _reader, (records, findings) = self.read(transport)
        self.assertEqual([message.message_id for message, _ in records], ["m-ok"])
        self.assertEqual(findings, ())

    def test_read_messages_keeps_its_bare_tuple_contract(self):
        transport = FakeTransport({1: issue(1, 2)}, {1: [
            comment(1, board_text("m-ok")), comment(2, self.UNKNOWN_FIELD)]})
        reader, (records, _findings) = self.read(transport)
        self.assertEqual(
            read_messages(reader, repository="example/board-repo", root_issue=1, run="run-1"),
            records)


class PulseCodecFindingTests(unittest.TestCase):
    """The pulse codec applies the same headerless-vs-malformed distinction."""

    def setUp(self):
        from otto.cli import _board_codec

        self.codec = _board_codec
        self.workspace = SimpleNamespace(config=SimpleNamespace(board_type_extensions=None))
        self.now = datetime(2026, 12, 28, 18, 0, tzinfo=timezone.utc)

    def post(self, comment_id, body):
        return SimpleNamespace(comment_id=comment_id, body=body, board="example/board-repo#1",
                               author="sender", url=f"https://example.test/c/{comment_id}",
                               at=self.now)

    def test_a_malformed_post_is_a_finding_and_prose_is_not(self):
        findings = []
        waiting = self.codec(self.workspace, findings=findings).waiting
        waiting([self.post(1, board_text("m-ok")),
                 self.post(2, BoardReaderFindingTests.UNKNOWN_FIELD),
                 self.post(3, "Great work -- merging now.\n"),
                 self.post(4, BoardReaderFindingTests.WITH_CC)],
                role="manager", run="run-1", now=self.now)
        self.assertEqual([finding["comment_id"] for finding in findings], [2])
        self.assertEqual(findings[0]["error"], "unknown board header field 'priority'")
        self.assertEqual((findings[0]["board"], findings[0]["author"], findings[0]["url"]),
                         ("example/board-repo#1", "sender", "https://example.test/c/2"))

    def test_a_caller_without_a_finding_sink_is_unaffected(self):
        waiting = self.codec(self.workspace).waiting
        self.assertEqual(
            waiting([self.post(2, BoardReaderFindingTests.UNKNOWN_FIELD)], role="manager", run="run-1",
                    now=self.now),
            {})


if __name__ == "__main__":
    unittest.main()
