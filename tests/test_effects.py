"""Exercise bound effects in scratch trees; board HTTPS is always a fake."""
from pathlib import Path
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from otto.transitions import Guard, Transition, run_transition


HEADER = ("Task / outcome", "Route", "Progress")
TABLE = ("| Task / outcome | Route | Progress |\r\n"
         "| --- | --- | --- |\r\n"
         "| **A-1** Write  | X  | [ ] pending  |\r\n"
         "| A-10 Leave alone | N | [ ] \tkeep  |\n")
MARK = "message_id: wf2-example"
REPO = "example/scratch"
ISSUES = "/repos/example/scratch/issues"
COMMENTS = ISSUES + "/7/comments"

class FakeResponse:
    def __init__(self, status, value):
        self.status = status
        self.value = value

    def read(self):
        return json.dumps(self.value).encode("utf-8")


class FakeGitHub:
    """Fake the HTTPS boundary, not the safe-send/credential/store machinery."""

    def __init__(self, test, host, timeout):
        test.assertEqual(host, "api.github.com")
        test.assertEqual(timeout, 60)
        self.test = test
        self.response = None

    def request(self, method, endpoint, body=None, headers=None):
        from urllib.parse import parse_qs, urlsplit

        test = self.test
        test.assertEqual(headers["Authorization"], "Bearer fake-board-token")
        url = urlsplit(endpoint)
        test.assertFalse(url.scheme or url.netloc)
        state = test.load()
        payload = json.loads(body) if body is not None else None
        state["calls"].append([method, endpoint, payload])
        test.save(state)

        def reply(status, item):
            self.response = FakeResponse(status, item)

        if method == "GET" and url.path == "/user":
            return reply(state.get("user_status", 200),
                         state.get("user_body", {"login": "fixture-poster"}))
        if method == "GET":
            test.assertIsNone(payload)
            if state.get("fail_get"):
                return reply(503, {})
            if state.get("bad_get"):
                return reply(200, {})
            if url.path == "/repos/" + REPO:
                if state.get("repo_status", 200) != 200:
                    return reply(state["repo_status"], {})
                return reply(200, {"full_name": state.get("repo_full_name", REPO)})
            if url.path in (ISSUES, COMMENTS):
                key = "issues" if url.path == ISSUES else "comments"
                query = parse_qs(url.query)
                test.assertEqual(query.get("per_page"), ["100"])
                test.assertEqual(set(query), {"state", "per_page", "page"} if key == "issues"
                                 else {"per_page", "page"})
                if key == "issues":
                    test.assertEqual(query["state"], ["all"])
                page = int(query["page"][0])
                test.assertGreater(page, 0)
                return reply(200, state[key][100*(page-1):100*page])
            if url.path.startswith(ISSUES + "/comments/"):
                key, native_field = "comments", "id"
            elif url.path.startswith(ISSUES + "/"):
                key, native_field = "issues", "number"
            else:
                test.fail("unexpected native read path")
            test.assertFalse(url.query)
            native = int(url.path.rsplit("/", 1)[-1])
            for item in state[key]:
                if item.get(native_field) == native:
                    if state.get("bad_readback"):
                        item = dict(item, body="different provider content")
                    return reply(200, item)
            return reply(404, {})

        test.assertEqual(method, "POST")
        test.assertFalse(url.query)
        test.assertIn(url.path, (ISSUES, COMMENTS))
        key = "issues" if url.path == ISSUES else "comments"
        test.assertEqual(set(payload), {"title", "body", "labels"} if key == "issues" else {"body"})
        if state.get("fail_post"):
            # Ambiguous response; no definitive no-send evidence is returned.
            return reply(503, {})
        number = 1000 + len(state[key])
        web = "https://github.com/" + REPO + "/issues/"
        api = "https://api.github.com/repos/" + REPO
        item = dict(payload, user={"login": state.get("author_login", "fixture-poster")})
        if key == "issues":
            item.update(number=number, id=number+10000, html_url=web + str(number),
                        repository_url=api, labels=[{"name": name} for name in payload["labels"]])
        else:
            item.update(id=number, html_url=web + "7#issuecomment-" + str(number),
                        issue_url=api + "/issues/7")
        state[key].append(item)
        test.save(state)
        if state.get("redirect_post"):
            return reply(307, {})
        return reply(201, {} if state.get("bad_post") else item)

    def getresponse(self):
        return self.response

    def close(self):
        pass


