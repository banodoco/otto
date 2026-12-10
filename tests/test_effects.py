"""WF-2: exercise bound effects in scratch trees; gh is always a fake."""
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

FAKE_GH = r'''#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

path = Path(os.environ["WF2_FAKE_STATE"])
state = json.loads(path.read_text())
args = sys.argv[1:]
state["calls"].append(args)

def save():
    path.write_text(json.dumps(state))

def reject():
    save()
    sys.exit(91)

if len(args) < 6 or args[:4] != ["api", "--hostname", "github.com", "--method"]:
    reject()
method, endpoint = args[4:6]
url = urlsplit(endpoint)
issues = "/repos/example/scratch/issues"
comments = issues + "/7/comments"
if url.path not in (issues, comments) or url.netloc or url.scheme:
    reject()
key = "issues" if url.path == issues else "comments"
if method == "GET":
    if len(args) != 6:
        reject()
    query = parse_qs(url.query)
    if query.get("per_page") != ["100"] or set(query) != (
            {"state", "per_page", "page"} if key == "issues" else {"per_page", "page"}):
        reject()
    if key == "issues" and query["state"] != ["all"]:
        reject()
    page = int(query["page"][0])
    if page < 1:
        reject()
    save()
    if state.get("fail_get"):
        sys.exit(17)
    if state.get("bad_get"):
        print("{}")
    else:
        print(json.dumps(state[key][100*(page-1):100*page]))
elif method == "POST":
    if args[6:] != ["--input", "-"] or url.query:
        reject()
    payload = json.load(sys.stdin)
    required = {"title", "body", "labels"} if key == "issues" else {"body"}
    if set(payload) != required:
        reject()
    if state.get("fail_post"):
        save()
        sys.exit(18)
    number = 1000 + len(state[key])
    web = "https://github.com/example/scratch/issues/"
    item = dict(payload)
    if key == "issues":
        item.update(number=number, html_url=web + str(number))
    else:
        item.update(id=number, html_url=web + "7#issuecomment-" + str(number))
    state[key].append(item)
    save()
    print("{}" if state.get("bad_post") else json.dumps(item))
else:
    reject()
'''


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
        gh = self.root / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8")
        gh.chmod(0o755)
        env = patch.dict(os.environ, {"PATH": str(self.root) + os.pathsep + os.environ["PATH"],
                                      "WF2_FAKE_STATE": str(self.state)})
        env.start()
        self.addCleanup(env.stop)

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
        return sum(args[4] == "POST" for args in self.load()["calls"])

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
        self.assertEqual(item["labels"], ["board"])
        self.assertEqual(item["body"], "multiline\nbody\n\n" + MARK)
        item["state"] = "closed"
        state = self.load()
        state["issues"][-1] = item
        self.save(state)
        fresh = self.effects.create_issue(REPO, "Board", "multiline\nbody", MARK)
        self.assertEqual(self.run_effects(fresh).status, "no-op")
        self.assertIsNone(fresh.apply())
        self.assertEqual(self.post_count(), 1)

    def test_comment_pagination_and_exact_marker(self):
        old = [{"body": "old " + str(i)} for i in range(100)]
        self.seed(comments=old + [{"body": "prefix " + MARK}, {"body": MARK}])
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.assertFalse(effect.needed())
        self.assertIsNone(effect.apply())
        self.assertEqual(self.post_count(), 0)
        self.assertIn(COMMENTS + "?per_page=100&page=2",
                      [a[5] for a in self.load()["calls"]])

    def test_comment_dry_run_and_repeat_no_duplicate_body_marker(self):
        body = MARK + "\n\n--method DELETE; $(echo never)"
        effect = self.effects.comment_issue(REPO, 7, body, MARK)
        dry = self.run_effects(effect, dry_run=True)
        self.assertEqual(dry.planned_posts, (effect.name,))
        self.assertEqual(self.post_count(), 0)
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

    def test_apply_rechecks_marker_and_skips_when_another_writer_posted(self):
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.assertTrue(effect.needed())
        self.seed(comments=[{"body": MARK}])
        self.assertIsNone(effect.apply())
        self.assertEqual(self.post_count(), 0)

    def test_unconfirmed_post_not_reported_and_retry_checks_server(self):
        effect = self.effects.comment_issue(REPO, 7, "message", MARK)
        self.seed(fail_post=True)
        receipt = self.run_effects(effect)
        self.assertFalse(receipt.ok)
        self.assertEqual(receipt.posted, ())
        self.assertEqual(self.load()["comments"], [])
        self.seed(fail_post=False, bad_post=True)
        receipt = self.run_effects(effect)
        self.assertFalse(receipt.ok)
        self.assertEqual(receipt.posted, ())
        self.assertEqual(len(self.load()["comments"]), 1)
        self.assertEqual(self.run_effects(effect).status, "no-op")
        self.assertEqual(self.post_count(), 2)

    def test_rejects_bad_repo_issue_and_marker_before_any_gh(self):
        for repo, number, marker in (("../bad", 7, MARK), (REPO, 0, MARK),
                                     (REPO, True, MARK), (REPO, 7, ""),
                                     (REPO, 7, "a\nb")):
            with self.subTest(repo=repo, number=number, marker=marker), self.assertRaises(ValueError):
                self.effects.comment_issue(repo, number, "message", marker)
        self.assertEqual(self.load()["calls"], [])


if __name__ == "__main__":
    unittest.main()
