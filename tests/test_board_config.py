"""TP-4: issue and board type declarations through the workspace loader."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from otto.packs.boards.boards import BoardFormatError, board_types, body_form_registry, format_message, issue_types, parse_message, validate_body_form
from otto.config import load_skill_config, load_workspace, read_declaration
from otto.ids import LocatedError


BASE = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"
'''

EXTENSIONS = '''
[issues.types]
research = "Investigate an open question."

[boards.types]
ACK = "Acknowledge receipt."
READY-PROOF = "Present an exact candidate."
'''

MESSAGE = (
    "run: run-1\n"
    "message_id: m-1\n"
    "from: author\n"
    "to: manager\n"
    "type: READY-PROOF\n"
    "reply_to: none\n\n"
    "Candidate evidence.\n"
)


class BoardConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "otto.toml"

    def load(self, extra=""):
        self.path.write_text(BASE + extra, encoding="utf-8")
        return load_workspace(self.root)

    def test_absent_and_empty_declarations_use_only_builtins(self):
        for extra in ("", "\n[issues]\n[boards]\n",
                      "\n[issues.types]\n[boards.types]\n"):
            with self.subTest(extra=extra):
                config = self.load(extra).config
                self.assertEqual(config.issue_types, issue_types())
                self.assertEqual(config.board_types, board_types())
                self.assertEqual(config.issue_type_extensions, {})
                self.assertEqual(config.board_type_extensions, {})

    def test_independent_optional_tables_and_no_cross_workspace_leakage(self):
        issues = self.load('\n[issues.types]\nresearch = "Investigate."\n').config
        boards = self.load('\n[boards.types]\nACK = "Acknowledge."\n').config
        self.assertIn("research", issues.issue_types)
        self.assertEqual(issues.board_types, board_types())
        self.assertIn("ACK", boards.board_types)
        self.assertEqual(boards.issue_types, issue_types())
        self.assertEqual(self.load().config.issue_types, issue_types())
        self.assertEqual(self.load().config.board_types, board_types())

    def test_extensions_from_one_declaration_drive_parser_and_formatter(self):
        with patch("otto.config.read_declaration", wraps=read_declaration) as reader:
            config = self.load(EXTENSIONS).config
        reader.assert_called_once_with(self.path, display_path="otto.toml")
        self.assertEqual(config.issue_type_extensions, {"research": "Investigate an open question."})
        self.assertEqual(config.board_type_extensions, {
            "ACK": "Acknowledge receipt.", "READY-PROOF": "Present an exact candidate.",
        })
        self.assertEqual(config.issue_types, issue_types(config.issue_type_extensions))
        self.assertEqual(config.board_types, board_types(config.board_type_extensions))
        message = parse_message(MESSAGE, extra_types=config.board_type_extensions)
        self.assertEqual(message.message_type, "READY-PROOF")
        self.assertEqual(format_message(message, extra_types=config.board_type_extensions), MESSAGE)
        with self.assertRaisesRegex(BoardFormatError, "unknown board message type 'READY-PROOF'"):
            parse_message(MESSAGE)
        with self.assertRaisesRegex(BoardFormatError, "unknown board message type 'SURPRISE'"):
            parse_message(MESSAGE.replace("READY-PROOF", "SURPRISE"),
                          extra_types=config.board_type_extensions)

    def test_hb2c_workspace_declarations_supply_forms_without_changing_other_types(self):
        config = self.load(
            '[boards.types]\n'
            'REPORT = "Report.\\n@body-fields: subject, result"\n'
            'ACK = "Acknowledge."\n').config
        forms = body_form_registry(config.board_type_extensions)
        self.assertEqual(set(forms) - set(body_form_registry()), {"REPORT"})
        self.assertEqual(forms["REPORT"].required_fields, ("subject", "result"))
        self.assertEqual(forms["REPORT"].render(), "subject: <value>\nresult: <value>")
        self.assertEqual(config.board_types["ACK"], "Acknowledge.")
        message = parse_message(MESSAGE.replace("READY-PROOF", "REPORT")
                                .replace("Candidate evidence.", "subject: demo\nresult: ok"),
                                extra_types=config.board_type_extensions)
        self.assertEqual(validate_body_form(message, extra_types=config.board_type_extensions),
                         {"subject": "demo", "result": "ok"})
        with self.assertRaises(TypeError):
            forms["OTHER"] = forms["REPORT"]
        self.assertEqual(body_form_registry(self.load().config.board_type_extensions),
                         body_form_registry())

    def test_hb2c_invalid_required_fields_have_authored_locations(self):
        for fields in ("", "subject, subject", "Subject", "subject,"):
            with self.subTest(fields=fields):
                self.refuse(
                    f'[boards.types]\nREPORT = "Report.\\n@body-fields: {fields}"',
                    "REPORT =", "board type 'REPORT' has invalid or duplicate required body fields")

    def test_hb2c_dev_declares_only_selected_message_forms(self):
        root = Path(__file__).resolve().parents[1] / "dev"
        forms = body_form_registry(load_workspace(root).config.board_type_extensions)
        # The packaged defaults (DEEP, INTERVENTION) supply forms; ``dev`` adds only these.
        self.assertEqual(set(forms) - {"DEEP", "INTERVENTION"},
                         {"GO", "RESERVE", "READY-PROOF", "MERGED", "RELEASE"})
        self.assertEqual(body_form_registry()["DEEP"].required_fields,
                         ("window", "pattern", "evidence", "change made", "escalation"))
        self.assertEqual(forms["GO"].required_fields, ("task", "repository", "base"))
        self.assertEqual(forms["RESERVE"].required_fields, ("task", "holder", "base"))
        self.assertEqual(forms["READY-PROOF"].required_fields,
                         ("repository", "branch", "head", "base", "tests run", "claims left"))
        self.assertEqual(forms["MERGED"].required_fields, ("task", "head", "proof", "closed"))
        self.assertEqual(forms["RELEASE"].required_fields, ("task", "reason", "branch", "head"))

    def test_loaded_maps_are_immutable(self):
        config = self.load(EXTENSIONS).config
        for mapping in (config.issue_types, config.board_types,
                        config.issue_type_extensions, config.board_type_extensions):
            with self.subTest(mapping=mapping):
                with self.assertRaises(TypeError):
                    mapping["new"] = "Not a declaration."

    def test_compact_kinds_and_skill_loader_keep_the_same_declaration(self):
        workspace = self.load('''
[kinds.direction]
name = "direction"
files = ["vision.md"]
''' + EXTENSIONS)
        self.assertEqual(workspace.record_kinds[0].name, "direction")
        self.assertEqual(workspace.config.issue_types["research"], "Investigate an open question.")
        self.assertIn("READY-PROOF", workspace.config.board_types)
        self.assertEqual(load_skill_config(self.root), workspace.skill_config)

    def test_invalid_shapes_and_unknown_keys_keep_authored_locations(self):
        cases = (
            ("[issues]\ntypes = []", "types =", "issues.types must be a table"),
            ("[boards]\ntypes = false", "types =", "boards.types must be a table"),
            ("[issues]\ntypo = {}", "typo =", "unknown key 'typo' in issues"),
            ("[boards]\ntypo = {}", "typo =", "unknown key 'typo' in boards"),
            ("[unrelated]\ntypes = {}", "[unrelated]", "unknown key 'unrelated' in otto.toml"),
        )
        for extra, needle, message in cases:
            with self.subTest(extra=extra):
                self.refuse(extra, needle, message)
        for section in ("issues", "boards"):
            text = f'{section} = []\n' + BASE
            self.path.write_text(text, encoding="utf-8")
            with self.subTest(section=section):
                with self.assertRaises(LocatedError) as raised:
                    load_workspace(self.root)
                self.assertEqual(str(raised.exception),
                                 f"otto.toml:1: {section} must be a table")

    def test_invalid_entries_and_default_redefinitions_keep_authored_locations(self):
        cases = (
            ('[issues.types]\nBUG = "Invalid."', "BUG =", "invalid issue type name 'BUG'"),
            ('[boards.types]\nstatus = "Invalid."', "status =", "invalid board type name 'status'"),
            ('[issues.types]\nbug = "Override."', "bug =", "cannot redefine default issue type 'bug'"),
            ('[boards.types]\nSTATUS = "Override."', "STATUS =", "cannot redefine default board type 'STATUS'"),
            ('[issues.types]\nresearch = 1', "research =", "issue type 'research' needs a nonempty description"),
            ('[boards.types]\nACK = "  "', "ACK =", "board type 'ACK' needs a nonempty description"),
        )
        for extra, needle, message in cases:
            with self.subTest(extra=extra):
                self.refuse(extra, needle, message)
                with self.assertRaises(LocatedError) as raised:
                    load_skill_config(self.root)
                self.assertIn(message, str(raised.exception))

    def refuse(self, extra, needle, message):
        text = BASE + "\n" + extra + "\n"
        self.path.write_text(text, encoding="utf-8")
        line = next(i for i, value in enumerate(text.splitlines(), 1) if needle in value)
        with self.assertRaises(LocatedError) as raised:
            load_workspace(self.root)
        self.assertEqual(str(raised.exception), f"otto.toml:{line}: {message}")

    def test_deep_dive_log_is_absent_by_default(self):
        self.assertIsNone(self.load().config.deep_dive_log)

    def test_deep_dive_log_loads_a_qualified_address(self):
        config = self.load('\n[boards]\ndeep_dive_log = "banodoco/otto#839"').config
        self.assertEqual(config.deep_dive_log, "banodoco/otto#839")

    def test_deep_dive_log_is_refused_at_its_authored_location(self):
        for value in ("otto", "banodoco/otto", "banodoco/otto#x", "#839"):
            with self.subTest(value=value):
                self.refuse(f'[boards]\ndeep_dive_log = "{value}"', "deep_dive_log =",
                            f"boards.deep_dive_log {value!r} must look like 'owner/repo#number'")

    def test_unknown_boards_key_is_still_refused(self):
        self.refuse("[boards]\ndeep_dive_logs = \"a/b#1\"", "deep_dive_logs =",
                    "unknown key 'deep_dive_logs' in boards")


if __name__ == "__main__":
    unittest.main()
