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
            return reply(200, {"login": "fixture-poster"})
        if method == "GET":
            test.assertIsNone(payload)
            if state.get("fail_get"):
                return reply(503, {})
            if state.get("bad_get"):
                return reply(200, {})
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
        item = dict(payload, user={"login": "fixture-poster"})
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
        self.assertEqual(self.path.read_bytes(), original)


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
        from otto.boards import BoardMessage, format_message

        message = BoardMessage(run="run-1", message_id="wf2-example", from_role="worker",
                               from_session="worker-session", to_role="manager",
                               to_session="manager-session", message_type="STATUS",
                               reply_to=None, body="checked message")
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


if __name__ == "__main__":
    unittest.main()