class FileEffectsTests(unittest.TestCase):
    def setUp(self):
        from otto import effects
        self.effects = effects
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.path = self.root / "tasks.md"
        self.path.write_bytes(TABLE.encode())

    def run_effects(self, *effects, dry_run=False):
        return run_transition(None, Transition("example", "Example",
                              effects=lambda workspace, args: effects), dry_run=dry_run)

    def test_record_renders_literal_template_once_and_retry_skips(self):
        effect = self.effects.record_from_template(
            self.root, "projects/one/plan.md", "# [TITLE]\r\n[TEXT]\r\n{literal}\n",
            {"[TITLE]": "[TEXT]", "[TEXT]": "Hello"})
        target = self.root / "projects/one/plan.md"
        self.assertTrue(effect.needed())
        dry = self.run_effects(effect, dry_run=True)
        self.assertEqual(dry.planned_changes, (effect.name,))
        self.assertFalse((self.root / "projects").exists())
        self.assertEqual(self.run_effects(effect).changed, ("projects/one/plan.md",))
        self.assertEqual(target.read_bytes(), b"# [TEXT]\r\nHello\r\n{literal}\n")
        stamp = target.stat().st_mtime_ns
        self.assertFalse(effect.needed())
        self.assertIsNone(effect.apply())
        self.assertEqual(target.stat().st_mtime_ns, stamp)

    def test_record_existing_conflict_and_explicit_previous_update(self):
        self.path.write_bytes(b"old\r\n")
        effect = self.effects.record_from_template(self.root, "tasks.md", "new\n")
        self.assertFalse(self.run_effects(effect).ok)
        self.assertEqual(self.path.read_bytes(), b"old\r\n")
        update = self.effects.record_from_template(
            self.root, "tasks.md", "new\n", previous="old\r\n")
        self.assertTrue(update.needed())
        self.path.write_bytes(b"external edit")
        self.assertFalse(self.run_effects(update).ok)
        self.assertEqual(self.path.read_bytes(), b"external edit")
        self.path.write_bytes(b"old\r\n")
        self.assertEqual(update.apply(), "tasks.md")
        self.assertFalse(update.needed())
        self.assertEqual(self.path.read_bytes(), b"new\n")

    def test_unused_replacement_and_escaping_path_refused_without_writes(self):
        with self.assertRaises(ValueError):
            self.effects.record_from_template(self.root, "new.md", "text", {"[MISSING]": "value"})
        for path in ("../outside.md", str(self.root / "absolute.md")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.effects.record_from_template(self.root, path, "text")
        self.assertFalse((self.root / "new.md").exists())

    def test_symlink_target_is_refused(self):
        outside = self.root / "original.md"
        outside.write_bytes(b"keep")
        alias = self.root / "alias.md"
        alias.symlink_to(outside)
        with self.assertRaises(ValueError):
            self.effects.record_from_template(self.root, "alias.md", "replace")
        self.assertEqual(outside.read_bytes(), b"keep")

    def test_task_row_changes_only_selected_cells_and_preserves_every_other_byte(self):
        fence = chr(96) * 3
        original = (f"{fence}md\n{TABLE}{fence}\n# Live\n" + TABLE + "\nTrailing \t ")
        self.path.write_bytes(original.encode())
        effect = self.effects.update_table_row(
            self.root, "tasks.md", HEADER, "A-1",
            {"Route": "S", "Progress": "[ ] assigned"}, task_id=True)
        dry = self.run_effects(effect, dry_run=True)
        self.assertEqual(dry.planned_changes, (effect.name,))
        self.assertEqual(self.path.read_bytes(), original.encode())
        self.assertEqual(effect.apply(), "tasks.md")
        expected = original.replace("# Live\n" + TABLE, "# Live\n" + TABLE.replace(
            "| X  | [ ] pending  |", "| S  | [ ] assigned  |"))
        self.assertEqual(self.path.read_bytes(), expected.encode())
        self.assertFalse(effect.needed())
        self.assertIsNone(effect.apply())

    def test_generic_row_uses_named_key_column_and_exact_match(self):
        original = "Name | Id | Value\n--- | --- | ---\nAlpha | a | first\nBeta | aa | second\n"
        self.path.write_text(original, encoding="utf-8")
        effect = self.effects.update_table_row(
            self.root, "tasks.md", ("Name", "Id", "Value"), "a",
            {"Value": "changed"}, key_column="Id")
        self.assertEqual(effect.apply(), "tasks.md")
        self.assertEqual(self.path.read_text(), original.replace("a | first", "a | changed"))

    def test_table_effects_share_relative_path_identity_and_replay(self):
        for path in (Path("tasks.md"), "./tasks.md"):
            with self.subTest(path=path):
                self.path.write_bytes(TABLE.encode())
                update = self.effects.update_table_row(
                    self.root, path, HEADER, "A-1", {"Route": "S"}, task_id=True)
                tick = self.effects.tick_table_row(
                    self.root, path, HEADER, "A-1", task_id=True)
                for effect in (update, tick):
                    self.assertTrue(effect.needed())
                    self.assertEqual(effect.apply(), "tasks.md")
                    self.assertFalse(effect.needed())
                    self.assertIsNone(effect.apply())
                self.assertEqual(self.path.read_bytes(),
                                 TABLE.replace("| X  | [ ]", "| S  | [x]").encode())

    def test_relative_table_path_keeps_workspace_guards(self):
        alias = self.root / "alias.md"
        alias.symlink_to(self.path)
        for path in (self.path.resolve(), Path("../tasks.md"), Path("alias.md")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.effects.tick_table_row(self.root, path, HEADER, "A-1", task_id=True)
        self.assertEqual(self.path.read_bytes(), TABLE.encode())

    def test_tick_uses_current_row_and_preserves_or_sets_suffix(self):
        tick = self.effects.tick_table_row(
            self.root, "tasks.md", HEADER, "A-1", task_id=True,
            suffix="[proof](inputs.md)")
        self.assertEqual(tick.apply(), "tasks.md")
        self.assertEqual(self.path.read_bytes(), TABLE.replace(
            "[ ] pending", "[x] [proof](inputs.md)").encode())
        self.assertIsNone(tick.apply())
        tick_other = self.effects.tick_table_row(
            self.root, "tasks.md", HEADER, "A-10", task_id=True)
        self.assertEqual(tick_other.apply(), "tasks.md")
        self.assertIn(b"[x] \tkeep  |", self.path.read_bytes())

    def test_tick_refuses_unrecognized_state(self):
        self.path.write_bytes(TABLE.replace("[ ] pending", "later [ ]").encode())
        effect = self.effects.tick_table_row(self.root, "tasks.md", HEADER, "A-1", task_id=True)
        self.assertFalse(self.run_effects(effect).ok)
        self.assertIn(b"later [ ]", self.path.read_bytes())

    def test_duplicate_missing_malformed_row_and_invalid_cell_fail_closed(self):
        for text, key in ((TABLE + "\n" + TABLE, "A-1"), (TABLE, "not-found"),
                          (TABLE.replace("| X  | [ ] pending  |", "| X  |"), "A-1")):
            with self.subTest(text=text, key=key):
                self.path.write_bytes(text.encode())
                effect = self.effects.update_table_row(
                    self.root, "tasks.md", HEADER, key, {"Route": "S"}, task_id=True)
                self.assertFalse(self.run_effects(effect).ok)
                self.assertEqual(self.path.read_bytes(), text.encode())
        for updates in ({"Route": "X|N"}, {"Route": "X\nN"}, {"Missing": "N"},
                        {"Task / outcome": "B-1"}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.effects.update_table_row(self.root, "tasks.md", HEADER, "A-1",
                                              updates, task_id=True)

    def test_apply_rereads_latest_table_and_does_not_restore_stale_other_row(self):
        effect = self.effects.update_table_row(
            self.root, "tasks.md", HEADER, "A-1", {"Route": "S"}, task_id=True)
        self.assertTrue(effect.needed())
        latest = TABLE.replace("A-10 Leave alone", "A-10 New text")
        self.path.write_bytes(latest.encode())
        self.assertEqual(effect.apply(), "tasks.md")
        self.assertEqual(self.path.read_bytes(), latest.replace("| X  |", "| S  |").encode())

    POSTS_HEADER = ("Deliverable", "Channel", "Planned", "Status", "Approved by", "Link")
    POSTS_TABLE = ("| Deliverable | Channel | Planned | Status | Approved by | Link |\n"
                   "| --- | --- | --- | --- | --- | --- |\n"
                   "| creative-work | scratch-x | 2026-12-11 | approved | POM | — |\n"
                   "| creative-work | scratch-discord | 2026-12-11 | approved | POM | — |\n"
                   "| making-of | scratch-x | 2026-12-11 | approved | POM | — |\n"
                   "| making-of | scratch-discord | 2026-12-11 | approved | POM | — |\n")

    def _posts_effect(self, **extra):
        kwargs = dict(
            section="Posts",
            compound_key=(("Deliverable", "creative-work"),
                          ("Channel", "scratch-x"), ("Planned", "2026-12-11")),
            expected={"Deliverable": "creative-work", "Channel": "scratch-x",
                      "Planned": "2026-12-11", "Status": "approved", "Link": "—"})
        kwargs.update(extra)
        return self.effects.update_table_row(
            self.root, "tasks.md", self.POSTS_HEADER, None,
            {"Status": "posted", "Link": "https://example.invalid/x"}, **kwargs)

    def test_compound_key_selects_one_row_of_four_by_tuple(self):
        original = "# Piece\n\n## Posts\n\n" + self.POSTS_TABLE
        self.path.write_text(original, encoding="utf-8")
        effect = self._posts_effect()
        dry = self.run_effects(effect, dry_run=True)
        self.assertEqual(dry.planned_changes, (effect.name,))
        self.assertEqual(self.path.read_text(encoding="utf-8"), original)
        self.assertEqual(effect.apply(), "tasks.md")
        expected = original.replace(
            "scratch-x | 2026-12-11 | approved | POM | —",
            "scratch-x | 2026-12-11 | posted | POM | https://example.invalid/x", 1)
        self.assertEqual(self.path.read_text(encoding="utf-8"), expected)
        self.assertFalse(effect.needed())
        self.assertIsNone(effect.apply())
        self.assertEqual(self.path.read_text(encoding="utf-8"), expected)

    def test_section_selects_one_of_two_same_header_tables(self):
        original = ("## Posts\n\n" + self.POSTS_TABLE + "\n## Archive\n\n"
                    + self.POSTS_TABLE)
        self.path.write_text(original, encoding="utf-8")
        effect = self._posts_effect()
        self.assertEqual(effect.apply(), "tasks.md")
        changed = self.path.read_text(encoding="utf-8")
        self.assertEqual(changed.count("| posted |"), 1)
        self.assertLess(changed.index("| posted |"),
                        changed.index("## Archive"))
        # Without a section the same key matches in both tables: refuse.
        self.path.write_text(original, encoding="utf-8")
        unscoped = self.effects.update_table_row(
            self.root, "tasks.md", self.POSTS_HEADER, None,
            {"Status": "posted"},
            compound_key=(("Deliverable", "creative-work"),
                          ("Channel", "scratch-x"), ("Planned", "2026-12-11")))
        self.assertFalse(self.run_effects(unscoped).ok)
        self.assertEqual(self.path.read_text(encoding="utf-8"), original)

    def test_duplicate_tuple_refuses_with_zero_writes(self):
        duplicate = self.POSTS_TABLE.replace(
            "| creative-work | scratch-x | 2026-12-11 | approved | POM | — |\n",
            "| creative-work | scratch-x | 2026-12-11 | posted | POM | https://example.invalid/x |\n"
            "| creative-work | scratch-x | 2026-12-11 | approved | POM | — |\n", 1)
        original = "## Posts\n\n" + duplicate
        self.path.write_text(original, encoding="utf-8")
        self.assertFalse(self.run_effects(self._posts_effect()).ok)
        self.assertEqual(self.path.read_text(encoding="utf-8"), original)

    def test_expected_refuses_intervening_relevant_edit_and_preserves_it(self):
        original = "## Posts\n\n" + self.POSTS_TABLE
        self.path.write_text(original, encoding="utf-8")
        effect = self._posts_effect()
        self.assertTrue(effect.needed())
        withdrawn = original.replace("approved", "withdrawn", 1)
        self.path.write_text(withdrawn, encoding="utf-8")
        self.assertFalse(self.run_effects(effect).ok)
        self.assertEqual(self.path.read_text(encoding="utf-8"), withdrawn)

    def test_expected_preserves_unrelated_intervening_edit(self):
        lines = ["# Piece", "", "## Posts", ""]
        table = self.POSTS_TABLE.replace("\n", "\r\n")
        original = "\r\n".join(lines) + "\r\n" + table
        self.path.write_bytes(original.encode())
        effect = self._posts_effect()
        edited = original.replace("# Piece", "# Piece, edited").replace(
            "scratch-discord | 2026-12-11 | approved | POM | —",
            "scratch-discord | 2026-12-11 | approved | POM | https://example.invalid/other")
        self.path.write_bytes(edited.encode())
        self.assertEqual(effect.apply(), "tasks.md")
        result = self.path.read_bytes().decode()
        self.assertIn("# Piece, edited", result)
        self.assertIn("https://example.invalid/other", result)
        self.assertIn("scratch-x | 2026-12-11 | posted | POM | "
                      "https://example.invalid/x", result)
        self.assertIn("\r\n", result)

    def test_section_ignores_fenced_headings_and_refuses_missing(self):
        fence = chr(96) * 3
        original = (f"{fence}md\n## Posts\n{fence}\n\n## Posts\n\n"
                    + self.POSTS_TABLE)
        self.path.write_text(original, encoding="utf-8")
        self.assertEqual(self._posts_effect().apply(), "tasks.md")
        self.path.write_text(original, encoding="utf-8")
        missing = self._posts_effect(section="Nope")
        self.assertFalse(self.run_effects(missing).ok)
        self.assertEqual(self.path.read_text(encoding="utf-8"), original)

    def test_compound_and_expected_factory_validation(self):
        original = self.path.read_bytes()
        attempts = [
            dict(key="A-1", compound_key=(("Route", "X"),)),
            dict(key=None),
            dict(key=None, compound_key=(("Route", "X"),), task_id=True),
            dict(key=None, compound_key=(("Route", "X"),), key_column="Route"),
            dict(key=None, compound_key=(("Route", "X"), ("Route", "Y"))),
            dict(key=None, compound_key=(("Missing", "X"),)),
            dict(key=None, compound_key=(("Route", ""),)),
            dict(key=None, compound_key=(("Route", "X"),),
                 expected={"Missing": "x"}),
        ]
        for kwargs in attempts:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                key = kwargs.pop("key")
                self.effects.update_table_row(
                    self.root, "tasks.md", HEADER, key, {"Progress": "[x]"}, **kwargs)
        with self.assertRaises(ValueError):
            self.effects.update_table_row(
                self.root, "tasks.md", HEADER, None, {"Route": "S"},
                compound_key=(("Route", "X"),))
        with self.assertRaises(ValueError):
            self.effects.update_table_row(
                self.root, "tasks.md", HEADER, "A-1", {"Route": "S"},
                section="  ", task_id=True)
        for bad_kwargs in (dict(match="any"), dict(match=""), dict(match=None),
                           dict(heading_level=0), dict(heading_level=7),
                           dict(heading_level=True), dict(heading_level="3")):
            with self.subTest(bad_kwargs=bad_kwargs), self.assertRaises(ValueError):
                self.effects.update_table_row(
                    self.root, "tasks.md", HEADER, "A-1", {"Route": "S"},
                    task_id=True, **bad_kwargs)
        self.assertEqual(self.path.read_bytes(), original)

    def test_multi_table_match_all_and_heading_level_3(self):
        phase1 = ("| Task / outcome | Route | Progress |\n"
                  "| --- | --- | --- |\n"
                  "| **P1-1** First | N | [ ] pending |\n")
        phase2 = ("| Task / outcome | Route | Progress |\n"
                  "| --- | --- | --- |\n"
                  "| **P2-1** Second | N | [ ] pending |\n")
        archive = ("| Task / outcome | Route | Progress |\n"
                   "| --- | --- | --- |\n"
                   "| **P2-1** Old copy | N | [x] archived |\n")
        doc = ("## Task index\n\n### Phase 1\n\n" + phase1
               + "\n### Phase 2\n\n" + phase2)
        self.path.write_text(doc, encoding="utf-8")

        # Default match="one" scopes several same-header tables by the key:
        # P2-1 lives only in Phase 2, so only Phase 2 changes.
        default_effect = self.effects.update_table_row(
            self.root, "tasks.md", HEADER, "P2-1",
            {"Progress": "[x] done"}, task_id=True)
        self.assertEqual(self.run_effects(default_effect).status, "applied")
        self.assertEqual(self.path.read_text(encoding="utf-8"), doc.replace(
            "| **P2-1** Second | N | [ ] pending |",
            "| **P2-1** Second | N | [x] done |"))
        self.path.write_text(doc, encoding="utf-8")

        # match="all" updates the unique row in Phase 2 and replays cleanly.
        all_effect = self.effects.update_table_row(
            self.root, "tasks.md", HEADER, "P2-1",
            {"Progress": "[x] done"}, task_id=True, match="all")
        self.assertEqual(all_effect.apply(), "tasks.md")
        expected = doc.replace(
            "| **P2-1** Second | N | [ ] pending |",
            "| **P2-1** Second | N | [x] done |")
        self.assertEqual(self.path.read_text(encoding="utf-8"), expected)
        self.assertFalse(all_effect.needed())
        self.assertIsNone(all_effect.apply())

        # tick_table_row supports match="all" too.
        tick = self.effects.tick_table_row(
            self.root, "tasks.md", HEADER, "P1-1", task_id=True, match="all")
        self.assertEqual(tick.apply(), "tasks.md")
        self.assertIn("| **P1-1** First | N | [x] pending |",
                      self.path.read_text(encoding="utf-8"))

        # section + match="all" isolates ## Task index from ## Archive,
        # while whole-document match="all" still refuses duplicate keys.
        with_archive = doc + "\n## Archive\n\n" + archive
        self.path.write_text(with_archive, encoding="utf-8")
        dup_effect = self.effects.update_table_row(
            self.root, "tasks.md", HEADER, "P2-1",
            {"Progress": "[x] done"}, task_id=True, match="all")
        self.assertFalse(self.run_effects(dup_effect).ok)
        self.assertEqual(self.path.read_text(encoding="utf-8"), with_archive)

        scoped_all = self.effects.update_table_row(
            self.root, "tasks.md", HEADER, "P2-1",
            {"Progress": "[x] done"}, task_id=True,
            section="Task index", match="all")
        self.assertEqual(scoped_all.apply(), "tasks.md")
        updated = self.path.read_text(encoding="utf-8")
        self.assertIn("| **P2-1** Second | N | [x] done |", updated)
        self.assertIn("| **P2-1** Old copy | N | [x] archived |", updated)

        # heading_level=3 scopes directly to ### Phase 2 even when ### Phase 1
        # shares the same key.
        same_key_doc = ("## Task index\n\n### Phase 1\n\n" + phase2
                        + "\n### Phase 2\n\n" + phase2)
        self.path.write_text(same_key_doc, encoding="utf-8")
        level3 = self.effects.update_table_row(
            self.root, "tasks.md", HEADER, "P2-1",
            {"Progress": "[x] phase2"}, task_id=True,
            section="Phase 2", heading_level=3)
        self.assertEqual(level3.apply(), "tasks.md")
        updated3 = self.path.read_text(encoding="utf-8")
        self.assertEqual(updated3.count("[x] phase2"), 1)
        self.assertGreater(updated3.index("[x] phase2"),
                           updated3.index("### Phase 2"))

    def test_identical_headers_scope_to_the_table_holding_the_task_row(self):
        # Five same-header tables split by phase headings: only Phase B holds
        # AG-B1, so the default match="one" resolves there instead of refusing.
        phase_a = ("| Task / outcome | Route | Progress |\n"
                   "| --- | --- | --- |\n"
                   "| **AG-A1** First | N | [ ] pending |\n")
        phase_b = ("| Task / outcome | Route | Progress |\n"
                   "| --- | --- | --- |\n"
                   "| **AG-B1** Second | N | [ ] pending |\n")
        doc = "## Task index\n\n### Phase A\n\n" + phase_a + "\n### Phase B\n\n" + phase_b
        self.path.write_text(doc, encoding="utf-8")
        effect = self.effects.update_table_row(
            self.root, "tasks.md", HEADER, "AG-B1", {"Progress": "[x] done"}, task_id=True)
        self.assertEqual(effect.apply(), "tasks.md")
        updated = self.path.read_text(encoding="utf-8")
        self.assertIn("| **AG-B1** Second | N | [x] done |", updated)
        self.assertEqual(updated.count("[x] done"), 1)
        self.assertIsNone(effect.apply())

        # A key genuinely present in two candidate tables still refuses with
        # zero writes, naming the key rather than only the headers.
        clashing = doc.replace("| **AG-A1** First | N | [ ] pending |",
                               "| **AG-B1** First | N | [ ] pending |")
        self.path.write_text(clashing, encoding="utf-8")
        clash = self.effects.update_table_row(
            self.root, "tasks.md", HEADER, "AG-B1", {"Progress": "[x] done"}, task_id=True)
        self.assertFalse(self.run_effects(clash).ok)
        self.assertEqual(self.path.read_text(encoding="utf-8"), clashing)

        # A key no candidate table holds is still refused, never appended.
        self.path.write_text(doc, encoding="utf-8")
        missing = self.effects.update_table_row(
            self.root, "tasks.md", HEADER, "AG-Z9", {"Progress": "[x] done"}, task_id=True)
        self.assertFalse(self.run_effects(missing).ok)
        self.assertEqual(self.path.read_text(encoding="utf-8"), doc)


class RestEffectsTests(unittest.TestCase):
    def setUp(self):
        from otto import effects
        self.effects = effects
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.state = self.root / "state.json"
        self.save({"issues": [], "comments": [], "calls": []})
        self.store_path = self.root / "shared-send.sqlite"
        env = patch.dict(os.environ, {"OTTO_BOARD_SEND_STORE": str(self.store_path),
                                      "OTTO_BOARD_POSTER": "fixture-poster",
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

    def run_effects(self, *effects, dry_run=False, guards=()):
        return run_transition(None, Transition("example", "Example", guards=guards,
                              effects=lambda workspace, args: effects), dry_run=dry_run)

    def post_count(self):
        return sum(args[0] == "POST" for args in self.load()["calls"])

    def test_issue_create_exact_marker_and_retry_skip_closed_issue(self):
        self.seed(issues=[{"body": MARK + "-different", "number": 1},
                          {"body": MARK, "number": 2, "pull_request": {}},
                          {"body": None, "number": 3}])
        effect = self.effects.create_issue(REPO, "Board", "multiline\nbody", MARK,
                                           labels=("board",))
        self.assertTrue(effect.needed())
        result = self.run_effects(effect)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.posted, ("https://github.com/example/scratch/issues/1003",))
        item = self.load()["issues"][-1]
        self.assertEqual(item["title"], "Board")
        self.assertEqual(item["labels"], [{"name": "board"}])
        posts = [c[2] for c in self.load()["calls"] if c[0] == "POST"]
        self.assertEqual(posts[0]["labels"], ["board"])
        self.assertEqual(item["body"], "multiline\nbody\n\n" + MARK)
        item["state"] = "closed"
        state = self.load()
        state["issues"][-1] = item
        self.save(state)
        fresh = self.effects.create_issue(REPO, "Board", "multiline\nbody", MARK,
                                          labels=("board",))
        self.assertEqual(self.run_effects(fresh).status, "no-op")
        self.assertIsNone(fresh.apply())
        self.assertEqual(fresh.confirmed_result()["number"], "1003")
        self.assertIn(["GET", ISSUES + "/1003", None], self.load()["calls"])
        self.assertEqual(self.post_count(), 1)
        before = list(self.load()["calls"])
        changed = self.effects.create_issue(REPO, "Board", "multiline\nbody", MARK)
        refusal = self.run_effects(changed)
        self.assertFalse(refusal.ok)
        self.assertIn("operation-collision", " ".join(refusal.errors))
        self.assertEqual(self.load()["calls"], before)
        self.assertEqual(self.post_count(), 1)

    def test_lost_issue_reply_reconciles_exact_native_issue_without_duplicate(self):
        self.seed(bad_post=True)
        effect = self.effects.create_issue(REPO, "Board", "body", MARK, labels=("board",))
        result = self.run_effects(effect)
        self.assertFalse(result.ok)
        self.assertEqual(result.posted, ())
        self.assertEqual(len(self.load()["issues"]), 1)
        fresh = self.effects.create_issue(REPO, "Board", "body", MARK, labels=("board",))
        self.assertEqual(self.run_effects(fresh).status, "no-op")
        self.assertEqual(fresh.confirmed_result()["number"], "1000")
        self.assertIn(["GET", ISSUES + "/1000", None], self.load()["calls"])
        self.assertEqual(self.post_count(), 1)

    def test_comment_pagination_and_exact_marker(self):
        old = [{"body": "old " + str(i)} for i in range(100)]
        self.seed(comments=old + [{"body": "prefix " + MARK}], bad_post=True)
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        first = self.run_effects(effect)
        self.assertFalse(first.ok)
        self.assertEqual(first.posted, ())
        self.assertEqual(self.post_count(), 1)
        fresh = self.effects.comment_issue(REPO, 7, "message", MARK)
        recovered = self.run_effects(fresh)
        self.assertTrue(recovered.ok, recovered.errors)
        self.assertEqual(recovered.status, "no-op")
        self.assertEqual(fresh.confirmed_result()["provider_id"], "1101")
        self.assertEqual(self.post_count(), 1)
        self.assertIn(["GET", COMMENTS + "?per_page=100&page=2", None],
                      self.load()["calls"])
        self.assertIn(["GET", ISSUES + "/comments/1101", None], self.load()["calls"])

    def test_comment_dry_run_and_repeat_no_duplicate_body_marker(self):
        body = MARK + "\n\n--method DELETE; $(echo never)"
        effect = self.effects.comment_issue(REPO, 7, body, MARK)
        dry = self.run_effects(effect, dry_run=True)
        self.assertEqual(dry.planned_posts, (effect.name,))
        self.assertEqual(self.post_count(), 0)
        self.assertFalse(self.store_path.exists())
        receipt = self.run_effects(effect)
        self.assertEqual(receipt.posted,
                         ("https://github.com/example/scratch/issues/7#issuecomment-1000",))
        self.assertEqual(self.load()["comments"][0]["body"], body)
        self.assertEqual(self.run_effects(self.effects.comment_issue(REPO, 7, body, MARK)).status,
                         "no-op")
        self.assertEqual(self.post_count(), 1)

    def test_guard_refusal_never_calls_gh(self):
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        guard = Guard("missing", lambda workspace, args: ["approval"])
        receipt = self.run_effects(effect, guards=(guard,))
        self.assertEqual(receipt.status, "refused")
        self.assertEqual(self.load()["calls"], [])

    def test_failed_or_malformed_get_never_posts_and_preflight_protects_files(self):
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        record = self.effects.record_from_template(self.root, "new.md", "new")
        for flags in ({"fail_get": True, "bad_get": False}, {"fail_get": False, "bad_get": True}):
            self.seed(**flags)
            receipt = self.run_effects(record, effect)
            self.assertFalse(receipt.ok)
            self.assertEqual(self.post_count(), 0)
            self.assertFalse((self.root / "new.md").exists())

    def test_apply_rechecks_shared_store_when_another_writer_posted(self):
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.assertTrue(effect.needed())
        # Separate factory/caller, same authoritative database.
        other = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.assertEqual(other.apply(), "https://github.com/example/scratch/issues/7#issuecomment-1000")
        self.assertIsNone(effect.apply())
        self.assertEqual(effect.confirmed_result(), other.confirmed_result())
        self.assertEqual(self.post_count(), 1)

    def test_unbound_marker_is_not_a_confirmation_even_with_native_identity(self):
        body = "different content\n\n" + MARK
        item = {"body": body, "id": 42, "user": {"login": "fixture-poster"},
                "html_url": "https://github.com/example/scratch/issues/7#issuecomment-42",
                "issue_url": "https://api.github.com/repos/example/scratch/issues/7"}
        self.seed(comments=[item])
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        refusal = self.run_effects(effect)
        self.assertFalse(refusal.ok)
        self.assertIsNone(effect.confirmed_result())
        with self.assertRaises(ValueError):
            effect.apply()
        self.assertEqual(self.post_count(), 0)

    def test_unconfirmed_post_not_reported_and_retry_checks_server(self):
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.seed(fail_post=True)
        receipt = self.run_effects(effect)
        self.assertFalse(receipt.ok)
        self.assertEqual(receipt.posted, ())
        self.assertEqual(self.load()["comments"], [])
        self.seed(fail_post=False)
        fresh = self.effects.comment_issue(REPO, 7, "message", MARK)
        receipt = self.run_effects(fresh)
        self.assertFalse(receipt.ok)
        self.assertIn("unknown", " ".join(receipt.errors))
        self.assertEqual(receipt.posted, ())
        self.assertEqual(self.load()["comments"], [])
        self.assertEqual(self.post_count(), 1)
        with self.assertRaisesRegex(ValueError, "unknown"):
            fresh.apply()
        self.assertEqual(self.post_count(), 1)

    def test_ack_requires_native_readback_and_exact_content(self):
        self.seed(bad_readback=True)
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        first = self.run_effects(effect)
        self.assertFalse(first.ok)
        self.assertEqual(first.posted, ())
        self.assertIsNone(effect.confirmed_result())
        self.assertEqual(self.post_count(), 1)
        self.assertIn(["GET", ISSUES + "/comments/1000", None], self.load()["calls"])
        fresh = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.assertFalse(self.run_effects(fresh).ok)
        self.assertEqual(self.post_count(), 1)
        self.seed(bad_readback=False)
        self.assertTrue(self.run_effects(fresh).ok)
        self.assertEqual(fresh.confirmed_result()["provider_id"], "1000")
        self.assertEqual(self.post_count(), 1)

    def test_same_operation_changed_content_or_target_refuses_before_network(self):
        first = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.assertTrue(self.run_effects(first).ok)
        before = list(self.load()["calls"])
        for candidate in (
            self.effects.comment_issue(REPO, 7, "changed", MARK),
            self.effects.comment_issue(REPO, 8, "message", MARK),
        ):
            result = self.run_effects(candidate)
            self.assertFalse(result.ok)
            self.assertIn("operation-collision", " ".join(result.errors))
        self.assertEqual(self.load()["calls"], before)
        self.assertEqual(self.post_count(), 1)

    def test_shared_store_is_required_and_independent_of_clone_cwd(self):
        before = Path.cwd()
        clone_a, clone_b = self.root / "clone-a", self.root / "clone-b"
        clone_a.mkdir()
        clone_b.mkdir()
        try:
            os.chdir(clone_a)
            self.assertTrue(self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK)).ok)
            os.chdir(clone_b)
            duplicate = self.effects.comment_issue(REPO, 7, "message", MARK)
            self.assertEqual(self.run_effects(duplicate).status, "no-op")
            self.assertEqual(duplicate.confirmed_result()["provider_id"], "1000")
            for bad_path in ("", "clone-local.sqlite"):
                with patch.dict(os.environ, {"OTTO_BOARD_SEND_STORE": bad_path}):
                    with self.assertRaisesRegex(ValueError, "absolute shared"):
                        self.effects.comment_issue(REPO, 7, "message", MARK)
            self.assertFalse((clone_a / "clone-local.sqlite").exists())
            self.assertFalse((clone_b / "clone-local.sqlite").exists())
        finally:
            os.chdir(before)
        self.assertEqual(self.post_count(), 1)

    def test_reconcile_without_attempt_never_creates_store_or_posts(self):
        effect = self.effects.comment_issue(REPO, 7, "message", MARK, reconcile=True)
        self.assertFalse(self.run_effects(effect).ok)
        with self.assertRaisesRegex(ValueError, "pending"):
            effect.apply()
        self.assertEqual(self.post_count(), 0)
        self.assertFalse(self.store_path.exists())

    def test_redirect_is_unknown_and_never_resends(self):
        self.seed(redirect_post=True)
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.assertFalse(self.run_effects(effect).ok)
        self.assertIsNone(effect.confirmed_result())
        self.assertEqual(self.post_count(), 1)
        self.assertEqual(self.run_effects(effect).status, "no-op")
        self.assertEqual(effect.confirmed_result()["provider_id"], "1000")
        self.assertEqual(self.post_count(), 1)

    def test_board_post_cli_uses_same_operation_and_checks_envelope(self):
        from contextlib import redirect_stdout, redirect_stderr
        from io import StringIO
        from otto.cli import main
        from otto.packs.boards.boards import BoardMessage, format_message

        message = BoardMessage(run="run-1", message_id="wf2-example", from_role="worker",
                               from_session="worker-session", to_role="manager",
                               to_session="manager-session", message_type="STATUS",
                               reply_to=None, body="checked message")
        self.seed(issues=[{"number": 7, "body": "board", "comments": 0,
                           "repository_url": "https://api.github.com/repos/" + REPO}])
        source = self.root / "message.txt"
        source.write_text(format_message(message), encoding="utf-8")
        command = ["--root", str(self.root), "board", "post", "--repo", REPO,
                   "--issue", "7", "--run", "run-1", "--actor", "worker",
                   "--actor-session", "worker-session", "--message-file", str(source), "--json"]
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(command), 0)
        self.assertTrue(json.loads(output.getvalue())["created"])
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(command + ["--reconcile"]), 0)
        self.assertFalse(json.loads(output.getvalue())["created"])
        same = self.effects.comment_issue(REPO, 7, format_message(message), MARK)
        self.assertEqual(self.run_effects(same).status, "no-op")
        before = list(self.load()["calls"])
        source.write_text(format_message(message).replace("run: run-1", "run: wrong"), encoding="utf-8")
        with redirect_stderr(StringIO()):
            self.assertEqual(main(command), 1)
        self.assertEqual(self.load()["calls"], before)
        self.assertEqual(self.post_count(), 1)

    def test_rejects_bad_repo_issue_and_marker_before_any_gh(self):
        for repo, number, marker in (("../bad", 7, MARK), (REPO, 0, MARK),
                                     (REPO, True, MARK), (REPO, 7, ""),
                                     (REPO, 7, "a\nb")):
            with self.subTest(repo=repo, number=number, marker=marker), self.assertRaises(ValueError):
                self.effects.comment_issue(repo, number, "message", marker)
        self.assertEqual(self.load()["calls"], [])


