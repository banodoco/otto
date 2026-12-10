"""TP-4: transport-neutral vocabulary and board message contract.
HB-2a: board read/watch transport (cursor, wake filter, watermark, journal,
continuation, conditional cache) over a fake GitHub transport."""

from dataclasses import replace
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from otto import boards
from otto.boards import (
    ACTIONABLE, FILTERED_BROADCAST, FILTERED_MALFORMED, FILTERED_UNBOUND_SESSION,
    FILTERED_UNKNOWN_TYPE, FILTERED_WRONG_RECIPIENT, FILTERED_WRONG_RUN,
    INFORMATIONAL, BoardFormatError, BoardMessage, BoardReadError,
    ConditionalBoardReader, DeliveryOutcome, FetchResult, acknowledge,
    board_types, capture_watermark, format_message, initial_delivery_state,
    issue_types, load_delivery_state, parse_message, read_board, save_delivery_state,
    watch_board,
)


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
        self.assertEqual(set(board_types()), {"STATUS", "REQUEST", "DECISION", "DONE", "BLOCKED"})
        for name in board_types():
            with self.subTest(name=name):
                candidate = replace(message, message_type=name)
                self.assertEqual(parse_message(format_message(candidate)), candidate)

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


def comment(comment_id, body, author="sender"):
    return {"id": comment_id, "body": body, "user": {"login": author},
            "html_url": f"https://example.test/c/{comment_id}"}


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


class AcceptingAdapter:
    def __init__(self):
        self.batches = []

    def deliver(self, batch):
        self.batches.append(list(batch))
        return DeliveryOutcome("accepted", receipt="receipt-1")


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
        with patch.object(boards, "_gh_transport", transport), \
                patch.object(boards, "board_credential_scope", return_value="cli-scope"), \
                redirect_stdout(out):
            status = main(["board", "read", "--repo", "example/board-repo", "--issue", "1",
                           "--run", "run-1", "--to", "manager", "--to-session", "mgr-1",
                           "--cache-dir", str(self.cache), "--json"])
        self.assertEqual(status, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual([m["classification"] for m in payload["messages"]],
                         [FILTERED_WRONG_RECIPIENT, ACTIONABLE])
        state_path = Path(self.tmp.name) / "cli-state.json"
        out = io.StringIO()
        with patch.object(boards, "_gh_transport", transport), \
                patch.object(boards, "board_credential_scope", return_value="cli-scope"), \
                redirect_stdout(out):
            status = main(["board", "watch", "--repo", "example/board-repo", "--issue", "1",
                           "--run", "run-1", "--to", "manager", "--to-session", "mgr-1",
                           "--cache-dir", str(self.cache), "--state", str(state_path),
                           "--json"])
        self.assertEqual(status, 3)  # no adapter configured yet: journalled, pending
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["outcome"], "unsupported")
        self.assertEqual(len(payload["pending"]), 1)
        self.assertEqual(load_delivery_state(state_path).frontier_comment_id, 1)


if __name__ == "__main__":
    unittest.main()
