"""DT-3a: admitted built-ins accepting/refusing in normal and dry-run modes.

Dry-run here is the runner's probe-only path (``needed()`` with no
``apply()``); refusal cases assert the target bytes are unchanged. Board
effects use a fake transport patched at ``otto.effects._api``; no
credentials or network are involved.
"""
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from otto import builtins, effects
from otto.declarations import RecordHandle, RowHandle
from otto.transitions import run_transition, Transition

POSTS_HEADER = ("Deliverable", "Channel", "Planned", "Status", "Approved by", "Link")
POSTS_TABLE = ("| Deliverable | Channel | Planned | Status | Approved by | Link |\n"
               "| --- | --- | --- | --- | --- | --- |\n"
               "| creative-work | scratch-x | 2026-12-11 | approved | POM | — |\n"
               "| creative-work | scratch-discord | 2026-12-11 | approved | POM | — |\n")
TASKS_HEADER = ("Task / outcome", "Route", "Progress")
TASKS_TABLE = ("| Task / outcome | Route | Progress |\n"
               "| --- | --- | --- |\n"
               "| **DT-1** Do it | N | [ ] pending |\n")


def _record_handle(root, name="piece", source="piece.md", fields=None, status="proposed"):
    record = SimpleNamespace(fields=fields or {"Status": "proposed"}, status=status)
    return RecordHandle(name, SimpleNamespace(kind="piece", id="alpha"),
                        source, "identity", record)


class BuiltinTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.posts = self.root / "piece.md"
        self.posts.write_text("# Piece\n\n## Posts\n\n" + POSTS_TABLE,
                              encoding="utf-8")

    def run_effects(self, *effects_, dry_run=False):
        return run_transition(None, Transition(
            "example", "Example", effects=lambda ws, args: effects_), dry_run=dry_run)

    def posts_handle(self, key=("creative-work", "scratch-x", "2026-12-11"), **kw):
        owner = _record_handle(self.root)
        cells = dict(zip(POSTS_HEADER,
                         ("creative-work", "scratch-x", "2026-12-11",
                          "approved", "POM", "—")))
        return RowHandle("post", owner, "piece.md", POSTS_HEADER,
                         ("Deliverable", "Channel", "Planned"), key,
                         MappingProxyType(cells), "Posts", None, None)

    # -- guards ------------------------------------------------------
    def test_field_guards_accept_and_refuse(self):
        handle = _record_handle(self.root)
        bound = {"record": handle, "field": "Status",
                 "values": ["proposed", "active"]}
        self.assertEqual(builtins.guard("field-in", bound, "src"), [])
        bound["values"] = ["active"]
        refused = builtins.guard("field-in", bound, "src")
        self.assertEqual([g.code for g in refused], ["field-in-denied"])
        self.assertEqual(builtins.guard("field-present",
                                        {"record": handle, "field": "Status"},
                                        "src"), [])
        missing = builtins.guard("field-present",
                                 {"record": handle, "field": "Nope"}, "src")
        self.assertEqual([g.code for g in missing], ["field-missing"])
        unresolved = builtins.guard("field-in", {}, "src")
        self.assertEqual([g.code for g in unresolved], ["field-in-unresolved"])
        row_bound = {"record": self.posts_handle(), "field": "Status",
                     "values": ["approved"]}
        self.assertEqual(builtins.guard("field-in", row_bound, "src"), [])

    def test_actor_allowed_accept_denied_and_unresolved(self):
        bound = {"actor": ("manager", "sess-1"),
                 "allowed": [("manager", "sess-1")], "roles": ["manager"]}
        self.assertEqual(builtins.guard("actor-allowed", bound, "src"), [])
        bound["actor"] = ("manager", "sess-2")
        self.assertEqual([g.code for g in
                          builtins.guard("actor-allowed", bound, "src")],
                         ["authority-denied"])
        bound["actor"] = ("deployer", "sess-1")
        bound["allowed"] = [("deployer", "sess-1")]
        self.assertEqual([g.code for g in
                          builtins.guard("actor-allowed", bound, "src")],
                         ["authority-denied"])
        bound2 = {"actor": None, "allowed": [], "roles": ["manager"]}
        self.assertEqual([g.code for g in
                          builtins.guard("actor-allowed", bound2, "src")],
                         ["authority-unresolved"])

    # -- set-field / update-row / tick-row ---------------------------
    def test_set_record_field_accept_dry_and_refuse_missing(self):
        note = self.root / "note.md"
        note.write_text("---\nStatus: proposed\n---\n\n# Note\n", encoding="utf-8")
        handle = _record_handle(self.root, source="note.md")
        effect = builtins.set_field(self.root, handle, "Status", "active")
        self.assertTrue(effect.needed())
        dry = self.run_effects(effect, dry_run=True)
        self.assertEqual(dry.planned_changes, (effect.name,))
        self.assertIn("Status: proposed", note.read_text(encoding="utf-8"))
        self.assertEqual(effect.apply(), "note.md")
        self.assertIn("Status: active", note.read_text(encoding="utf-8"))
        self.assertFalse(effect.needed())
        missing = builtins.set_field(self.root, handle, "Owner", "POM")
        before = note.read_bytes()
        self.assertFalse(self.run_effects(missing).ok)
        self.assertEqual(note.read_bytes(), before)

    def test_update_row_compound_accept_dry_refuse_key_and_changed(self):
        handle = self.posts_handle()
        original = self.posts.read_bytes()
        effect = builtins.update_row(self.root, handle, {"Status": "posted"})
        dry = self.run_effects(effect, dry_run=True)
        self.assertEqual(dry.planned_changes, (effect.name,))
        self.assertEqual(self.posts.read_bytes(), original)
        self.assertEqual(effect.apply(), "piece.md")
        changed = self.posts.read_text(encoding="utf-8")
        self.assertEqual(changed.count("| posted |"), 1)
        self.assertFalse(builtins.update_row(
            self.root, handle, {"Status": "posted"}).needed())
        with self.assertRaises(builtins.Refusal):
            builtins.update_row(self.root, handle, {"Channel": "other"})
        with self.assertRaises(ValueError):
            builtins.update_row(self.root, handle, {"Missing": "x"})
        self.assertEqual(self.posts.read_bytes(), changed.encode())
        # Intervening edit to an expected cell refuses with zero writes.
        fresh = self.posts_handle()
        pending = builtins.update_row(self.root, fresh, {"Status": "shipped"})
        edited = self.posts.read_text(encoding="utf-8").replace(
            "scratch-x | 2026-12-11 | posted", "scratch-x | 2026-12-11 | withdrawn")
        self.posts.write_text(edited, encoding="utf-8")
        self.assertFalse(self.run_effects(pending).ok)
        self.assertEqual(self.posts.read_text(encoding="utf-8"), edited)

    def test_set_field_on_row_and_tick_row(self):
        tasks = self.root / "tasks.md"
        tasks.write_text(TASKS_TABLE, encoding="utf-8")
        owner = _record_handle(self.root, source="tasks.md")
        handle = RowHandle(
            "card", owner, "tasks.md", TASKS_HEADER, ("Task / outcome",),
            ("DT-1",), MappingProxyType({"Task / outcome": "**DT-1** Do it",
                                         "Route": "N", "Progress": "[ ] pending"}),
            None, "tasks.md", "task-id")
        routed = builtins.set_field(self.root, handle, "Route", "S")
        self.assertEqual(routed.apply(), "tasks.md")
        with self.assertRaises(builtins.Refusal):
            builtins.set_field(self.root, handle, "Task / outcome", "DT-9")
        tick = builtins.tick_row(self.root, handle, suffix="[proof](x.md)")
        self.assertTrue(tick.needed())
        self.assertEqual(tasks.read_text(encoding="utf-8"),
                         TASKS_TABLE.replace("| N |", "| S |"))
        self.assertEqual(tick.apply(), "tasks.md")
        self.assertIn("[x] [proof](x.md)", tasks.read_text(encoding="utf-8"))
        # Put the row into a non-tickable state directly; tick must refuse.
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(
            "[x] [proof](x.md)", "later"), encoding="utf-8")
        refused_tick = builtins.tick_row(self.root, handle)
        before = tasks.read_bytes()
        self.assertFalse(self.run_effects(refused_tick).ok)
        self.assertEqual(tasks.read_bytes(), before)

    # -- append-row (RS1.6 six outcomes) ------------------------------
    def _append_inputs(self, **row_over):
        row = {"Deliverable": "making-of", "Channel": "scratch-x",
               "Planned": "2026-12-11", "Status": "planned",
               "Approved by": "POM", "Link": "—"}
        row.update(row_over)
        return {"file": "piece.md", "section": "Posts",
                "header": list(POSTS_HEADER),
                "key_columns": ["Deliverable", "Channel", "Planned"],
                "row": row}

    def test_append_row_insert_dry_retry_and_unrelated_bytes(self):
        owner = _record_handle(self.root)
        original = self.posts.read_bytes()
        effect = builtins.append_row(self.root, owner, self._append_inputs(), "src")
        self.assertTrue(effect.needed())
        dry = self.run_effects(effect, dry_run=True)
        self.assertEqual(dry.planned_changes, (effect.name,))
        self.assertEqual(self.posts.read_bytes(), original)
        self.assertEqual(effect.apply(), "piece.md")
        inserted = self.posts.read_text(encoding="utf-8")
        self.assertIn("| making-of | scratch-x | 2026-12-11 | planned | POM | — |",
                      inserted)
        self.assertTrue(inserted.startswith(original.decode("utf-8").rstrip("\n")))
        retry = builtins.append_row(self.root, owner, self._append_inputs(), "src")
        self.assertFalse(retry.needed())
        self.assertIsNone(retry.apply())
        self.assertEqual(self.posts.read_text(encoding="utf-8"), inserted)

    def test_append_row_refusals_write_nothing(self):
        owner = _record_handle(self.root)
        original = self.posts.read_bytes()
        # conflict: key exists (creative-work/scratch-x) with different content
        conflict = self._append_inputs(Deliverable="creative-work",
                                       Status="planned")
        with self.assertRaises(builtins.Refusal) as caught:
            builtins.append_row(self.root, owner, conflict, "src")
        self.assertEqual(caught.exception.gate.code, "append-conflict")
        # Shape error: row missing a column.
        bad = self._append_inputs()
        del bad["row"]["Link"]
        with self.assertRaises(builtins.Refusal) as caught:
            builtins.append_row(self.root, owner, bad, "src")
        self.assertEqual(caught.exception.gate.code, "append-row-shape")
        # Shape error: a cell containing a pipe.
        piped = self._append_inputs(Link="a|b")
        with self.assertRaises(builtins.Refusal) as caught:
            builtins.append_row(self.root, owner, piped, "src")
        self.assertEqual(caught.exception.gate.code, "append-row-shape")
        self.assertEqual(self.posts.read_bytes(), original)

    def test_append_row_duplicate_table_and_key_and_changed_target(self):
        owner = _record_handle(self.root)
        doubled = ("# Piece\n\n## Posts\n\n" + POSTS_TABLE
                   + "\n## Archive\n\n" + POSTS_TABLE)
        self.posts.write_text(doubled, encoding="utf-8")
        unscoped = self._append_inputs()
        del unscoped["section"]
        with self.assertRaises(builtins.Refusal) as caught:
            builtins.append_row(self.root, owner, unscoped, "src")
        self.assertEqual(caught.exception.gate.code, "append-duplicate-table")
        self.assertEqual(self.posts.read_text(encoding="utf-8"), doubled)
        # Section-scoped append still works in that file.
        scoped = builtins.append_row(self.root, owner,
                                     self._append_inputs(), "src")
        self.assertEqual(scoped.apply(), "piece.md")
        posts_part = self.posts.read_text(encoding="utf-8").split("## Archive")[0]
        self.assertIn("| making-of |", posts_part)

        dup_key = POSTS_TABLE + "| making-of | scratch-x | 2026-12-11 | planned | POM | — |\n" \
            + "| making-of | scratch-x | 2026-12-11 | planned | POM | — |\n"
        self.posts.write_text("# Piece\n\n## Posts\n\n" + dup_key, encoding="utf-8")
        before = self.posts.read_bytes()
        with self.assertRaises(builtins.Refusal) as caught:
            builtins.append_row(self.root, owner, self._append_inputs(), "src")
        self.assertEqual(caught.exception.gate.code, "append-duplicate-key")
        self.assertEqual(self.posts.read_bytes(), before)

        # Changed target: edit the selected table after preflight.
        self.posts.write_text("# Piece\n\n## Posts\n\n" + POSTS_TABLE,
                              encoding="utf-8")
        pending = builtins.append_row(self.root, owner,
                                      self._append_inputs(), "src")
        self.assertTrue(pending.needed())
        edited = self.posts.read_text(encoding="utf-8").replace(
            "approved | POM | —", "approved | POM | https://example.invalid/y", 1)
        self.posts.write_text(edited, encoding="utf-8")
        self.assertFalse(self.run_effects(pending).ok)
        self.assertEqual(self.posts.read_text(encoding="utf-8"), edited)

    # -- record-template / record-result ------------------------------
    def test_record_template_accept_dry_and_refuse_conflict(self):
        effect = builtins.record_template(self.root, "new.md", "# [T]\n",
                                          {"[T]": "Title"})
        self.assertTrue(effect.needed())
        dry = self.run_effects(effect, dry_run=True)
        self.assertEqual(dry.planned_changes, (effect.name,))
        self.assertFalse((self.root / "new.md").exists())
        self.assertEqual(effect.apply(), "new.md")
        self.assertEqual((self.root / "new.md").read_text(encoding="utf-8"),
                         "# Title\n")
        conflict = builtins.record_template(self.root, "new.md", "# Other\n")
        before = (self.root / "new.md").read_bytes()
        self.assertFalse(self.run_effects(conflict).ok)
        self.assertEqual((self.root / "new.md").read_bytes(), before)

    def test_record_result_writes_confirmed_value_and_refuses_key(self):
        handle = self.posts_handle()
        effects_ = builtins.record_result(
            self.root, handle, {"Link": "https://example.invalid/z"}, "send.record")
        self.assertEqual(effects_[0].apply(), "piece.md")
        self.assertIn("https://example.invalid/z",
                      self.posts.read_text(encoding="utf-8"))
        with self.assertRaises(builtins.Refusal):
            builtins.record_result(self.root, handle, {"Channel": "x"}, "bad")

    # -- board effects with fake transport -----------------------------
    def _fake_api(self, state):
        def fake(method, endpoint, payload=None):
            state["calls"].append((method, endpoint, payload))
            if method == "GET":
                return list(state["items"])
            if state.get("bad_post"):
                return {"html_url": "https://elsewhere.invalid/x"}
            number = 42 + len(state["items"])
            url = ("https://github.com/example/scratch/issues/" + str(number)
                   if endpoint.endswith("/issues")
                   else "https://github.com/example/scratch/issues/7#issuecomment-"
                        + str(number))
            item = dict(payload or {})
            item.update(number=number, html_url=url)
            state["items"].append(item)
            return item
        return fake

    def test_board_issue_fake_transport_accept_dry_refuse_bad_post(self):
        state = {"items": [], "calls": []}
        effect = builtins.board_issue("example/scratch", "Title", "Body",
                                      "message_id: dt3a-1")
        with patch.object(effects, "_api", self._fake_api(state)):
            self.assertTrue(effect.needed())
            self.assertEqual([c[0] for c in state["calls"]], ["GET"])
            dry = self.run_effects(effect, dry_run=True)
            self.assertEqual(dry.planned_posts, (effect.name,))
            self.assertEqual([c for c in state["calls"] if c[0] == "POST"], [])
            url = effect.apply()
            self.assertEqual(url, "https://github.com/example/scratch/issues/42")
            self.assertFalse(effect.needed())
            self.assertIsNone(effect.apply())
            self.assertEqual(len([c for c in state["calls"] if c[0] == "POST"]), 1)
        state2 = {"items": [], "calls": [], "bad_post": True}
        with patch.object(effects, "_api", self._fake_api(state2)):
            with self.assertRaises(ValueError):
                effect.apply()
        # Existing marker: needed is false, nothing posts.
        state3 = {"items": [{"body": "x\nmessage_id: dt3a-1"}], "calls": []}
        with patch.object(effects, "_api", self._fake_api(state3)):
            self.assertFalse(effect.needed())
            self.assertEqual([c for c in state3["calls"] if c[0] == "POST"], [])

    def test_board_comment_fake_transport_accept_and_refuse(self):
        state = {"items": [], "calls": []}
        effect = builtins.board_comment("example/scratch", 7, "Body",
                                        "message_id: dt3a-c")
        with patch.object(effects, "_api", self._fake_api(state)):
            self.assertTrue(effect.needed())
            url = effect.apply()
            self.assertEqual(
                url, "https://github.com/example/scratch/issues/7#issuecomment-42")
            self.assertFalse(effect.needed())
        bad = builtins.board_comment("example/scratch", 7, "Body",
                                     "message_id: dt3a-c2")
        state2 = {"items": [], "calls": [], "bad_post": True}
        with patch.object(effects, "_api", self._fake_api(state2)):
            with self.assertRaises(ValueError):
                bad.apply()
        with self.assertRaises(ValueError):
            builtins.board_comment("example/scratch", 0, "Body", "m")

    # -- refresh-views --------------------------------------------------
    def test_refresh_views_accept_dry_and_refuse_unknown(self):
        workspace = SimpleNamespace(root=self.root)
        view = SimpleNamespace(id="catalog")
        calls = {"sync": 0}

        def fake_sync(root, selected):
            calls["sync"] += 1
            return ["catalog.md"]

        with patch("otto.views.load_views", return_value=((view,), [])), \
                patch("otto.views.check", return_value=["stale: catalog"]), \
                patch("otto.views.sync", fake_sync):
            effect = builtins.refresh_views(workspace, "all")
            self.assertTrue(effect.needed())
            dry = self.run_effects(effect, dry_run=True)
            self.assertEqual(dry.planned_changes, (effect.name,))
            self.assertEqual(calls["sync"], 0)
            self.assertEqual(effect.apply(), "refreshed views")
            self.assertEqual(calls["sync"], 1)
            with self.assertRaises(ValueError):
                builtins.refresh_views(workspace, ["missing-view"])
        with patch("otto.views.load_views", return_value=((), ["broken view"])):
            with self.assertRaises(ValueError):
                builtins.refresh_views(workspace, "all")

    def test_dispatcher_covers_admitted_names(self):
        self.assertEqual(builtins.GUARD_BUILTINS,
                         frozenset({"field-in", "field-present", "actor-allowed"}))
        self.assertEqual(builtins.EFFECT_BUILTINS, frozenset({
            "set-field", "update-row", "append-row", "tick-row",
            "record-template", "board-issue", "board-comment", "refresh-views"}))
        owner = _record_handle(self.root)
        made = builtins.effect_for(
            "append-row", root=self.root, source="src",
            bound={"owner": owner, **self._append_inputs()})
        self.assertEqual(len(made), 1)
        with self.assertRaises(ValueError):
            builtins.effect_for("weekday", root=self.root, bound={}, source="src")


if __name__ == "__main__":
    unittest.main()