class RestInstallationTokenTests(unittest.TestCase):
    """A raw GitHub App installation token (``ghs_``) cannot read ``/user``.

    ``board_credentials`` must then prove read access to the exact target
    repository instead — never fall through on a matched login — while poster
    identity stays fail-closed on the posted item's author.
    """

    POSTER = "astrid-worker-c954b8f9[bot]"

    def setUp(self):
        from otto import effects
        self.effects = effects
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.state = self.root / "state.json"
        self.save({"issues": [], "comments": [], "calls": []})
        self.store_path = self.root / "shared-send.sqlite"
        env = patch.dict(os.environ, {"OTTO_BOARD_SEND_STORE": str(self.store_path),
                                      "OTTO_BOARD_POSTER": self.POSTER,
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

    def reset(self):
        self.store_path.unlink(missing_ok=True)
        self.save({"issues": [], "comments": [], "calls": []})

    def run_effects(self, *effects):
        return run_transition(None, Transition("example", "Example",
                              effects=lambda workspace, args: effects))

    def post_count(self):
        return sum(args[0] == "POST" for args in self.load()["calls"])

    def test_installation_token_proves_repository_then_posts_reads_back_and_replays(self):
        self.seed(user_status=403, author_login=self.POSTER)
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.assertTrue(effect.needed())
        paths = [call[1] for call in self.load()["calls"]]
        self.assertIn("/user", paths)
        self.assertIn("/repos/" + REPO, paths)
        receipt = self.run_effects(effect)
        self.assertTrue(receipt.ok, receipt.errors)
        self.assertEqual(receipt.posted,
                         ("https://github.com/example/scratch/issues/7#issuecomment-1000",))
        self.assertEqual(effect.confirmed_result()["provider_id"], "1000")
        self.assertEqual(self.post_count(), 1)
        replay = self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK))
        self.assertEqual(replay.status, "no-op")
        self.assertEqual(self.post_count(), 1)

    def test_user_login_mismatch_never_falls_through_to_the_repository(self):
        self.seed(user_status=200, user_body={"login": "someone-else"})
        receipt = self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK))
        self.assertFalse(receipt.ok)
        self.assertIn("credentials", " ".join(receipt.errors))
        self.assertNotIn("/repos/" + REPO, [call[1] for call in self.load()["calls"]])
        self.assertEqual(self.post_count(), 0)

    def test_unauthorized_or_wrong_repository_still_refuses_credentials(self):
        for values in ({"user_status": 401}, {"user_status": 403, "repo_status": 503},
                       {"user_status": 403, "repo_full_name": "someone/else"}):
            with self.subTest(values=values):
                self.reset()
                self.seed(user_status=200, repo_status=200, repo_full_name=REPO)
                self.seed(**values)
                receipt = self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK))
                self.assertFalse(receipt.ok)
                self.assertIn("credentials", " ".join(receipt.errors))
                self.assertEqual(self.post_count(), 0)

    def test_posted_author_mismatch_refuses_confirmation_at_the_transport(self):
        from types import SimpleNamespace
        from otto.send import Credentials, Destination, SendError

        posted = {"id": 1000, "body": "message", "user": {"login": "astrid-worker[bot]"},
                  "html_url": f"https://github.com/{REPO}/issues/7#issuecomment-1000",
                  "issue_url": f"https://api.github.com/repos/{REPO}/issues/7"}
        transport = self.effects._BoardTransport(REPO, COMMENTS, {"body": "message"}, MARK, issues=False)
        spec = SimpleNamespace(operation_id="op", binding_digest="digest",
                               destination=Destination("github", COMMENTS, self.POSTER, self.POSTER))
        with patch.object(self.effects, "github_api", lambda *args, **kwargs: posted):
            with self.assertRaisesRegex(SendError, "^confirmation"):
                transport.send(spec, "attempt", b"{}", Credentials(spec.destination),
                               follow_redirects=False)

    def test_installation_token_author_mismatch_never_confirms_the_effect(self):
        for author in ("astrid-worker[bot]", "fixture-poster"):
            with self.subTest(author=author):
                self.reset()
                self.seed(user_status=403, author_login=author)
                receipt = self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK))
                self.assertFalse(receipt.ok)
                self.assertEqual(receipt.posted, ())
                self.assertIn("unknown", " ".join(receipt.errors))
                self.assertEqual(self.post_count(), 1)

    def test_poster_login_accepts_only_the_canonical_bot_suffix(self):
        path = self.store_path.resolve()
        for poster in ("fixture-poster", "foo-bar", "a1", self.POSTER):
            with self.subTest(poster=poster), patch.dict(os.environ, {"OTTO_BOARD_POSTER": poster}):
                self.assertEqual(self.effects.board_binding(), (path, poster.lower()))
        for poster in ("[bot]", "foo[other]", "foo[bot]bar", "foo[]", "foo[bot", "foo bar", ""):
            with self.subTest(poster=poster), patch.dict(os.environ, {"OTTO_BOARD_POSTER": poster}):
                with self.assertRaises(ValueError):
                    self.effects.board_binding()


