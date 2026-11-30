"""TP-4: transport-neutral vocabulary and board message contract."""

from dataclasses import replace
import unittest

from otto.boards import (
    BoardFormatError, BoardMessage, board_types, format_message, issue_types,
    parse_message,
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


if __name__ == "__main__":
    unittest.main()