class FakeGhResult:
    """The attributes the gh subprocess seam reads; nothing else crosses it."""

    def __init__(self, returncode, stdout=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = ""


class FakeGh:
    """A broker-backed gh: no raw token, GET-only api, `gh issue ...` writes."""

    def __init__(self, test):
        self.test = test
        self.logged_in = True
        self.missing = False
        self.refuse_after_write = False
        self.author = "fixture-poster"

    def __call__(self, command, **options):
        self.test.assertEqual(command[0], "gh")
        self.test.assertEqual(options.get("encoding"), "utf-8")
        self.test.assertEqual(options.get("timeout"), 60)
        if self.missing:
            raise OSError("gh is not installed")
        state = self.test.load()
        state["calls"].append(list(command))
        self.test.save(state)
        if not self.logged_in:
            return FakeGhResult(4)
        if command[1] == "api":
            return self.api(command)
        return self.issue(command)

    def api(self, command):
        test = self.test
        test.assertEqual(command[2:4], ["--hostname", "github.com"])
        flags = command[5:]
        test.assertIn(flags, ([], ["--paginate"], ["--paginate", "--jq", "."]))
        path, _, query = command[4].partition("?")
        query = dict(pair.split("=", 1) for pair in query.split("&") if pair)
        state = test.load()
        if path == "/repos/" + REPO:
            return FakeGhResult(0, json.dumps({"full_name": REPO}))
        if path in (ISSUES, COMMENTS):
            items = state["issues" if path == ISSUES else "comments"]
            if not flags:
                return self.page(items, query)
            # With captured stdout, plain gh joins REST arrays into one list.
            if flags == ["--paginate"]:
                return FakeGhResult(0, json.dumps(items))
            return self.all_pages(items, query)
        if path.startswith(ISSUES + "/comments/") and path.rsplit("/", 1)[-1].isdigit():
            comment_id = int(path.rsplit("/", 1)[-1])
            for item in state["comments"]:
                if item["id"] == comment_id:
                    return FakeGhResult(0, json.dumps(item))
            return FakeGhResult(1, "")
        if path.startswith(ISSUES + "/") and path.rsplit("/", 1)[-1].isdigit():
            number = int(path.rsplit("/", 1)[-1])
            for item in state["issues"]:
                if item["number"] == number:
                    return FakeGhResult(0, json.dumps(item))
        test.fail("gh api must not read " + command[4])

    @staticmethod
    def page(items, query):
        per, number = int(query.get("per_page", "30")), int(query.get("page", "1"))
        return FakeGhResult(0, json.dumps(items[per * (number - 1):per * number]))

    @staticmethod
    def all_pages(items, query):
        per = int(query.get("per_page", "30"))
        if not items:
            return FakeGhResult(0, "[]")
        chunks = [json.dumps(items[i:i + per]) for i in range(0, len(items), per)]
        return FakeGhResult(0, "\n".join(chunks))

    def issue(self, command):
        test = self.test
        verb = command[2]
        test.assertEqual(command[command.index("--repo") + 1], REPO)
        text = Path(command[command.index("--body-file") + 1]).read_text(encoding="utf-8")
        state = test.load()
        if verb == "comment":
            number = int(command[3])
            test.assertTrue(any(item["number"] == number for item in state["issues"]))
            native = 5000 + len(state["comments"])
            item = {"id": native, "body": text, "user": {"login": self.author},
                    "html_url": f"https://github.com/{REPO}/issues/{number}#issuecomment-{native}",
                    "issue_url": f"https://api.github.com/repos/{REPO}/issues/{number}"}
            state["comments"].append(item)
            test.save(state)
            return FakeGhResult(4 if self.refuse_after_write else 0, item["html_url"] + "\n")
        if verb == "create":
            number = 900 + len(state["issues"])
            item = {"number": number, "id": 10000 + number,
                    "title": command[command.index("--title") + 1], "body": text,
                    "labels": [{"name": command[index + 1]} for index, arg in enumerate(command)
                               if arg == "--label"],
                    "user": {"login": self.author},
                    "html_url": f"https://github.com/{REPO}/issues/{number}",
                    "repository_url": f"https://api.github.com/repos/{REPO}"}
            state["issues"].append(item)
            test.save(state)
            return FakeGhResult(4 if self.refuse_after_write else 0, item["html_url"] + "\n")
        if verb == "edit":
            number = int(command[3])
            for item in state["issues"]:
                if item["number"] == number:
                    item["body"] = text
            test.save(state)
            return FakeGhResult(0)
        test.fail("unexpected gh issue verb: " + verb)


class GhCliTransportTests(unittest.TestCase):
    """Board sends through a broker gh on a host that holds no raw token."""

    def setUp(self):
        from otto import effects
        self.effects = effects
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.state = self.root / "provider.json"
        self.save({"issues": [], "comments": [], "calls": []})
        self.store_path = self.root / "shared-send.sqlite"
        env = patch.dict(os.environ, {"OTTO_BOARD_SEND_STORE": str(self.store_path),
                                      "OTTO_BOARD_POSTER": "fixture-poster",
                                      "OTTO_BOARD_TRANSPORT": "gh"})
        env.start()
        self.addCleanup(env.stop)
        for name in ("GH_TOKEN", "GITHUB_TOKEN"):
            os.environ.pop(name, None)
        self.gh = FakeGh(self)
        runner = patch.object(effects.subprocess, "run", new=self.gh)
        runner.start()
        self.addCleanup(runner.stop)

    def load(self):
        return json.loads(self.state.read_text())

    def save(self, data):
        self.state.write_text(json.dumps(data))

    def seed(self, **values):
        self.save(dict(self.load(), **values))

    def board_issue(self, number=7, body="board"):
        self.seed(issues=[{"number": number, "id": 10000 + number, "title": "Board",
                           "body": body, "labels": [], "comments": 0,
                           "user": {"login": "fixture-poster"},
                           "html_url": f"https://github.com/{REPO}/issues/{number}",
                           "repository_url": "https://api.github.com/repos/" + REPO}])

    def run_effects(self, *effects, dry_run=False):
        return run_transition(None, Transition("example", "Example",
                              effects=lambda workspace, args: effects), dry_run=dry_run)

    def api_paths(self):
        return [call[4] for call in self.load()["calls"] if call[1] == "api"]

    def routed_post(self, identity="routed-1", board="logical-1"):
        # `otto transition task-release`/`task-claim` post through
        # boards.post_message -> the logical board router, not comment_issue.
        body = "Act\n\nmessage_id: " + identity
        return self.effects.logical_board_comment(REPO, 7, body, "message_id: " + identity,
                                                 run="run-1", logical_board=board)

    def test_lead_broker_receipt_requires_verified_readback_and_replay(self):
        from otto.engine import board_sender
        from otto.send import SQLiteStore
        self.board_issue()
        self.gh.author = "worker[bot]"
        SQLiteStore(self.store_path).initialize()
        ordinary = self.gh.issue

        def broker(command):
            result = ordinary(command)
            item = self.load()["comments"][-1]
            return FakeGhResult(result.returncode, json.dumps({
                "ok": True, "operation": "post_board_comment", "repo": REPO,
                "issue_number": 7, "comment_id": item["id"], "comment_url": item["html_url"]}))

        self.gh.issue = broker
        with patch.dict(os.environ, {"HOME": str(self.root)}, clear=True):
            board_sender.provision("lead", "host", REPO, self.store_path, self.gh.author)
            for _ in range(2):
                with board_sender.assignment("lead", "host"):
                    receipt = self.run_effects(self.routed_post())
                    self.assertTrue(receipt.ok, receipt.errors)
            self.assertIn(ISSUES + "/comments/5000", self.api_paths())
            self.assertEqual(len(self.load()["comments"]), 1)
            self.gh.author = "other[bot]"
            with board_sender.assignment("lead", "host"):
                self.assertFalse(self.run_effects(self.routed_post("different")).ok)
                self.assertFalse(self.run_effects(self.routed_post("different")).ok)
            self.assertEqual(len(self.load()["comments"]), 2)

    def test_refuse_misaddressed_broker_receipts(self):
        url = f"https://github.com/{REPO}/issues/7#issuecomment-99"
        receipt = dict(ok=True, operation="post_board_comment", repo=REPO, issue_number=7,
                       comment_id=99, comment_url=url)
        for key, value in [("ok", False), ("repo", "other/repo"), ("issue_number", 9),
                           ("operation", "comment_pr"), ("comment_id", 8), ("comment_url", url + "1")]:
            with self.subTest(key=key):
                self.assertEqual(self.effects._comment_receipt(
                    json.dumps({**receipt, key: value}), REPO, "7"), "")

    def test_fresh_logical_board_post_inspects_and_posts_through_gh(self):
        self.board_issue()
        effect = self.routed_post()
        self.assertTrue(effect.needed())
        self.assertTrue(all("-X" not in call for call in self.load()["calls"]))
        self.assertNotIn("/user", self.api_paths())
        receipt = self.run_effects(effect)
        self.assertTrue(receipt.ok, receipt.errors)
        self.assertEqual(len(self.load()["comments"]), 1)
        self.assertEqual(self.load()["comments"][0]["body"], "Act\n\nmessage_id: routed-1")
        self.assertEqual(effect.confirmed_result()["provider_id"], "5000")
        self.assertEqual(receipt.posted,
                         ("https://github.com/example/scratch/issues/7#issuecomment-5000",))

    def test_routed_post_replay_stays_a_no_op_on_the_gh_transport(self):
        self.board_issue()
        self.assertTrue(self.run_effects(self.routed_post()).ok)
        replay = self.run_effects(self.routed_post())
        self.assertEqual(replay.status, "no-op")
        self.assertEqual(len(self.load()["comments"]), 1)

    def test_logical_board_post_refuses_run_disagreeing_with_root_issue_header(self):
        header_body = (
            "run: r18-steerable-motion\n"
            "message_id: root-board-5174\n"
            "from: release-18-lead\n"
            "to: all\n"
            "type: STATUS\n\n"
            "Canonical board root.\n"
        )
        self.board_issue(body=header_body)
        wrong = self.effects.logical_board_comment(
            REPO, 7, "ad-hoc note", "message_id: wrong-run-1",
            run="r19-steerable-motion")
        receipt = self.run_effects(wrong)
        self.assertFalse(receipt.ok)
        self.assertIn("declares run 'r18-steerable-motion'", " ".join(receipt.errors))
        self.assertEqual(self.load()["comments"], [])
        store = self.effects._BoardRoutingStore(self.store_path)
        self.assertIsNone(store.metadata("root", f"{REPO}#7"))

        canonical = self.effects.logical_board_comment(
            REPO, 7, "canonical claim", "message_id: right-run-1",
            run="r18-steerable-motion")
        ok = self.run_effects(canonical)
        self.assertTrue(ok.ok, ok.errors)
        self.assertEqual(store.metadata("root", f"{REPO}#7")["run"], "r18-steerable-motion")

    def test_repair_board_root_run_reconciles_conflicting_root_and_preserves_history(self):
        header_body = (
            "run: r18-steerable-motion\n"
            "message_id: root-board-5174\n"
            "from: release-18-lead\n"
            "to: all\n"
            "type: STATUS\n\n"
            "Canonical board root.\n"
        )
        self.board_issue(body=header_body)
        store = self.effects._BoardRoutingStore(self.store_path)
        prior_msg = {"board": "issue-7", "digest": "abc", "issue": 7,
                     "poster": "fixture-poster", "root": f"{REPO}#7",
                     "run": "r19-steerable-motion"}
        prior_seg = {"floor": 107, "link": None, "root": f"{REPO}#7"}
        store.publish(
            ("root", f"{REPO}#7", {"board": "issue-7", "poster": "fixture-poster",
                                   "run": "r19-steerable-motion"}),
            ("segment", f"{REPO}#7", prior_seg),
            ("message", "message_id: prior-ad-hoc", prior_msg),
        )
        # Before repair, canonical r18 write fails with operation-collision.
        blocked = self.run_effects(self.effects.logical_board_comment(
            REPO, 7, "claim HP-9", "message_id: claim-hp9", run="r18-steerable-motion"))
        self.assertFalse(blocked.ok)
        self.assertIn("operation-collision", " ".join(blocked.errors))

        # Dry-run reports the exact repair without modifying SQLite.
        preview = self.effects.repair_board_root_run(REPO, 7, dry_run=True)
        self.assertEqual(preview["status"], "would-repair")
        self.assertFalse(preview["changed"])
        self.assertEqual(store.metadata("root", f"{REPO}#7")["run"], "r19-steerable-motion")

        # Real repair reconciles ONLY root['run'], preserving segment & message rows.
        repaired = self.effects.repair_board_root_run(REPO, 7, run="r18-steerable-motion")
        self.assertEqual(repaired["status"], "repaired")
        self.assertTrue(repaired["changed"])
        self.assertEqual(store.metadata("root", f"{REPO}#7")["run"], "r18-steerable-motion")
        self.assertEqual(store.metadata("segment", f"{REPO}#7"), prior_seg)
        self.assertEqual(store.metadata("message", "message_id: prior-ad-hoc"), prior_msg)

        # Idempotent re-run via CLI is a clean no-op, and canonical claim now succeeds.
        import io
        from contextlib import redirect_stdout
        from otto.cli import main as otto_main

        out = io.StringIO()
        with redirect_stdout(out):
            rc = otto_main(["board", "repair-root", "--repo", REPO, "--issue", "7", "--json"])
        self.assertEqual(rc, 0)
        again = json.loads(out.getvalue())
        self.assertEqual(again["status"], "ok")
        self.assertFalse(again["changed"])
        unblocked = self.run_effects(self.effects.logical_board_comment(
            REPO, 7, "claim HP-9", "message_id: claim-hp9", run="r18-steerable-motion"))
        self.assertTrue(unblocked.ok, unblocked.errors)

    def test_repair_board_root_run_refuses_linked_continuation_or_wrong_expected_run(self):
        header_body = (
            "run: r18-steerable-motion\n"
            "message_id: root-board-5174\n"
            "from: release-18-lead\n"
            "to: all\n"
            "type: STATUS\n\n"
            "Canonical board root.\n"
        )
        self.board_issue(body=header_body)
        store = self.effects._BoardRoutingStore(self.store_path)
        store.publish(
            ("root", f"{REPO}#7", {"board": "issue-7", "poster": "fixture-poster",
                                   "run": "r19-steerable-motion"}),
            ("segment", f"{REPO}#7", {"floor": 999, "link": {"state": "linked", "successor": 8,
                                                             "receipt": {"kind": "verified-existing-chain"}},
                                      "root": f"{REPO}#7"}),
        )
        with self.assertRaisesRegex(ValueError, "disagrees with board root"):
            self.effects.repair_board_root_run(REPO, 7, run="r19-steerable-motion")
        with self.assertRaisesRegex(ValueError, "continuation link"):
            self.effects.repair_board_root_run(REPO, 7)

    def test_repair_board_root_run_reconciles_headerless_and_multi_run_roots(self):
        # A headerless root names no run of its own, so the stored row's run is
        # the one repair proves: nothing to change, and the root still reads.
        self.board_issue()  # body "board" has no run: header
        store = self.effects._BoardRoutingStore(self.store_path)
        prior_seg = {"floor": 107, "link": None, "root": f"{REPO}#7"}
        store.publish(
            ("root", f"{REPO}#7", {"board": "issue-7", "poster": "fixture-poster",
                                   "run": "r19-steerable-motion"}),
            ("segment", f"{REPO}#7", prior_seg),
        )
        reconcilable = self.effects.repair_board_root_run(REPO, 7)
        self.assertEqual(reconcilable["status"], "ok")
        self.assertFalse(reconcilable["changed"])
        self.assertEqual(reconcilable["declared_run"], "r19-steerable-motion")

        # An explicit --run is never refused on a headerless root; it is the run
        # the repair writes, previewed first and then landed with history intact.
        preview = self.effects.repair_board_root_run(REPO, 7, run="r18-steerable-motion", dry_run=True)
        self.assertEqual(preview["status"], "would-repair")
        self.assertEqual(preview["after"]["run"], "r18-steerable-motion")
        self.assertEqual(store.metadata("root", f"{REPO}#7")["run"], "r19-steerable-motion")
        repaired = self.effects.repair_board_root_run(REPO, 7, run="r18-steerable-motion")
        self.assertEqual(repaired["status"], "repaired")
        self.assertTrue(repaired["changed"])
        self.assertEqual(store.metadata("root", f"{REPO}#7")["run"], "r18-steerable-motion")
        self.assertEqual(store.metadata("segment", f"{REPO}#7"), prior_seg)

        # A multi-run root (two run: headers) still reconciles from the stored
        # row when it names one of them, and an explicit --run picks the other.
        multi = (
            "run: r19-steerable-motion\n"
            "run: r18-steerable-motion\n"
            "message_id: root-board-4076\n"
            "from: release-19-lead\n"
            "to: all\n"
            "type: STATUS\n\n"
            "Multi-run board root.\n"
        )
        self.board_issue(body=multi)
        store.publish(("root", f"{REPO}#7", {"board": "issue-7", "poster": "fixture-poster",
                                             "run": "r18-steerable-motion"}))
        ok = self.effects.repair_board_root_run(REPO, 7)
        self.assertEqual(ok["status"], "ok")
        self.assertFalse(ok["changed"])
        self.assertEqual(ok["declared_run"], "r18-steerable-motion")
        picked = self.effects.repair_board_root_run(REPO, 7, run="r19-steerable-motion")
        self.assertEqual(picked["status"], "repaired")
        self.assertEqual(store.metadata("root", f"{REPO}#7")["run"], "r19-steerable-motion")

        # A genuine conflict still refuses: a run the header does not declare is
        # refused, and a multi-run root whose stored row names none of its runs
        # names nothing it can prove.
        with self.assertRaisesRegex(ValueError, "disagrees with board root"):
            self.effects.repair_board_root_run(REPO, 7, run="r20-steerable-motion")
        store.publish(("root", f"{REPO}#7", {"board": "issue-7", "poster": "fixture-poster",
                                             "run": "r20-steerable-motion"}))
        with self.assertRaisesRegex(ValueError, "declares several runs"):
            self.effects.repair_board_root_run(REPO, 7)
        self.assertEqual(store.metadata("root", f"{REPO}#7")["run"], "r20-steerable-motion")

    def test_repair_board_root_run_explicit_poster_canonicalises_in_place(self):
        import io
        from contextlib import redirect_stdout
        from otto.cli import main as otto_main

        self.board_issue()  # headerless root
        store = self.effects._BoardRoutingStore(self.store_path)
        store.publish(("root", f"{REPO}#7", {"board": "issue-7",
                                             "poster": "astrid-worker-c954b8f9",
                                             "run": "r19-steerable-motion"}))
        out = io.StringIO()
        with redirect_stdout(out):
            rc = otto_main(["board", "repair-root", "--repo", REPO, "--issue", "7",
                            "--run", "r19-steerable-motion",
                            "--poster", "astrid-worker-c954b8f9[bot]", "--json"])
        self.assertEqual(rc, 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result["status"], "repaired")
        self.assertTrue(result["changed"])
        self.assertEqual(store.metadata("root", f"{REPO}#7")["run"], "r19-steerable-motion")
        self.assertEqual(store.metadata("root", f"{REPO}#7")["poster"], "astrid-worker-c954b8f9[bot]")
        # A poster that does not canonicalise the stored one is still refused.
        store.publish(("root", f"{REPO}#7", {"board": "issue-7",
                                             "poster": "astrid-worker-c954b8f9[bot]",
                                             "run": "r19-steerable-motion"}))
        with self.assertRaisesRegex(self.effects.SendError, "operation-collision"):
            self.effects.repair_board_root_run(REPO, 7, run="r19-steerable-motion",
                                               poster="other-worker[bot]")

    def test_repair_board_root_run_canonicalises_bare_app_poster_to_bot(self):
        header_body = (
            "run: release-19\n"
            "message_id: root-board-5140\n"
            "from: release-19-lead\n"
            "to: all\n"
            "type: STATUS\n\n"
            "Canonical board root.\n"
        )
        self.board_issue(body=header_body)
        store = self.effects._BoardRoutingStore(self.store_path)
        prior_seg = {"floor": 861, "link": None, "root": f"{REPO}#7"}
        store.publish(
            ("root", f"{REPO}#7", {"board": "issue-7", "poster": "astrid-worker-c954b8f9",
                                   "run": "r19-steerable-motion"}),
            ("segment", f"{REPO}#7", prior_seg),
        )
        # Canonical [bot] poster dry-run previews both run and poster repair without mutating SQLite.
        os.environ["OTTO_BOARD_POSTER"] = "astrid-worker-c954b8f9[bot]"
        preview = self.effects.repair_board_root_run(REPO, 7, run="release-19", dry_run=True)
        self.assertEqual(preview["status"], "would-repair")
        self.assertFalse(preview["changed"])
        self.assertEqual(preview["before"]["poster"], "astrid-worker-c954b8f9")
        self.assertEqual(preview["after"]["poster"], "astrid-worker-c954b8f9[bot]")
        self.assertEqual(preview["after"]["run"], "release-19")
        self.assertEqual(store.metadata("root", f"{REPO}#7")["poster"], "astrid-worker-c954b8f9")

        # Live repair updates root run + poster and preserves segment intact; second dry-run is ok.
        repaired = self.effects.repair_board_root_run(REPO, 7, run="release-19")
        self.assertEqual(repaired["status"], "repaired")
        self.assertTrue(repaired["changed"])
        self.assertEqual(store.metadata("root", f"{REPO}#7")["poster"], "astrid-worker-c954b8f9[bot]")
        self.assertEqual(store.metadata("root", f"{REPO}#7")["run"], "release-19")
        self.assertEqual(store.metadata("segment", f"{REPO}#7"), prior_seg)
        second = self.effects.repair_board_root_run(REPO, 7, run="release-19", dry_run=True)
        self.assertEqual(second["status"], "ok")
        self.assertFalse(second["changed"])

        # Poster-only bare -> [bot] canonicalisation (when run already matches) also repairs cleanly.
        store.publish(("root", f"{REPO}#7", {"board": "issue-7", "poster": "astrid-worker-c954b8f9",
                                             "run": "release-19"}))
        poster_only = self.effects.repair_board_root_run(REPO, 7, run="release-19")
        self.assertEqual(poster_only["status"], "repaired")
        self.assertEqual(store.metadata("root", f"{REPO}#7")["poster"], "astrid-worker-c954b8f9[bot]")

        # Fail closed: [bot] -> bare downgrade and foreign posters still raise operation-collision.
        os.environ["OTTO_BOARD_POSTER"] = "astrid-worker-c954b8f9"
        with self.assertRaisesRegex(self.effects.SendError, "operation-collision"):
            self.effects.repair_board_root_run(REPO, 7, run="release-19")
        os.environ["OTTO_BOARD_POSTER"] = "other-worker[bot]"
        with self.assertRaisesRegex(self.effects.SendError, "operation-collision"):
            self.effects.repair_board_root_run(REPO, 7, run="release-19")

    def test_routed_post_canonicalises_bare_root_poster_to_bot(self):
        # An existing root row pins the bare app slug (e.g. persisted before the
        # host moved to the canonical OTTO_BOARD_POSTER), so the router must
        # accept and canonicalise it in place instead of refusing opaquely.
        self.board_issue()
        self.gh.author = "astrid-worker-c954b8f9[bot]"
        store = self.effects._BoardRoutingStore(self.store_path)
        prior_seg = {"floor": 107, "link": None, "root": f"{REPO}#7"}
        store.publish(
            ("root", f"{REPO}#7", {"board": "issue-7", "poster": "astrid-worker-c954b8f9",
                                   "run": "run-1"}),
            ("segment", f"{REPO}#7", prior_seg),
        )
        os.environ["OTTO_BOARD_POSTER"] = "astrid-worker-c954b8f9[bot]"
        receipt = self.run_effects(self.effects.logical_board_comment(
            REPO, 7, "canonical claim", "message_id: canonical-bare-1", run="run-1"))
        self.assertTrue(receipt.ok, receipt.errors)
        self.assertEqual(store.metadata("root", f"{REPO}#7")["poster"],
                         "astrid-worker-c954b8f9[bot]")

        # A genuinely foreign stored poster is still refused, naming its code.
        store.publish(("root", f"{REPO}#7", {"board": "issue-7", "poster": "other-worker",
                                             "run": "run-1"}))
        refused = self.run_effects(self.effects.logical_board_comment(
            REPO, 7, "foreign claim", "message_id: foreign-poster-1", run="run-1"))
        self.assertFalse(refused.ok)
        self.assertIn("poster-mismatch", " ".join(refused.errors))

    def test_repair_board_root_unblocks_attempted_bare_poster_reconcile(self):
        from otto.send import Confirmation, Destination, SQLiteStore, SendSpec, content_digest

        header_body = (
            "run: r19-open-h3\n"
            "message_id: root-board-5678\n"
            "from: open-h3-orchestrator\n"
            "to: all\n"
            "type: STATUS\n\n"
            "Canonical board root.\n"
        )
        self.board_issue(body=header_body)
        # Simulate a GitHub App host that posted with bare OTTO_BOARD_POSTER:
        # GitHub authored the comment as `<slug>[bot]`, so post failed readback
        # with the explicit poster-mismatch diagnostic leaving root, message, and
        # sends (state='attempted') bound to the bare slug.
        body = "run: r19-open-h3\nmessage_id: openh3-orch-status-1\n\nStatus body.\n"
        marker = "message_id: openh3-orch-status-1"
        self.gh.author = "astrid-worker-c954b8f9[bot]"
        os.environ["OTTO_BOARD_POSTER"] = "astrid-worker-c954b8f9"
        effect = self.effects.logical_board_comment(
            REPO, 7, body, marker, run="r19-open-h3", logical_board="issue-7"
        )
        effect.needed()
        with self.assertRaisesRegex(self.effects.SendError, "poster-mismatch"):
            effect.apply()
        self.assertEqual(len(self.load()["comments"]), 1)

        # Also insert an unrelated confirmed row and a foreign-poster attempted row
        # on the same endpoint to prove repair-root never touches either.
        store = SQLiteStore(self.store_path)
        confirmed_op = "message_id: already-confirmed-1"
        confirmed_spec = SendSpec(
            confirmed_op, REPO, confirmed_op,
            Destination("github", COMMENTS, "astrid-worker-c954b8f9", "astrid-worker-c954b8f9"),
            content_digest(b"confirmed"), confirmed_op,
        )
        self.assertTrue(store.claim(confirmed_spec, "att-conf"))
        store.attempt(confirmed_spec, "att-conf")
        store.confirm(
            confirmed_spec, "att-conf",
            Confirmation(confirmed_op, confirmed_spec.binding_digest, "att-conf",
                         "999", f"https://github.com/{REPO}/issues/7#issuecomment-999"),
            "provider-lookup",
        )
        foreign_op = "message_id: foreign-attempted-1"
        foreign_spec = SendSpec(
            foreign_op, REPO, foreign_op,
            Destination("github", COMMENTS, "other-worker", "other-worker"),
            content_digest(b"foreign"), foreign_op,
        )
        self.assertTrue(store.claim(foreign_spec, "att-foreign"))
        store.attempt(foreign_spec, "att-foreign")

        # Switching to canonical [bot] poster without repair hits operation-collision on --reconcile.
        os.environ["OTTO_BOARD_POSTER"] = "astrid-worker-c954b8f9[bot]"
        reconcile_before = self.effects.logical_board_comment(
            REPO, 7, body, marker, run="r19-open-h3", logical_board="issue-7", reconcile=True
        )
        with self.assertRaisesRegex(self.effects.SendError, "operation-collision"):
            reconcile_before.needed()

        # Dry-run previews root + 1 message + 1 unconfirmed send without mutating SQLite.
        preview = self.effects.repair_board_root_run(REPO, 7, run="r19-open-h3", dry_run=True)
        self.assertEqual(preview["status"], "would-repair")
        self.assertFalse(preview["changed"])
        self.assertEqual(preview["canonicalised_messages"], 1)
        self.assertEqual(preview["canonicalised_sends"], 1)
        self.assertEqual(store.read(marker).spec.destination.poster, "astrid-worker-c954b8f9")

        # Live repair canonicalises root, message, and attempted send while preserving state='attempted'.
        repaired = self.effects.repair_board_root_run(REPO, 7, run="r19-open-h3")
        self.assertEqual(repaired["status"], "repaired")
        self.assertTrue(repaired["changed"])
        self.assertEqual(repaired["canonicalised_messages"], 1)
        self.assertEqual(repaired["canonicalised_sends"], 1)
        repaired_row = store.read(marker)
        self.assertEqual(repaired_row.state, "attempted")
        self.assertEqual(repaired_row.spec.destination.poster, "astrid-worker-c954b8f9[bot]")
        self.assertEqual(repaired_row.spec.destination.account, "astrid-worker-c954b8f9[bot]")
        # Confirmed and foreign rows remain untouched.
        self.assertEqual(store.read(confirmed_op).spec.destination.poster, "astrid-worker-c954b8f9")
        self.assertEqual(store.read(foreign_op).spec.destination.poster, "other-worker")

        # Now --reconcile confirms the already-landed GitHub comment with zero duplicate post!
        reconcile_after = self.effects.logical_board_comment(
            REPO, 7, body, marker, run="r19-open-h3", logical_board="issue-7", reconcile=True
        )
        reconcile_after.needed()
        reconcile_after.apply()
        confirmed = reconcile_after.confirmed_result()
        self.assertIsNotNone(confirmed)
        first_id = str(self.load()["comments"][0]["id"])
        self.assertEqual(confirmed["provider_id"], first_id)
        self.assertEqual(len(self.load()["comments"]), 1)
        self.assertEqual(store.read(marker).state, "confirmed")

        # A subsequent fresh post on the same board succeeds cleanly.
        next_body = "run: r19-open-h3\nmessage_id: openh3-orch-status-2\n\nNext status.\n"
        next_effect = self.effects.logical_board_comment(
            REPO, 7, next_body, "message_id: openh3-orch-status-2",
            run="r19-open-h3", logical_board="issue-7",
        )
        next_effect.needed()
        next_effect.apply()
        second_id = str(self.load()["comments"][1]["id"])
        self.assertEqual(next_effect.confirmed_result()["provider_id"], second_id)
        self.assertEqual(len(self.load()["comments"]), 2)

        # Second dry-run after repair is idempotent ok with zero changes.
        again = self.effects.repair_board_root_run(REPO, 7, run="r19-open-h3", dry_run=True)
        self.assertEqual(again["status"], "ok")
        self.assertEqual(again["canonicalised_messages"], 0)
        self.assertEqual(again["canonicalised_sends"], 0)

    def test_reset_board_reserved_cli_clears_only_orphaned_reserved_row(self):
        import io
        from contextlib import redirect_stdout
        from otto.cli import main as otto_main
        from otto.send import Destination, SQLiteStore, SendSpec, content_digest

        store = SQLiteStore(self.store_path)
        op_id = "<!-- otto:plan:91:task:AG-DRIFT3:holder:agent-green-91-AG-DRIFT3-e1 -->"
        spec = SendSpec(op_id, REPO, op_id,
                        Destination("github", ISSUES + "/7/comments",
                                    "astrid-worker-c954b8f9", "astrid-worker-c954b8f9"),
                        content_digest(b"claim"), op_id)
        self.assertTrue(store.claim(spec, "attempt-orphaned-1"))

        # Foreign poster cannot reset.
        os.environ["OTTO_BOARD_POSTER"] = "other-worker[bot]"
        with self.assertRaisesRegex(self.effects.SendError, "custody"):
            self.effects.reset_board_reserved(op_id, "attempt-orphaned-1", evidence="orphan check")

        # Matching canonical [bot] poster previews via --dry-run without mutating SQLite.
        os.environ["OTTO_BOARD_POSTER"] = "astrid-worker-c954b8f9[bot]"
        out = io.StringIO()
        with redirect_stdout(out):
            rc = otto_main([
                "board", "reset-reserved",
                "--operation-id", op_id,
                "--attempt-id", "attempt-orphaned-1",
                "--evidence", "worker exited before transport call",
                "--dry-run", "--json",
            ])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out.getvalue())["status"], "would-reset")
        self.assertEqual(store.read(op_id).state, "reserved")

        # Live CLI reset clears the orphaned reserved row; re-claim then succeeds.
        out = io.StringIO()
        with redirect_stdout(out):
            rc = otto_main([
                "board", "reset-reserved",
                "--operation-id", op_id,
                "--attempt-id", "attempt-orphaned-1",
                "--evidence", "worker exited before transport call",
                "--json",
            ])
        self.assertEqual(rc, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["status"], "reset")
        self.assertTrue(payload["changed"])
        self.assertIsNone(store.read(op_id))

        # Attempted row is strictly refused (fail closed).
        self.assertTrue(store.claim(spec, "attempt-live-2"))
        store.attempt(spec, "attempt-live-2")
        with self.assertRaisesRegex(self.effects.SendError, "custody"):
            self.effects.reset_board_reserved(op_id, "attempt-live-2", evidence="must refuse attempted")

    def test_reset_board_reserved_clears_routed_message_binding_for_release_retry(self):
        import io
        from contextlib import redirect_stdout
        from otto.cli import main as otto_main
        from otto.send import Destination, SendSpec, content_digest

        self.board_issue(body="run: r18-agent-green\n\nAgent-green lane board.\n")
        self.gh.author = "astrid-worker-c954b8f9[bot]"
        os.environ["OTTO_BOARD_POSTER"] = "astrid-worker-c954b8f9[bot]"

        op_id = "<!-- otto:plan:91:task:AG-C1ag:release:agent-green-91-AG-C1ag-e1 -->"
        old_body = "run: r18-agent-green\nmessage_id: release-1\n\nFirst interrupted release.\n"
        old_marked = old_body + "\n\n" + op_id
        old_digest = content_digest(
            json.dumps({"body": old_marked}, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True).encode("ascii")
        )
        new_body = "run: r18-agent-green\nmessage_id: release-2\n\nRetried release with updated reason.\n"

        store = self.effects._BoardRoutingStore(self.store_path)
        spec = SendSpec(
            op_id, REPO, op_id,
            Destination("github", ISSUES + "/7/comments",
                        "astrid-worker-c954b8f9[bot]", "astrid-worker-c954b8f9[bot]"),
            old_digest, op_id,
        )
        self.assertTrue(store.claim(spec, "attempt-crashed-release-1"))
        store.publish(
            ("root", f"{REPO}#7", {"board": "issue-7", "run": "r18-agent-green",
                                   "poster": "astrid-worker-c954b8f9[bot]"}),
            ("message", op_id, {"root": f"{REPO}#7", "run": "r18-agent-green",
                                "poster": "astrid-worker-c954b8f9[bot]",
                                "digest": old_digest, "board": "issue-7", "issue": 7}),
        )

        # Before reset, retrying routed board comment with new body collides on routing/send digest.
        retry_before = self.effects.logical_board_comment(
            REPO, 7, new_body, op_id, run="r18-agent-green", logical_board="issue-7"
        )
        with self.assertRaisesRegex(self.effects.SendError, "operation-collision"):
            retry_before.needed()

        # Foreign-poster routing record is refused fail-closed without mutating either table.
        store.publish(("message", op_id, {"root": f"{REPO}#7", "run": "r18-agent-green",
                                          "poster": "other-worker[bot]",
                                          "digest": old_digest, "board": "issue-7", "issue": 7}))
        with self.assertRaisesRegex(self.effects.SendError, "custody"):
            self.effects.reset_board_reserved(op_id, "attempt-crashed-release-1",
                                              evidence="foreign route check")
        self.assertIsNotNone(store.read(op_id))
        self.assertIsNotNone(store.metadata("message", op_id))

        # Digest-mismatched routing record is also refused fail-closed.
        store.publish(("message", op_id, {"root": f"{REPO}#7", "run": "r18-agent-green",
                                          "poster": "astrid-worker-c954b8f9[bot]",
                                          "digest": "0" * 64, "board": "issue-7", "issue": 7}))
        with self.assertRaisesRegex(self.effects.SendError, "custody"):
            self.effects.reset_board_reserved(op_id, "attempt-crashed-release-1",
                                              evidence="digest mismatch check")
        self.assertIsNotNone(store.read(op_id))
        self.assertIsNotNone(store.metadata("message", op_id))

        # Restore matching route; --dry-run previews cleared_routing=True without mutating either table.
        store.publish(("message", op_id, {"root": f"{REPO}#7", "run": "r18-agent-green",
                                          "poster": "astrid-worker-c954b8f9[bot]",
                                          "digest": old_digest, "board": "issue-7", "issue": 7}))
        out = io.StringIO()
        with redirect_stdout(out):
            rc = otto_main([
                "board", "reset-reserved",
                "--operation-id", op_id,
                "--attempt-id", "attempt-crashed-release-1",
                "--evidence", "session exited before transport call on AG-C1ag",
                "--dry-run", "--json",
            ])
        self.assertEqual(rc, 0)
        preview = json.loads(out.getvalue())
        self.assertEqual(preview["status"], "would-reset")
        self.assertTrue(preview["cleared_routing"])
        self.assertEqual(store.read(op_id).state, "reserved")
        self.assertIsNotNone(store.metadata("message", op_id))

        # Live CLI reset atomically clears BOTH sends and board_routing message row.
        out = io.StringIO()
        with redirect_stdout(out):
            rc = otto_main([
                "board", "reset-reserved",
                "--operation-id", op_id,
                "--attempt-id", "attempt-crashed-release-1",
                "--evidence", "session exited before transport call on AG-C1ag",
                "--json",
            ])
        self.assertEqual(rc, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["status"], "reset")
        self.assertTrue(payload["changed"])
        self.assertTrue(payload["cleared_routing"])
        self.assertIsNone(store.read(op_id))
        self.assertIsNone(store.metadata("message", op_id))

        # Retrying logical_board_comment with new body/reason now succeeds and posts cleanly.
        retry_after = self.effects.logical_board_comment(
            REPO, 7, new_body, op_id, run="r18-agent-green", logical_board="issue-7"
        )
        self.assertTrue(retry_after.needed())
        retry_after.apply()
        confirmed = retry_after.confirmed_result()
        self.assertIsNotNone(confirmed)
        self.assertEqual(len(self.load()["comments"]), 1)
        self.assertEqual(store.read(op_id).state, "confirmed")
        self.assertIsNotNone(store.metadata("message", op_id))

        # Attempted routed send is strictly refused and preserves board_routing intact.
        op_id_2 = "<!-- otto:plan:91:task:AG-C1n:release:agent-green-91-AG-C1n-e4 -->"
        spec_2 = SendSpec(
            op_id_2, REPO, op_id_2,
            Destination("github", ISSUES + "/7/comments",
                        "astrid-worker-c954b8f9[bot]", "astrid-worker-c954b8f9[bot]"),
            old_digest, op_id_2,
        )
        self.assertTrue(store.claim(spec_2, "attempt-live-2"))
        store.attempt(spec_2, "attempt-live-2")
        store.publish(("message", op_id_2, {"root": f"{REPO}#7", "run": "r18-agent-green",
                                            "poster": "astrid-worker-c954b8f9[bot]",
                                            "digest": old_digest, "board": "issue-7", "issue": 7}))
        with self.assertRaisesRegex(self.effects.SendError, "custody"):
            self.effects.reset_board_reserved(op_id_2, "attempt-live-2",
                                              evidence="must refuse attempted")
        self.assertEqual(store.read(op_id_2).state, "attempted")
        self.assertIsNotNone(store.metadata("message", op_id_2))

    def test_rest_transport_refuses_a_credential_object_from_another_transport(self):
        from otto.send import Credentials, Destination
        destination = Destination("github", ISSUES + "/7/comments", "fixture-poster",
                                  "fixture-poster")
        with self.assertRaisesRegex(ValueError, "^credentials"):
            self.effects.github_api("GET", "/repos/" + REPO, credentials=Credentials(destination))
        self.assertEqual(self.load()["calls"], [])

    def test_rest_transport_encodes_json_mapping_and_list_payloads_to_ascii_bytes(self):
        from otto.send import Credentials, Destination
        destination = Destination("github", ISSUES + "/7/comments", "fixture-poster",
                                  "fixture-poster")
        creds = Credentials(destination, (("token", "tok-test"),))
        seen = []

        class _FakeResponse:
            status = 200

            def read(self):
                return b'{"ok": true}'

        class _FakeConn:
            def __init__(self, host, timeout=None):
                self.host = host
                self.timeout = timeout

            def request(self, method, endpoint, body=None, headers=None):
                seen.append((self.host, method, endpoint, body))

            def getresponse(self):
                return _FakeResponse()

            def close(self):
                pass

        with patch.object(self.effects.http.client, "HTTPSConnection", _FakeConn):
            out_dict = self.effects.github_api(
                "PATCH", ISSUES + "/comments/5000", {"body": "caf\u00e9"}, credentials=creds)
            out_list = self.effects.github_api(
                "PATCH", ISSUES + "/7/labels", ["bug", "triage"], credentials=creds)
        self.assertEqual(out_dict, {"ok": True})
        self.assertEqual(out_list, {"ok": True})
        self.assertEqual(seen[0], ("api.github.com", "PATCH", ISSUES + "/comments/5000",
                                   b'{"body": "caf\\u00e9"}'))
        self.assertEqual(seen[1], ("api.github.com", "PATCH", ISSUES + "/7/labels",
                                   b'["bug", "triage"]'))

    def test_rest_transport_refuses_invalid_payload_before_connecting(self):
        from otto.send import Credentials, Destination
        destination = Destination("github", ISSUES + "/7/comments", "fixture-poster",
                                  "fixture-poster")
        creds = Credentials(destination, (("token", "tok-test"),))

        def _forbid_connect(*args, **kwargs):
            raise AssertionError("HTTPSConnection must not be opened for invalid payload")

        with patch.object(self.effects.http.client, "HTTPSConnection", _forbid_connect):
            for bad in (object(), 123, {"bad": object()}):
                with self.assertRaisesRegex(ValueError, "^invalid GitHub board request$"):
                    self.effects.github_api("PATCH", ISSUES + "/7", bad, credentials=creds)

    def test_preflight_probes_the_target_repository_and_never_user(self):
        self.board_issue()
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.assertTrue(effect.needed())
        self.assertIn("/repos/" + REPO, self.api_paths())
        self.assertNotIn("/user", self.api_paths())
        self.assertTrue(all("-X" not in call for call in self.load()["calls"]))
        self.assertEqual(self.load()["comments"], [])

    def test_comment_post_parses_the_returned_permalink(self):
        self.board_issue()
        effect = self.effects.comment_issue(REPO, 7, "multiline\nmessage", MARK)
        receipt = self.run_effects(effect)
        self.assertTrue(receipt.ok, receipt.errors)
        self.assertEqual(receipt.posted,
                         ("https://github.com/example/scratch/issues/7#issuecomment-5000",))
        self.assertEqual(self.load()["comments"][0]["body"], "multiline\nmessage\n\n" + MARK)
        self.assertEqual(effect.confirmed_result()["provider_id"], "5000")
        call = next(call for call in self.load()["calls"] if call[1:3] == ["issue", "comment"])
        self.assertEqual(call[3], "7")
        self.assertEqual(call[4:7], ["--repo", REPO, "--body-file"])
        self.assertFalse(Path(call[7]).exists())

    def test_replay_reads_back_through_direct_comment_endpoint(self):
        self.board_issue()
        self.assertTrue(self.run_effects(
            self.effects.comment_issue(REPO, 7, "message", MARK)).ok)
        after_first = len(self.load()["calls"])
        self.assertEqual(self.run_effects(
            self.effects.comment_issue(REPO, 7, "message", MARK)).status, "no-op")
        self.assertEqual(len(self.load()["comments"]), 1)
        replay_api = [c[4] for c in self.load()["calls"][after_first:] if c[1] == "api"]
        self.assertIn(f"{ISSUES}/comments/5000", replay_api)
        self.assertFalse(any(path.startswith(COMMENTS) for path in replay_api))

    def test_direct_comment_readback_is_o1_on_large_board(self):
        self.board_issue()
        existing = [
            {
                "id": 5000 + i,
                "body": f"prior comment {i}",
                "user": {"login": "other-user"},
                "html_url": f"https://github.com/{REPO}/issues/7#issuecomment-{5000 + i}",
                "issue_url": f"https://api.github.com/repos/{REPO}/issues/7",
            }
            for i in range(250)
        ]
        self.seed(comments=existing)
        effect = self.effects.comment_issue(REPO, 7, "new message", MARK)
        receipt = self.run_effects(effect)
        self.assertTrue(receipt.ok, receipt.errors)
        self.assertEqual(effect.confirmed_result()["provider_id"], "5250")
        calls_after_post = self.load()["calls"]
        comment_idx = next(
            i for i, call in enumerate(calls_after_post) if call[1:3] == ["issue", "comment"]
        )
        readback_api = [c[4] for c in calls_after_post[comment_idx + 1:] if c[1] == "api"]
        self.assertEqual(readback_api, [f"{ISSUES}/comments/5250"])

        after_first = len(calls_after_post)
        replay = self.effects.comment_issue(REPO, 7, "new message", MARK)
        self.assertTrue(replay.needed())
        replay_needed_api = [c[4] for c in self.load()["calls"][after_first:] if c[1] == "api"]
        self.assertEqual(replay_needed_api.count(f"{ISSUES}/comments/5250"), 1)
        self.assertFalse(any(path.startswith(COMMENTS) for path in replay_needed_api))

        after_needed = len(self.load()["calls"])
        replay_receipt = self.run_effects(self.effects.comment_issue(REPO, 7, "new message", MARK))
        self.assertEqual(replay_receipt.status, "no-op")
        replay_run_api = [c[4] for c in self.load()["calls"][after_needed:] if c[1] == "api"]
        self.assertIn(f"{ISSUES}/comments/5250", replay_run_api)
        self.assertFalse(any(path.startswith(COMMENTS) for path in replay_run_api))

    def test_candidates_scans_large_board_in_one_paginated_gh_api_call(self):
        self.board_issue()
        existing = [
            {
                "id": 5000 + i,
                "body": f"prior comment {i}" + (f"\n\n{MARK}" if i == 249 else ""),
                "user": {"login": "other-user"},
                "html_url": f"https://github.com/{REPO}/issues/7#issuecomment-{5000 + i}",
                "issue_url": f"https://api.github.com/repos/{REPO}/issues/7",
            }
            for i in range(250)
        ]
        self.seed(comments=existing)
        transport = self.effects._GhCliTransport(
            REPO, COMMENTS, {"body": "msg\n\n" + MARK}, MARK, issues=False
        )
        found = transport.candidates(None)
        self.assertEqual([item["id"] for item in found], [5249])
        api_calls = [c for c in self.load()["calls"] if c[1] == "api"]
        self.assertEqual(len(api_calls), 1)
        self.assertEqual(api_calls[0][4:], [COMMENTS + "?per_page=100", "--paginate", "--jq", "."])

    def test_marker_on_second_page_blocks_a_new_send(self):
        self.board_issue()
        comments = [{"id": 5000 + i, "body": "earlier"} for i in range(100)]
        comments.append({"id": 5100, "body": "message\n\n" + MARK})
        self.seed(comments=comments)
        receipt = self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK))
        self.assertFalse(receipt.ok)
        self.assertIn("existing board marker", " ".join(receipt.errors))
        self.assertEqual(self.load()["comments"], comments)

    def test_paginated_candidates_rejects_malformed_stream_fail_closed(self):
        for bad in ("", "   ", '{"not": "a list"}', "[{}]garbage", json.dumps([{}] * 101)):
            with self.assertRaises(ValueError):
                self.effects._parse_gh_paginated_pages(bad)
        with self.assertRaisesRegex(ValueError, "exceeded bounded pagination"):
            self.effects._parse_gh_paginated_pages("[]\n" * 10001)
        with patch.object(self.effects, "_gh_run", return_value=(4, "[]")):
            with self.assertRaisesRegex(ValueError, "could not be verified"):
                self.effects._github_cli_api_pages(COMMENTS + "?per_page=100")

    def test_logical_board_enrollment_scans_large_board_in_one_paginated_gh_api_call(self):
        self.board_issue()
        existing = [
            {
                "id": 5000 + i,
                "body": f"prior comment {i}",
                "user": {"login": "other-user"},
                "html_url": f"https://github.com/{REPO}/issues/7#issuecomment-{5000 + i}",
                "issue_url": f"https://api.github.com/repos/{REPO}/issues/7",
            }
            for i in range(250)
        ]
        self.seed(comments=existing)
        router = self.effects._BoardRouter(
            REPO, 7, "Act", "message_id: routed-1", "run-1", "logical-1", False
        )
        floor = router._initial_floor(7, {"comments": 0}, reader=None)
        effect = self.routed_post()
        self.assertEqual(floor, 250)
        enrollment_calls = [
            c for c in self.load()["calls"]
            if c[1] == "api" and c[4].startswith(COMMENTS)
        ]
        self.assertEqual(len(enrollment_calls), 1)
        expected = [COMMENTS + "?per_page=100", "--paginate", "--jq", "."]
        self.assertEqual(enrollment_calls[0][4:], expected)

        before_post = len(self.load()["calls"])
        receipt = self.run_effects(effect)
        self.assertTrue(receipt.ok, receipt.errors)
        post_list_calls = [
            c for c in self.load()["calls"][before_post:]
            if c[1] == "api" and c[4].startswith(COMMENTS)
        ]
        self.assertTrue(post_list_calls)
        self.assertTrue(
            all(c[4:] == expected for c in post_list_calls),
            post_list_calls,
        )
        store = self.effects._BoardRoutingStore(self.store_path)
        self.assertEqual(store.metadata("segment", f"{REPO}#7")["floor"], 251)

        before_second = len(self.load()["calls"])
        second = self.run_effects(self.routed_post("routed-2"))
        self.assertTrue(second.ok, second.errors)
        second_list_calls = [
            c for c in self.load()["calls"][before_second:]
            if c[1] == "api" and c[4].startswith(COMMENTS)
        ]
        self.assertLess(len(second_list_calls), len(post_list_calls))
        self.assertTrue(
            all(c[4:] == expected for c in second_list_calls),
            second_list_calls,
        )

    def test_logical_board_enrollment_rejects_malformed_comment_on_gh_transport(self):
        self.board_issue()
        self.seed(comments=[{"id": "not-an-int", "body": "bad"}])
        receipt = self.run_effects(self.routed_post())
        self.assertFalse(receipt.ok)
        self.assertIn("malformed native comment during board enrollment", " ".join(receipt.errors))
        self.assertEqual([c for c in self.load()["calls"] if c[1:3] == ["issue", "comment"]], [])
        store = self.effects._BoardRoutingStore(self.store_path)
        self.assertIsNone(store.metadata("segment", f"{REPO}#7"))

    def test_direct_comment_readback_rejects_cross_issue_spoof(self):
        from otto.send import Destination, SendSpec, content_digest

        self.board_issue(number=7)
        body = "message\n\n" + MARK
        payload = {"body": body}
        transport = self.effects._GhCliTransport(
            REPO, COMMENTS, payload, MARK, issues=False
        )
        spec = SendSpec(
            MARK, REPO, MARK,
            Destination("github", COMMENTS, "fixture-poster", "fixture-poster"),
            content_digest(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                      ensure_ascii=True).encode("ascii")),
            MARK,
        )
        # Comment exists with matching id, poster, html_url, and body,
        # but issue_url points at another issue (#99 instead of #7).
        self.seed(comments=[{
            "id": 5000,
            "body": body,
            "user": {"login": "fixture-poster"},
            "html_url": f"https://github.com/{REPO}/issues/7#issuecomment-5000",
            "issue_url": f"https://api.github.com/repos/{REPO}/issues/99",
        }])
        with self.assertRaisesRegex(self.effects.SendError, "confirmation"):
            transport._readback("5000", spec, "attempt-1", None)

    def test_bare_poster_refusal_names_the_missing_bot_suffix(self):
        from types import SimpleNamespace
        from otto.send import Credentials, Destination

        self.board_issue()
        # A GitHub App's installation token posts as its canonical ``<slug>[bot]``
        # login, so a bare configured poster can never match the posted author.
        # The refusal must name that gap (and the required ``[bot]``) instead of
        # the opaque confirmation code — while still never confirming the send.
        self.gh.author = "astrid-worker-c954b8f9[bot]"
        transport = self.effects._GhCliTransport(
            REPO, COMMENTS, {"body": "message"}, MARK, issues=False)
        spec = SimpleNamespace(
            operation_id="op", binding_digest="digest",
            destination=Destination("github", COMMENTS, "astrid-worker-c954b8f9",
                                    "astrid-worker-c954b8f9"))
        with self.assertRaisesRegex(self.effects.SendError, r"\[bot\]") as refusal:
            transport.send(spec, "attempt", b"{}", Credentials(spec.destination),
                           follow_redirects=False)
        self.assertEqual(refusal.exception.code, "poster-mismatch")
        self.assertEqual(len(self.load()["comments"]), 1)

    def test_bare_poster_mismatch_names_itself_at_the_caller_and_confirms_nothing(self):
        from otto.send import SQLiteStore

        self.board_issue()
        # The bare-slug misconfiguration must reach the caller as the fixed
        # ``poster-mismatch`` diagnostic, not the generic recoded transport
        # code, and the landed item must never become a confirmed send.
        with patch.dict(os.environ, {"OTTO_BOARD_POSTER": "astrid-worker-c954b8f9"}):
            self.gh.author = "astrid-worker-c954b8f9[bot]"
            receipt = self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK))
            self.assertFalse(receipt.ok)
            self.assertEqual(receipt.posted, ())
            failure = " ".join(receipt.errors)
            self.assertIn("poster-mismatch", failure)
            self.assertIn("[bot]", failure)
            self.assertEqual(len(self.load()["comments"]), 1)
            row = SQLiteStore(self.store_path).read(MARK)
            self.assertEqual(row.state, "attempted")
            self.assertIsNone(row.confirmation)
            # A retry reconciles the landed item; it never resends.
            retry = self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK))
            self.assertFalse(retry.ok)
            self.assertIn("poster-mismatch", " ".join(retry.errors))
            self.assertEqual(len(self.load()["comments"]), 1)

    def test_lost_reply_reconciles_exactly_once_without_a_duplicate(self):
        self.board_issue()
        self.gh.refuse_after_write = True
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        first = self.run_effects(effect)
        self.assertFalse(first.ok)
        self.assertEqual(first.posted, ())
        self.assertEqual(len(self.load()["comments"]), 1)
        self.gh.refuse_after_write = False
        fresh = self.effects.comment_issue(REPO, 7, "message", MARK)
        recovered = self.run_effects(fresh)
        self.assertTrue(recovered.ok, recovered.errors)
        self.assertEqual(recovered.status, "no-op")
        self.assertEqual(fresh.confirmed_result()["provider_id"], "5000")
        self.assertEqual(len(self.load()["comments"]), 1)
        self.assertEqual(len([c for c in self.load()["calls"] if c[1:3] == ["issue", "comment"]]), 1)

    def test_unauthenticated_gh_refuses_before_any_write_or_store(self):
        self.board_issue()
        self.gh.logged_in = False
        receipt = self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK))
        self.assertFalse(receipt.ok)
        self.assertIn("credentials", " ".join(receipt.errors))
        self.assertEqual([call for call in self.load()["calls"] if call[1] != "api"], [])
        self.assertEqual(self.load()["comments"], [])
        self.assertFalse(self.store_path.exists())

    def test_missing_gh_binary_is_also_a_credential_refusal(self):
        self.board_issue()
        self.gh.missing = True
        receipt = self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK))
        self.assertFalse(receipt.ok)
        self.assertIn("credentials", " ".join(receipt.errors))
        self.assertEqual(self.load()["calls"], [])
        self.assertFalse(self.store_path.exists())

    def test_issue_create_and_predecessor_body_edit_use_issue_commands(self):
        effect = self.effects.create_issue(REPO, "Board", "multiline\nbody", MARK,
                                           labels=("board",))
        result = self.run_effects(effect)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.posted, ("https://github.com/example/scratch/issues/900",))
        self.assertEqual(self.load()["issues"][0]["body"], "multiline\nbody\n\n" + MARK)
        self.assertEqual(effect.confirmed_result()["number"], "900")
        target = "/repos/" + REPO + "/issues/900"
        creds = self.effects.gh_board_credentials(self.effects.Destination(
            "github", target + "/comments", "fixture-poster", "fixture-poster"))
        self.effects._board_edit_issue(target, "linked", creds)
        self.assertEqual(self.load()["issues"][0]["body"], "linked")
        edit = next(call for call in self.load()["calls"] if call[1:3] == ["issue", "edit"])
        self.assertEqual(edit[3:6], ["900", "--repo", REPO])

    def test_mode_keeps_raw_tokens_on_the_rest_path(self):
        self.assertEqual(self.effects.board_transport_mode(), "gh")
        with patch.dict(os.environ, {"OTTO_BOARD_TRANSPORT": "", "GH_TOKEN": "raw-token"}):
            self.assertEqual(self.effects.board_transport_mode(), "rest")
        with patch.dict(os.environ, {"OTTO_BOARD_TRANSPORT": "",
                                     "GITHUB_TOKEN": "raw-token"}):
            self.assertEqual(self.effects.board_transport_mode(), "rest")
        with patch.dict(os.environ, {"OTTO_BOARD_TRANSPORT": "rest"}):
            self.assertEqual(self.effects.board_transport_mode(), "rest")
        with patch.dict(os.environ, {"OTTO_BOARD_TRANSPORT": "sqlite"}):
            with self.assertRaises(ValueError):
                self.effects.board_transport_mode()

    def test_a_hostile_body_stays_data_and_never_becomes_arguments(self):
        self.board_issue()
        body = MARK + "\n\n-X POST; $(echo never) --repo evil/x"
        receipt = self.run_effects(self.effects.comment_issue(REPO, 7, body, MARK))
        self.assertTrue(receipt.ok, receipt.errors)
        self.assertEqual(self.load()["comments"][0]["body"], body)
        command = next(call for call in self.load()["calls"] if call[1:3] == ["issue", "comment"])
        self.assertEqual(command[4:6], ["--repo", REPO])
        self.assertNotIn("evil/x", command)
        self.assertTrue(all("-X" not in call for call in self.load()["calls"]))

    def test_gh_transport_accepts_the_canonical_bot_login(self):
        self.gh.author = "astrid-worker-c954b8f9[bot]"
        with patch.dict(os.environ, {"OTTO_BOARD_POSTER": "astrid-worker-c954b8f9[bot]"}):
            self.board_issue()
            receipt = self.run_effects(self.effects.comment_issue(REPO, 7, "message", MARK))
            self.assertTrue(receipt.ok, receipt.errors)
            self.assertEqual(receipt.posted,
                             ("https://github.com/example/scratch/issues/7#issuecomment-5000",))

    def test_identity_never_cross_matches_a_bot_and_a_human_login(self):
        from types import SimpleNamespace
        from otto.send import Destination, SendError

        transport = self.effects._BoardTransport(REPO, COMMENTS, {"body": "x"}, MARK, issues=False)
        spec = SimpleNamespace(destination=Destination("github", COMMENTS, "foo[bot]", "foo[bot]"))
        item = {"id": 1, "body": "x", "user": {"login": "foo"},
                "html_url": f"https://github.com/{REPO}/issues/7#issuecomment-1",
                "issue_url": f"https://api.github.com/repos/{REPO}/issues/7"}
        with self.assertRaisesRegex(SendError, "^confirmation"):
            transport._identity(item, spec)
        item["user"] = {"login": "foo[bot]"}
        self.assertEqual(transport._identity(item, spec), ("1", item["html_url"]))


class ContinuationEffectsTests(unittest.TestCase):
    """Real board routing/store/safe-send against a capacity-enforcing HTTPS fake."""

    def setUp(self):
        from otto import effects
        from otto.packs.boards import boards
        from threading import RLock

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.store_path = self.root / "shared-send.sqlite"
        self.effects, self.boards = effects, boards
        self.cap = 3
        self.lock = RLock()
        self.issues = {7: self.issue(7, "Original board")}
        self.comments = {7: []}
        self.calls = []
        self.next_comment = 100
        self.lose_issue = self.lose_patch = self.lose_comment = self.missing_comment = False
        self.missing_patch = False
        self.stale_counts = {}
        for p in (patch.dict(os.environ, {"OTTO_BOARD_SEND_STORE": str(self.store_path),
                                           "OTTO_BOARD_POSTER": "fixture-poster",
                                           "GH_TOKEN": "fake-board-token"}),
                  # P3-F1l lifted the board grammar into ``otto.core.board_reader``
                  # and ``effects`` (the router) reads the cap from there, so the
                  # fixture retunes the router's own binding. Same assertions.
                  patch.object(effects, "COMMENTS_CAP", self.cap),
                  patch.object(effects.http.client, "HTTPSConnection", side_effect=self.connection)):
            p.start()
            self.addCleanup(p.stop)

    def issue(self, number, body, title="Board", labels=()):
        return {"number": number, "id": 10000 + number, "body": body, "title": title,
                "labels": [{"name": label} for label in labels],
                "repository_url": "https://api.github.com/repos/" + REPO,
                "html_url": f"https://github.com/{REPO}/issues/{number}",
                "user": {"login": "fixture-poster"}}

    def observed_issue(self, number):
        return dict(self.issues[number], comments=self.stale_counts.get(
            number, len(self.comments[number])))

    def add_comment(self, number, body):
        item = {"id": self.next_comment, "body": body, "user": {"login": "fixture-poster"},
                "html_url": f"https://github.com/{REPO}/issues/{number}#issuecomment-{self.next_comment}",
                "issue_url": f"https://api.github.com/repos/{REPO}/issues/{number}",
                "created_at": "2026-12-10T12:30:02Z", "updated_at": "2026-12-10T12:30:02Z"}
        self.next_comment += 1
        self.comments[number].append(item)
        return item

    def connection(self, host, timeout):
        test = self
        self.assertEqual(host, "api.github.com")
        self.assertEqual(timeout, 60)

        class HTTPS:
            def request(self, method, endpoint, body=None, headers=None):
                test.assertEqual(headers["Authorization"], "Bearer fake-board-token")
                with test.lock:
                    status, item = test.respond(method, endpoint, json.loads(body) if body is not None else None)
                    self.response = FakeResponse(status, item)

            def getresponse(self):
                return self.response

            def close(self):
                pass

        return HTTPS()

    def respond(self, method, endpoint, payload):
        import re
        from urllib.parse import parse_qs, urlsplit

        url = urlsplit(endpoint)
        self.assertFalse(url.scheme or url.netloc)
        self.calls.append((method, endpoint, payload))
        if method == "GET":
            if endpoint == "/user":
                return 200, {"login": "fixture-poster"}
            if url.path == ISSUES:
                query = parse_qs(url.query)
                self.assertEqual(query["state"], ["all"])
                self.assertEqual(query["per_page"], ["100"])
                page = int(query["page"][0])
                items = [self.observed_issue(n) for n in sorted(self.issues)]
                return 200, items[100*(page-1):100*page]
            direct = re.fullmatch(ISSUES + r"/comments/([0-9]+)", url.path)
            if direct:
                native = int(direct.group(1))
                for items in self.comments.values():
                    for item in items:
                        if item["id"] == native:
                            return 200, dict(item)
                return 404, {}
            collection = re.fullmatch(ISSUES + r"/([0-9]+)/comments", url.path)
            if collection:
                number = int(collection.group(1))
                query = parse_qs(url.query)
                self.assertEqual(query["per_page"], ["100"])
                page = int(query["page"][0])
                return 200, self.comments[number][100*(page-1):100*page]
            issue = re.fullmatch(ISSUES + r"/([0-9]+)", url.path)
            if issue:
                return 200, self.observed_issue(int(issue.group(1)))
            self.fail(f"unexpected GET {endpoint}")

        self.assertFalse(url.query)
        if method == "POST" and url.path == ISSUES:
            self.assertEqual(set(payload), {"title", "body", "labels"})
            number = max(self.issues) + 1
            item = self.issue(number, payload["body"], payload["title"], payload["labels"])
            self.issues[number], self.comments[number] = item, []
            if self.lose_issue:
                self.lose_issue = False
                return 201, {}
            return 201, dict(item)
        if method == "PATCH":
            predecessor = int(url.path.rsplit("/", 1)[-1])
            self.assertEqual(set(payload), {"body"})
            store = self.effects._BoardRoutingStore(self.store_path)
            link = store.metadata("segment", f"{REPO}#{predecessor}")["link"]
            self.assertEqual(link["state"], "attempted")
            receipt = store.read(self.boards.successor_marker(REPO, predecessor))
            self.assertEqual(receipt.state, "confirmed")
            self.assertEqual(receipt.confirmation.provider_id, str(link["successor"]))
            self.assertEqual(link["receipt"]["provider_id"], str(link["successor"]))
            if self.missing_patch:
                self.missing_patch = False
                return 503, {}
            self.issues[predecessor]["body"] = payload["body"]
            if self.lose_patch:
                self.lose_patch = False
                return 503, {}
            return 200, self.observed_issue(predecessor)

        self.assertEqual(method, "POST")
        number = int(url.path.split("/")[-2])
        self.assertEqual(url.path, ISSUES + f"/{number}/comments")
        self.assertEqual(set(payload), {"body"})
        self.assertLess(len(self.comments[number]), self.cap)
        message = self.boards.parse_message(payload["body"])
        store = self.effects._BoardRoutingStore(self.store_path)
        route = store.metadata("message", "message_id: " + message.message_id)
        self.assertEqual(route["issue"], number)
        if number != 7:
            back = self.boards.continuation_link(self.issues[number]["body"], "predecessor")
            link = store.metadata("segment", f"{REPO}#{back['issue']}")["link"]
            self.assertEqual(link["state"], "linked")
            self.assertEqual(link["successor"], number)
        if self.missing_comment:
            self.missing_comment = False
            return 503, {}
        item = self.add_comment(number, payload["body"])
        if self.lose_comment:
            self.lose_comment = False
            return 201, {}
        return 201, dict(item)

    def message(self, identity, body="Act", run="run-1"):
        return self.boards.BoardMessage(run, identity, "worker", "manager", "REQUEST",
                                        None, body, from_session="worker-session",
                                        to_session="manager-session")

    def effect(self, identity, body="Act", *, reconcile=False, board="logical-1"):
        return self.boards.post_message(REPO, 7, self.message(identity, body),
                                        run="run-1", actor="worker", actor_session="worker-session",
                                        logical_board=board, reconcile=reconcile)

    def post(self, identity, body="Act", **kwargs):
        effect = self.effect(identity, body, **kwargs)
        self.assertTrue(effect.needed())
        result = effect.apply()
        self.assertIsNotNone(effect.confirmed_result())
        return result, effect.confirmed_result()

    def counts(self):
        return (sum(method == "POST" and endpoint == ISSUES for method, endpoint, _ in self.calls),
                sum(method == "POST" and endpoint.endswith("/comments") for method, endpoint, _ in self.calls),
                sum(method == "PATCH" for method, _, _ in self.calls))

    def reader(self):
        # New credential/reader instance through the same provider boundary.
        creds = self.effects.board_credentials(self.effects.Destination(
            "github", ISSUES + "/7", "fixture-poster", "fixture-poster"))
        return self.boards.ConditionalBoardReader(
            lambda endpoint, etag: self.boards.FetchResult(
                200, None, self.effects.github_api("GET", endpoint, credentials=creds)),
            scope="fixture", cache_dir=None)

    def test_capacity_successor_readback_restart_and_old_message_replay(self):
        for identity in ("one", "two", "three", "four"):
            self.post(identity)
        self.assertEqual(self.counts(), (1, 4, 1))
        self.assertEqual([len(self.comments[n]) for n in (7, 8)], [3, 1])
        self.assertIn("Original board", self.issues[7]["body"])
        self.assertIn(f"successor={REPO}#8 board=logical-1 run=run-1", self.issues[7]["body"])
        self.assertIn(f"predecessor={REPO}#7 board=logical-1 run=run-1", self.issues[8]["body"])
        result = self.boards.read_board(self.reader(), repository=REPO, root_issue=7,
                                        run="run-1", logical_board="logical-1",
                                        recipient_role="manager", recipient_session="manager-session",
                                        trusted_authors=("fixture-poster",))
        self.assertEqual(result.segments, (7, 8))
        self.assertEqual([(m.message.message_id, m.segment_issue, m.classification)
                          for m in result.messages],
                         [(identity, number, self.boards.ACTIONABLE)
                          for identity, number in (("one", 7), ("two", 7), ("three", 7), ("four", 8))])
        restarted = self.effects._BoardRoutingStore(self.store_path)
        self.assertEqual(restarted.metadata("segment", f"{REPO}#7")["link"]["successor"], 8)
        replay, confirmed = self.post("one", reconcile=True)
        self.assertIsNone(replay)
        self.assertIn("/issues/7#issuecomment-", confirmed["url"])
        self.assertEqual(self.counts(), (1, 4, 1))
        refusal = self.effects.comment_issue(REPO, 7, "raw", "raw-new")
        with self.assertRaisesRegex(ValueError, "managed board segment"):
            refusal.needed()
        self.assertEqual(self.counts(), (1, 4, 1))

    def test_board_comment_routes_a_managed_segment_to_the_logical_writer(self):
        # A native board-comment write to an enrolled segment is refused, but
        # the same builtin dispatches through the logical writer when a run is
        # bound, so a new transition marker on a declared board still lands.
        from otto import builtins
        self.post("one")
        self.assertIsNotNone(
            self.effects._BoardRoutingStore(self.store_path).metadata("segment", f"{REPO}#7"))
        body = self.boards.format_message(self.message("rt2"))
        comments = len([c for c in self.calls if c[0] == "POST" and c[1].endswith("/comments")])
        with self.assertRaisesRegex(ValueError, "managed board segment"):
            builtins.board_comment(REPO, 7, body, "message_id: rt2").needed()
        self.assertEqual(
            len([c for c in self.calls if c[0] == "POST" and c[1].endswith("/comments")]), comments)
        routed = builtins.board_comment(REPO, 7, body, "message_id: rt2",
                                        run="run-1", logical_board="logical-1")
        self.assertTrue(routed.needed())
        result = routed.apply()
        self.assertEqual(result, self.comments[7][-1]["html_url"])
        self.assertEqual(self.comments[7][-1]["body"], body)
        self.assertEqual(
            len([c for c in self.calls if c[0] == "POST" and c[1].endswith("/comments")]),
            comments + 1)

    def test_board_comment_needs_a_run_to_route_through_the_logical_writer(self):
        # Without a run the builtin stays native: a non-positive root is refused
        # by the logical writer's own argument check, so the native path proves
        # the run gate by never reaching _BoardRouter.
        from otto import builtins
        native = builtins.board_comment(REPO, 7, "Act\n\nmessage_id: gate", "message_id: gate")
        self.assertTrue(native.needed())
        with self.assertRaisesRegex(ValueError, "positive integer"):
            builtins.board_comment(REPO, 0, "Act\n\nmessage_id: gate", "message_id: gate",
                                   run="run-1", logical_board="logical-1").needed()

    def test_concurrent_rollover_and_duplicate_message_single_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        self.post("one")
        self.post("two")
        barrier = Barrier(3)

        def writer(identity):
            effect = self.effect(identity)
            self.assertTrue(effect.needed())
            barrier.wait(timeout=10)
            return effect.apply(), effect.confirmed_result()["url"]

        with ThreadPoolExecutor(max_workers=3) as pool:
            outcomes = list(pool.map(writer, ("race", "race", "other")))
        self.assertEqual(self.counts(), (1, 4, 1))
        self.assertEqual(outcomes[0][1], outcomes[1][1])
        self.assertEqual(sum(item[0] is None for item in outcomes), 1)
        self.assertEqual([len(self.comments[n]) for n in (7, 8)], [3, 1])

    def test_full_old_board_and_lost_successor_create_reply(self):
        for identity in ("existing-1", "existing-2", "existing-3"):
            self.add_comment(7, self.boards.format_message(self.message(identity)))
        self.lose_issue = True
        first = self.effect("cross")
        with self.assertRaises(ValueError):
            first.apply()
        self.assertIsNone(first.confirmed_result())
        self.assertEqual(self.counts(), (1, 0, 0))
        self.assertIsNone(self.boards.continuation_link(self.issues[7]["body"], "successor"))
        self.lose_patch = True  # remote assignment succeeds; reply is lost
        result, confirmed = self.post("cross")
        self.assertIn("/issues/8#issuecomment-", result)
        self.assertEqual(result, confirmed["url"])
        self.assertEqual(self.counts(), (1, 1, 1))
        self.assertEqual(tuple(n for n, _ in self.boards.resolve_segments(
            self.reader(), repository=REPO, root_issue=7, run="run-1", logical_board="logical-1")),
                         (7, 8))

    def test_lost_comment_ack_after_rollover_reconciles_after_another_rollover(self):
        for identity in ("one", "two", "three"):
            self.post(identity)
        self.lose_comment = True
        first = self.effect("lost")
        with self.assertRaises(ValueError):
            first.apply()
        self.assertIsNone(first.confirmed_result())
        for identity in ("five", "six", "seven"):
            self.post(identity)
        self.assertEqual(self.counts(), (2, 7, 2))
        replay, confirmed = self.post("lost", reconcile=True)
        self.assertIsNone(replay)
        self.assertIn("/issues/8#issuecomment-", confirmed["url"])
        self.assertEqual(self.counts(), (2, 7, 2))
        self.assertEqual([len(self.comments[n]) for n in (7, 8, 9)], [3, 3, 1])
        before = list(self.calls)
        with self.assertRaisesRegex(ValueError, "operation-collision"):
            self.effect("lost", "changed").apply()
        self.assertEqual(self.calls, before)

    def test_unknown_message_and_unknown_forward_link_do_not_repeat(self):
        for identity in ("one", "two", "three"):
            self.post(identity)
        self.missing_comment = True
        with self.assertRaises(ValueError):
            self.effect("unknown").apply()
        for reconcile in (False, True):
            with self.assertRaisesRegex(ValueError, "unknown"):
                self.effect("unknown", reconcile=reconcile).apply()
        self.assertEqual(self.counts(), (1, 4, 1))
        self.post("five")
        self.missing_patch = True
        # The unresolved message reserved one slot; another successor must
        # be prepared before the last available reservation.
        with self.assertRaisesRegex(ValueError, "link outcome unknown"):
            self.effect("six").apply()
        self.assertEqual(self.counts(), (2, 5, 2))
        with self.assertRaisesRegex(ValueError, "link outcome unknown"):
            self.effect("six").apply()
        self.assertEqual(self.counts(), (2, 5, 2))

    def test_reservation_survives_crash_before_native_send_and_next_rollover_write(self):
        self.post("one")
        self.post("two")
        with patch.object(self.effects, "_native_comment_issue",
                          side_effect=RuntimeError("crash after durable route")):
            with self.assertRaisesRegex(RuntimeError, "durable route"):
                self.effect("interrupted").apply()
        store = self.effects._BoardRoutingStore(self.store_path)
        self.assertEqual(store.metadata("message", "message_id: interrupted")["issue"], 7)
        self.assertIsNone(store.read("message_id: interrupted"))
        self.assertEqual(self.counts(), (1, 2, 1))
        self.assertIn("/issues/8#issuecomment-", self.post("next")[0])
        self.assertIn("/issues/7#issuecomment-", self.post("interrupted")[0])
        self.assertIsNone(self.post("interrupted")[0])
        self.assertEqual(self.counts(), (1, 4, 1))

    def test_cli_routing_and_registered_board_discovery_without_flag(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from otto.cli import main

        source = self.root / "message.txt"
        command = ["--root", str(self.root), "board", "post", "--repo", REPO,
                   "--issue", "7", "--run", "run-1", "--actor", "worker",
                   "--actor-session", "worker-session", "--message-file", str(source), "--json"]
        for index, identity in enumerate(("one", "two", "three", "four")):
            source.write_text(self.boards.format_message(self.message(identity)), encoding="utf-8")
            output = StringIO()
            args = command + (["--board", "logical-1"] if index < 3 else [])
            with redirect_stdout(output):
                self.assertEqual(main(args), 0)
            result = json.loads(output.getvalue())
            self.assertTrue(result["created"])
            self.assertIn(f"/issues/{7 if index < 3 else 8}#issuecomment-", result["url"])
        self.assertEqual(self.counts(), (1, 4, 1))

    def test_concurrent_lost_successor_reply_recovers_one_create_and_one_message(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        self.post("one")
        self.post("two")
        self.lose_issue = True
        barrier = Barrier(2)

        def writer():
            effect = self.effect("race-lost")
            self.assertTrue(effect.needed())
            barrier.wait(timeout=10)
            try:
                return effect.apply()
            except ValueError:
                return "unconfirmed"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = [future.result() for future in (pool.submit(writer), pool.submit(writer))]
        self.assertEqual(outcomes.count("unconfirmed"), 1)
        self.assertEqual(self.counts(), (1, 3, 1))
        self.assertIsNone(self.post("race-lost", reconcile=True)[0])
        self.assertEqual(self.counts(), (1, 3, 1))

    def test_capacity_reservations_survive_stale_provider_count(self):
        self.stale_counts[7] = 0
        for identity in ("one", "two", "three", "four"):
            self.post(identity)
        self.assertEqual([len(self.comments[n]) for n in (7, 8)], [3, 1])
        self.assertEqual(self.counts(), (1, 4, 1))

    def test_board_post_accepts_mixed_case_repository_url(self):
        mixed_repo = "Example/Scratch"
        self.issues[7]["repository_url"] = "https://api.github.com/repos/" + mixed_repo
        self.issues[7]["html_url"] = f"https://github.com/{mixed_repo}/issues/7"
        effect = self.boards.post_message(
            mixed_repo, 7, self.message("mixed-case"), run="run-1",
            actor="worker", actor_session="worker-session", logical_board="logical-1")
        self.assertTrue(effect.needed())
        result = effect.apply()
        self.assertIn("/issues/7#issuecomment-", result)
        self.assertIsNotNone(effect.confirmed_result())


if __name__ == "__main__":
    unittest.main()
