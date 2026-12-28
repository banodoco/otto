"""DT-2: declared transitions discovery, bindings, rules and coexistence."""
import io
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from otto.cli import main
from otto.config import load_workspace
from otto.ids import LocatedError

REPO = Path(__file__).resolve().parents[1]

BASE_TOML = '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[paths]
notes = "notes"
[ids.note]
policy = "slug"
source = "stem"
[[record_kinds]]
name = "note"
root = "notes"
files = ["*.md"]
reader = "headers"
'''

ADAPTER = '''
from pathlib import Path
from otto.declarations import (
    ConfirmedResult, DecisionEvidence, MissingDecision, RuleEntry,
    RuleRegistry, StateRead,
)
from otto.transitions import Decision, Effect, Gate, Transition

def _log(root, msg):
    with open(Path(root) / "calls.log", "a", encoding="utf-8") as fh:
        fh.write(msg + "\\n")

with open(Path(__file__).parent / "calls.log", "a", encoding="utf-8") as _fh:
    _fh.write("imported\\n")

def read_state(inv):
    _log(inv.root, "reader")
    session = inv.arguments.get("session", "sess-1")
    actor = None if session == "none" else ("manager", session)
    return StateRead({
        "actor": actor,
        "allowed_actors": [("manager", "sess-1")],
    })

def pred_ready(ctx, bound):
    _log(ctx.root, "pred-ready")
    return []

def pred_two_gates(ctx, bound):
    return [Gate("gate-a", "first missing item", role="manager"),
            Gate("gate-b", "second missing item", role="manager")]

def pred_decision(ctx, bound):
    return [Decision("needs-ruling", "a ruling is missing",
                     deciding_role="orchestrator", step="record the ruling")]

def pred_string(ctx, bound):
    return ["plain string refusal"]

def pred_shape(ctx, bound):
    return "not-a-list"

def eff_write(ctx, bound):
    _log(ctx.root, "eff-write")
    target = Path(ctx.root) / "effect-target.txt"
    text = str(bound.get("text", "written"))
    def needed():
        return not target.exists() or target.read_text(encoding="utf-8") != text
    def apply():
        target.write_text(text, encoding="utf-8")
        return "effect-target.txt"
    return Effect("write-note", "change", needed, apply)

def eff_maybe(ctx, bound):
    _log(ctx.root, "eff-maybe")
    return ()

def eff_fix(ctx, bound):
    _log(ctx.root, "eff-fix")
    target = Path(ctx.root) / "fix.txt"
    def apply():
        target.write_text("fixed\\n", encoding="utf-8")
        return "fix.txt"
    return Effect("fix-form", "change", lambda: not target.exists(), apply)

def eff_shape(ctx, bound):
    return "not-an-effect"

def eff_edit_status(ctx, bound):
    target = Path(ctx.root) / "notes" / "ready.md"
    def apply():
        text = target.read_text(encoding="utf-8")
        target.write_text(text.replace("| approved |", "| withdrawn |", 1),
                          encoding="utf-8")
        return "edited-status"
    return Effect("edit-status", "change",
                  lambda: "| approved |" in target.read_text(encoding="utf-8"), apply)

class ResultEffect(Effect):
    result_fields = ("number",)
    def confirmed_result(self):
        marker = Path(self._root) / "post-result.txt"
        if marker.exists():
            return ConfirmedResult("op-42", values={"number": marker.read_text(encoding="utf-8")})
        return None

def eff_post(ctx, bound):
    root = Path(ctx.root)
    marker = root / "post-result.txt"
    def needed():
        return not marker.exists()
    def apply():
        _log(root, "post-apply")
        marker.write_text("42", encoding="utf-8")
        if (root / "crash-after-post").exists():
            raise RuntimeError("simulated crash after post")
        return "board issue created"
    eff = ResultEffect("post-board-issue", "post", needed, apply)
    eff._root = root
    return eff

def decision_ruling(ctx, bound):
    if (Path(ctx.root) / "ruling.txt").exists():
        return DecisionEvidence("ruling recorded")
    return MissingDecision("no ruling")

def register_rules(workspace):
    return RuleRegistry(
        readers={"test.actor-state": RuleEntry(read_state)},
        predicates={
            "test.ready": RuleEntry(pred_ready),
            "test.two-gates": RuleEntry(pred_two_gates),
            "test.decision": RuleEntry(pred_decision),
            "test.string-gate": RuleEntry(pred_string),
            "test.shape-pred": RuleEntry(pred_shape),
        },
        effects={
            "test.write-note": RuleEntry(eff_write),
            "test.maybe-write": RuleEntry(eff_maybe),
            "test.fix": RuleEntry(eff_fix),
            "test.edit-status": RuleEntry(eff_edit_status),
            "test.shape-effect": RuleEntry(eff_shape),
            "test.post-issue": RuleEntry(eff_post, result_fields=("number",)),
        },
        decisions={"test.ruling": RuleEntry(decision_ruling)},
    )

def register_checks(workspace):
    from otto.checks import Check
    def ready(ctx):
        return []
    def pr_proof(ctx):
        return []
    return (Check("ready-check", "always", "Ready check", ready),
            Check("pr-proof", "pr", "PR proof", pr_proof))

def _legacy_effects(workspace, args):
    target = Path(workspace.root) / "legacy.txt"
    def apply():
        target.write_text("legacy\\n", encoding="utf-8")
        return "legacy.txt"
    return (Effect("legacy-write", "change", lambda: not target.exists(), apply),)

def register_transitions(workspace):
    return (
        Transition("legacy-thing", "Legacy sample command", effects=_legacy_effects),
        Transition("list", "Legacy list-named command", effects=_legacy_effects),
    )
'''

NOTE_MD = """# Ready

**Status:** proposed
**Note:** old

## Tasks

| Task / outcome | Progress |
| --- | --- |
| PLAN-1 do the thing | [ ] |

## Posts

| Deliverable | Channel | Planned | Status | Approved by | Link |
| --- | --- | --- | --- | --- | --- |
| creative-work | scratch | 2026-12-11 | planned | owner | -
"""

NOTE_SET = '''version = 1
name = "note-set"
description = "Set the note field on the bound record"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
]
[state]
reader = "test.actor-state"
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = { arg = "record" }
__AUTHORITY__
[[guards]]
id = "ready"
rule = "test.ready"
inputs = {}
source = "test/source.md#ready"
__EFFECTS__
'''

AUTHORITY = '''[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["manager"]
source = "test/authority.md#note-set"
'''

SET_FIELD_EFFECT = '''[[effects]]
id = "set-note"
builtin = "set-field"
inputs = { target = { binding = "target" }, field = { literal = "Note" }, value = { literal = "ready" } }
'''


def note_set(*, authority=True, effect=SET_FIELD_EFFECT):
    return NOTE_SET.replace("__AUTHORITY__", AUTHORITY if authority else "").replace("__EFFECTS__", effect)


POSTS_NOTE_MD = """# Ready

**Status:** proposed

## Posts

| Deliverable | Channel | Planned | Status | Approved by | Link |
| --- | --- | --- | --- | --- | --- |
| creative-work | scratch-x | 2026-12-11 | approved | POM | — |
| creative-work | scratch-discord | 2026-12-11 | approved | POM | — |
| making-of | scratch-x | 2026-12-11 | approved | POM | — |
| making-of | scratch-discord | 2026-12-11 | approved | POM | — |
"""

POST_ROW_EFFECT = '''[[effects]]
id = "mark-posted"
builtin = "update-row"
inputs = { target = { binding = "post" }, values = { Status = { literal = "posted" }, Link = { literal = "https://example.invalid/x" } } }
'''

EDIT_STATUS_EFFECT = '''[[effects]]
id = "edit-status"
rule = "test.edit-status"
inputs = {}
'''


def post_row(*, extra_effect=""):
    return f'''version = 1
name = "post-row"
description = "Update one Posts row by compound key"
arguments = [
  {{ name = "record", type = "string", position = 1, required = true }},
  {{ name = "session", type = "string", flags = ["--session"], required = true }},
]
[state]
reader = "test.actor-state"
[[bindings]]
name = "piece"
kind = "record"
record_kind = "note"
id = {{ arg = "record" }}
[[bindings]]
name = "post"
kind = "row"
owner = "piece"
section = "Posts"
header = ["Deliverable", "Channel", "Planned", "Status", "Approved by", "Link"]
key_columns = ["Deliverable", "Channel", "Planned"]
key = [{{ literal = "creative-work" }}, {{ literal = "scratch-x" }}, {{ literal = "2026-12-11" }}]
[authority]
actor = {{ state = "actor" }}
allowed = {{ state = "allowed_actors" }}
roles = ["manager"]
source = "test/authority.md#post-row"
{extra_effect}{POST_ROW_EFFECT}'''


class DeclarationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "notes").mkdir()
        (self.root / "notes" / "ready.md").write_text(NOTE_MD, encoding="utf-8")

    def write_workspace(self, *, transitions_extra='directory = "transitions"\nrules = "register_rules"\n',
                        adapter=ADAPTER, declarations=None, checks=False):
        text = BASE_TOML + '[adapters]\nmodule = "adapter.py"\n'
        if checks:
            text += '[checks]\nregister = "register_checks"\n'
        text += "[transitions]\n" + transitions_extra
        (self.root / "otto.toml").write_text(text, encoding="utf-8")
        (self.root / "adapter.py").write_text(adapter, encoding="utf-8")
        for filename, body in (declarations or {}).items():
            folder = self.root / "transitions"
            folder.mkdir(exist_ok=True)
            (folder / filename).write_text(body, encoding="utf-8")

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--root", str(self.root), *args])
        return code, out.getvalue(), err.getvalue()

    def calls(self):
        log = self.root / "calls.log"
        if not log.exists():
            return []
        return log.read_text(encoding="utf-8").splitlines()

    def test_trace_a_missing_authority_refuses_before_reader(self):
        self.write_workspace(declarations={"note-set.toml": note_set(authority=False)})
        code, out, err = self.cli("transition", "note-set", "ready", "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        self.assertIn("missing-authority", err)
        self.assertNotIn("reader", self.calls())
        self.assertIn("**Note:** old", (self.root / "notes/ready.md").read_text(encoding="utf-8"))

    def test_trace_a2_missing_authority_rule_effect_may_return_empty(self):
        effect = '[[effects]]\nid = "maybe-write"\nrule = "test.maybe-write"\n'
        self.write_workspace(declarations={
            "note-set.toml": note_set(authority=False, effect=effect)})
        code, out, err = self.cli("transition", "note-set", "ready", "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        self.assertIn("missing-authority", err)
        self.assertNotIn("eff-maybe", self.calls())
        self.assertNotIn("reader", self.calls())

    def test_trace_b_authority_denied_and_unresolved_write_nothing(self):
        self.write_workspace(declarations={"note-set.toml": note_set()})
        for session, code_text in (("sess-2", "authority-denied"),
                                   ("none", "authority-unresolved")):
            with self.subTest(session=session):
                code, out, err = self.cli("transition", "note-set", "ready",
                                          "--session", session)
                self.assertEqual(code, 1, out + err)
                self.assertIn(code_text, out)
                self.assertIn("**Note:** old",
                              (self.root / "notes/ready.md").read_text(encoding="utf-8"))

    def test_trace_c_valid_actor_applies_once_then_noop(self):
        self.write_workspace(declarations={"note-set.toml": note_set()})
        code, out, err = self.cli("transition", "note-set", "ready", "--session", "sess-1")
        self.assertEqual(code, 0, out + err)
        self.assertIn("**Note:** ready", (self.root / "notes/ready.md").read_text(encoding="utf-8"))
        code, out, err = self.cli("transition", "note-set", "ready", "--session", "sess-1")
        self.assertEqual(code, 0, out + err)
        self.assertIn("no-op", out)

    def test_trace_d_effect_free_without_authority(self):
        body = note_set(authority=False, effect="")
        body = body.replace("[state]", "effects = []\n\n[state]", 1)
        self.write_workspace(declarations={"note-set.toml": body})
        code, out, err = self.cli("transition", "note-set", "ready", "--session", "sess-1")
        self.assertEqual(code, 0, out + err)
        self.assertIn("**Note:** old", (self.root / "notes/ready.md").read_text(encoding="utf-8"))

    def test_legacy_only_list_and_show_names_preserved(self):
        self.write_workspace(
            transitions_extra='register = "register_transitions"\n')
        code, out, err = self.cli("transition", "list")
        self.assertEqual(code, 0, out + err)
        self.assertTrue((self.root / "legacy.txt").exists())

    def test_plural_list_show_run_no_callbacks_or_import(self):
        self.write_workspace(declarations={"note-set.toml": note_set()})
        code, out, err = self.cli("transitions", "list")
        self.assertEqual(code, 0, out + err)
        self.assertIn("note-set", out)
        code, out, err = self.cli("transitions", "show", "note-set")
        self.assertEqual(code, 0, out + err)
        self.assertIn('name = "note-set"', out)
        self.assertEqual(self.calls(), [])

    def test_absent_folder_is_empty_inventory(self):
        self.write_workspace(declarations=None)
        code, out, err = self.cli("transitions", "list")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out, "")
        from otto.declarations import check_diagnostics
        self.assertEqual(check_diagnostics(load_workspace(self.root)), [])

    def test_mixed_legacy_and_declared_coexist(self):
        self.write_workspace(
            transitions_extra=('register = "register_transitions"\n'
                               'directory = "transitions"\n'
                               'rules = "register_rules"\n'),
            declarations={"note-set.toml": note_set()})
        code, out, err = self.cli("transition", "legacy-thing")
        self.assertEqual(code, 0, out + err)
        code, out, err = self.cli("transition", "note-set", "ready", "--session", "sess-1")
        self.assertEqual(code, 0, out + err)
        self.assertIn("**Note:** ready", (self.root / "notes/ready.md").read_text(encoding="utf-8"))

    def test_duplicate_declared_and_legacy_name_refuses(self):
        body = note_set().replace('name = "note-set"', 'name = "legacy-thing"')
        self.write_workspace(
            transitions_extra=('register = "register_transitions"\n'
                               'directory = "transitions"\n'
                               'rules = "register_rules"\n'),
            declarations={"legacy-thing.toml": body})
        code, out, err = self.cli("transition", "legacy-thing", "ready", "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        self.assertIn("both declared", err)
        self.assertIn("**Note:** old", (self.root / "notes/ready.md").read_text(encoding="utf-8"))
        code, out, err = self.cli("check")
        self.assertEqual(code, 1, out + err)
        self.assertIn("legacy-thing", out + err)

    def test_malformed_fails_check_but_unrelated_legacy_still_runs(self):
        self.write_workspace(
            transitions_extra=('register = "register_transitions"\n'
                               'directory = "transitions"\n'
                               'rules = "register_rules"\n'),
            declarations={"broken.toml": 'version = 1\nname = "broken"\ndescription = "x"\narguments = []\nbogus = 1\n'})
        code, out, err = self.cli("check")
        self.assertEqual(code, 1, out + err)
        self.assertIn("transitions/broken.toml:", out + err)
        code, out, err = self.cli("transition", "legacy-thing")
        self.assertEqual(code, 0, out + err)

    def test_malformed_selected_stem_is_conflict_not_fallback(self):
        self.write_workspace(
            transitions_extra=('register = "register_transitions"\n'
                               'directory = "transitions"\n'
                               'rules = "register_rules"\n'),
            declarations={"legacy-thing.toml": "version = 99\n"})
        code, out, err = self.cli("transition", "legacy-thing", "ready", "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        self.assertFalse((self.root / "legacy.txt").exists())

    def test_out_of_root_directory_and_symlink_file(self):
        text = BASE_TOML + '[transitions]\ndirectory = "../outside"\n'
        (self.root / "otto.toml").write_text(text, encoding="utf-8")
        with self.assertRaises(LocatedError) as raised:
            load_workspace(self.root)
        self.assertIn("transitions.directory", str(raised.exception))
        # Symlinked declaration file is rejected at discovery.
        self.write_workspace(declarations={"note-set.toml": note_set()})
        target = self.root / "transitions" / "note-set.toml"
        target.unlink()
        target.write_text(note_set(), encoding="utf-8")
        link = self.root / "transitions" / "linked.toml"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        code, out, err = self.cli("transitions", "list")
        self.assertEqual(code, 1, out + err)
        self.assertIn("symlink", err)
        self.assertEqual(self.calls(), [])

    def test_refusal_aggregation_groups_roles_and_fix_never_applies(self):
        body = '''version = 1
name = "agg"
description = "Aggregate refusals"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
]
[state]
reader = "test.actor-state"
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = { arg = "record" }
[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["manager"]
source = "test/authority.md#agg"
[[guards]]
id = "gates"
rule = "test.two-gates"
inputs = {}
source = "test/source.md#gates"
[[guards]]
id = "ruling"
rule = "test.decision"
inputs = {}
source = "test/source.md#ruling"
[[effects]]
id = "repair"
rule = "test.fix"
purpose = "fix"
inputs = {}
[[effects]]
id = "set-note"
builtin = "set-field"
inputs = { target = { binding = "target" }, field = { literal = "Note" }, value = { literal = "ready" } }
'''
        self.write_workspace(declarations={"agg.toml": body})
        code, out, err = self.cli("transition", "agg", "ready", "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        for needle in ("gate-a", "gate-b", "needs-ruling", "orchestrator"):
            self.assertIn(needle, out)
        self.assertFalse((self.root / "fix.txt").exists())
        self.assertIn("**Note:** old", (self.root / "notes/ready.md").read_text(encoding="utf-8"))

    def test_fix_appears_in_dry_run_and_applies_when_clear(self):
        body = '''version = 1
name = "fixable"
description = "Fix then set"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
]
[state]
reader = "test.actor-state"
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = { arg = "record" }
[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["manager"]
source = "test/authority.md#fixable"
[[guards]]
id = "ready"
rule = "test.ready"
inputs = {}
source = "test/source.md#ready"
[[effects]]
id = "repair"
rule = "test.fix"
purpose = "fix"
inputs = {}
[[effects]]
id = "set-note"
builtin = "set-field"
inputs = { target = { binding = "target" }, field = { literal = "Note" }, value = { literal = "ready" } }
'''
        self.write_workspace(declarations={"fixable.toml": body})
        code, out, err = self.cli("transition", "--dry-run", "fixable", "ready", "--session", "sess-1")
        self.assertEqual(code, 0, out + err)
        self.assertIn("fix-form", out)
        self.assertFalse((self.root / "fix.txt").exists())
        code, out, err = self.cli("transition", "fixable", "ready", "--session", "sess-1")
        self.assertEqual(code, 0, out + err)
        self.assertTrue((self.root / "fix.txt").exists())
        # Reader ran once per invocation (dry + live = 2 so far).
        self.assertEqual(self.calls().count("reader"), 2)

    def test_legacy_string_stays_gate(self):
        body = note_set().replace('rule = "test.ready"', 'rule = "test.string-gate"')
        self.write_workspace(declarations={"note-set.toml": body})
        code, out, err = self.cli("transition", "note-set", "ready", "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        self.assertIn("plain string refusal", out)
        self.assertIn("gate:gate", out)

    def test_unknown_rule_and_wrong_shapes_refuse_before_writes(self):
        body = note_set().replace('rule = "test.ready"', 'rule = "test.nope"')
        self.write_workspace(declarations={"note-set.toml": body})
        code, out, err = self.cli("check")
        self.assertEqual(code, 1, out + err)
        self.assertIn("test.nope", out + err)
        code, out, err = self.cli("transition", "note-set", "ready", "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        self.assertIn("**Note:** old", (self.root / "notes/ready.md").read_text(encoding="utf-8"))
        # Wrong predicate return shape.
        body2 = note_set().replace('rule = "test.ready"', 'rule = "test.shape-pred"')
        (self.root / "transitions" / "note-set.toml").write_text(body2, encoding="utf-8")
        code, out, err = self.cli("transition", "note-set", "ready", "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        self.assertIn("predicate-shape", out)

    def test_registered_check_context_and_missing_pr_context(self):
        body = '''version = 1
name = "checked"
description = "Use a registered check"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
  { name = "base", type = "string", flags = ["--base"] },
  { name = "event", type = "string", flags = ["--event"] },
]
[state]
reader = "test.actor-state"
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = { arg = "record" }
[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["manager"]
source = "test/authority.md#checked"
[[guards]]
id = "pr"
check = "pr-proof"
context = { base = { arg = "base" }, event = { arg = "event" } }
source = "test/source.md#pr"
[[effects]]
id = "set-note"
builtin = "set-field"
inputs = { target = { binding = "target" }, field = { literal = "Note" }, value = { literal = "ready" } }
'''
        self.write_workspace(declarations={"checked.toml": body}, checks=True)
        code, out, err = self.cli("transition", "checked", "ready", "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        self.assertIn("base", out)
        code, out, err = self.cli("transition", "checked", "ready", "--session", "sess-1",
                                  "--base", "abc", "--event", "event.json")
        self.assertEqual(code, 0, out + err)

    def test_append_row_insert_retry_and_conflict(self):
        body = '''version = 1
name = "plan-post"
description = "Plan one Posts row"
arguments = [
  { name = "piece", type = "string", position = 1, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
  { name = "channel", type = "string", flags = ["--channel"], required = true },
  { name = "planned", type = "string", flags = ["--planned"], required = true },
]
[state]
reader = "test.actor-state"
[[bindings]]
name = "piece"
kind = "record"
record_kind = "note"
id = { arg = "piece" }
[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["manager"]
source = "test/authority.md#plan-post"
[[effects]]
id = "plan-row"
builtin = "append-row"
[effects.inputs]
owner = { binding = "piece" }
section = { literal = "Posts" }
header = { literal = ["Deliverable", "Channel", "Planned", "Status", "Approved by", "Link"] }
key_columns = { literal = ["Deliverable", "Channel", "Planned"] }
row = { Deliverable = { literal = "creative-work" }, Channel = { arg = "channel" }, Planned = { arg = "planned" }, Status = { literal = "planned" }, "Approved by" = { literal = "owner" }, Link = { literal = "-" } }
'''
        self.write_workspace(declarations={"plan-post.toml": body})
        code, out, err = self.cli("transition", "plan-post", "ready", "--session", "sess-1",
                                  "--channel", "other", "--planned", "2026-12-12")
        self.assertEqual(code, 0, out + err)
        text = (self.root / "notes/ready.md").read_text(encoding="utf-8")
        self.assertIn("| creative-work | other | 2026-12-12 | planned | owner | - |", text)
        code, out, err = self.cli("transition", "plan-post", "ready", "--session", "sess-1",
                                  "--channel", "other", "--planned", "2026-12-12")
        self.assertEqual(code, 0, out + err)
        self.assertIn("no-op", out)
        # Conflicting content under the same key refuses with zero writes.
        before = (self.root / "notes/ready.md").read_text(encoding="utf-8")
        hero = before.replace("owner | - |", "someone | - |", 1)
        (self.root / "notes/ready.md").write_text(hero, encoding="utf-8")
        code, out, err = self.cli("transition", "plan-post", "ready", "--session", "sess-1",
                                  "--channel", "other", "--planned", "2026-12-12")
        self.assertEqual(code, 1, out + err)
        self.assertIn("append-conflict", out)
        self.assertEqual((self.root / "notes/ready.md").read_text(encoding="utf-8"), hero)

    def test_confirmed_result_resumes_in_fresh_process(self):
        body = '''version = 1
name = "plan-claim"
description = "Post then record the board number"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "card", type = "string", position = 2, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
]
[state]
reader = "test.actor-state"
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = { arg = "record" }
[[bindings]]
name = "row"
kind = "row"
owner = "target"
section = "Tasks"
header = ["Task / outcome", "Progress"]
key_columns = ["Task / outcome"]
key = [{ arg = "card" }]
key_mode = "task-id"
[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["manager"]
source = "test/authority.md#plan-claim"
[[effects]]
id = "post"
rule = "test.post-issue"
inputs = {}
record = { target = "row", values = { Progress = { result = "post.number" } } }
'''
        self.write_workspace(declarations={"plan-claim.toml": body})
        (self.root / "crash-after-post").write_text("x", encoding="utf-8")

        def run_cli():
            env = dict(os.environ)
            env["PYTHONPATH"] = str(REPO) + os.pathsep + env.get("PYTHONPATH", "")
            script = ("import sys; sys.path.insert(0, %r);"
                      "from otto.cli import main;"
                      "raise SystemExit(main(['--root', %r, 'transition', 'plan-claim',"
                      " 'ready', 'PLAN-1', '--session', 'sess-1']))"
                      % (str(REPO), str(self.root)))
            return subprocess.run([sys.executable, "-c", script],
                                  capture_output=True, text=True, env=env)

        first = run_cli()
        self.assertNotEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual((self.root / "post-result.txt").read_text(encoding="utf-8"), "42")
        self.assertIn("| PLAN-1 do the thing | [ ] |",
                      (self.root / "notes/ready.md").read_text(encoding="utf-8"))
        (self.root / "crash-after-post").unlink()
        second = run_cli()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn("| PLAN-1 do the thing | 42 |",
                      (self.root / "notes/ready.md").read_text(encoding="utf-8"))
        self.assertEqual(self.calls().count("post-apply"), 1)

    def test_every_declared_builtin_resolves_through_builtins_module(self):
        # DT-3c: no DT-2 inline copies remain in declarations.py.
        from types import SimpleNamespace
        from unittest.mock import patch

        from otto import builtins as builtins_module
        from otto import declarations as declarations_module
        from otto.transitions import Effect as _Effect

        for helper in ("_row_transform_effect", "_set_record_field",
                       "_append_effect", "_append_resolve"):
            self.assertFalse(hasattr(declarations_module, helper), helper)
        fake = _Effect("fake", "change", lambda: False, lambda: None)
        seen_effects = []

        def fake_effect_for(name, *, root, workspace=None, bound, source="",
                            list_join=None, actor="otto"):
            seen_effects.append(name)
            return [fake]

        workspace = SimpleNamespace(root=self.root)
        with patch.object(builtins_module, "effect_for", fake_effect_for):
            for builtin in sorted(declarations_module.EFFECT_BUILTINS):
                made, _ = declarations_module._builtin_effects(
                    workspace, None, {"builtin": builtin}, {}, {}, "src")
                self.assertEqual(made, [fake])
        self.assertEqual(seen_effects, sorted(declarations_module.EFFECT_BUILTINS))
        self.assertEqual(set(seen_effects), set(builtins_module.EFFECT_BUILTINS))
        seen_guards = []

        def fake_guard(name, bound, source, actor=None, root=None):
            seen_guards.append(name)
            return []

        with patch.object(builtins_module, "guard", fake_guard):
            for builtin in sorted(declarations_module.GUARD_BUILTINS):
                self.assertEqual(
                    declarations_module._builtin_guard(builtin, {}, "src"), [])
        self.assertEqual(seen_guards, sorted(declarations_module.GUARD_BUILTINS))
        self.assertEqual(set(seen_guards), set(builtins_module.GUARD_BUILTINS))

    def test_builtin_guard_through_declaration(self):
        guard = ('[[guards]]\nid = "status-ok"\nbuiltin = "field-in"\n'
                 'inputs = { record = { binding = "target" }, '
                 'field = { literal = "Status" }, '
                 'values = { literal = ["proposed"] } }\n'
                 'source = "test/source.md#status"')
        body = note_set().replace(
            '[[guards]]\nid = "ready"\nrule = "test.ready"\ninputs = {}\n'
            'source = "test/source.md#ready"', guard)
        self.write_workspace(declarations={"note-set.toml": body})
        code, out, err = self.cli("transition", "note-set", "ready",
                                  "--session", "sess-1")
        self.assertEqual(code, 0, out + err)
        self.assertIn("**Note:** ready",
                      (self.root / "notes/ready.md").read_text(encoding="utf-8"))
        denied = body.replace('["proposed"]', '["active"]')
        (self.root / "transitions" / "note-set.toml").write_text(
            denied, encoding="utf-8")
        code, out, err = self.cli("transition", "note-set", "ready",
                                  "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        self.assertIn("field-in-denied", out)

    def test_compound_key_update_row_uses_shared_writer(self):
        (self.root / "notes" / "ready.md").write_text(POSTS_NOTE_MD,
                                                      encoding="utf-8")
        self.write_workspace(declarations={"post-row.toml": post_row()})
        code, out, err = self.cli("transition", "post-row", "ready",
                                  "--session", "sess-1")
        self.assertEqual(code, 0, out + err)
        text = (self.root / "notes" / "ready.md").read_text(encoding="utf-8")
        self.assertIn("| creative-work | scratch-x | 2026-12-11 | posted | POM | "
                      "https://example.invalid/x |", text)
        self.assertEqual(text.count("| approved |"), 3)
        code, out, err = self.cli("transition", "post-row", "ready",
                                  "--session", "sess-1")
        self.assertEqual(code, 0, out + err)
        self.assertIn("no-op", out)

    def test_compound_key_update_row_refuses_intervening_edit(self):
        (self.root / "notes" / "ready.md").write_text(POSTS_NOTE_MD,
                                                      encoding="utf-8")
        self.write_workspace(declarations={
            "post-row.toml": post_row(extra_effect=EDIT_STATUS_EFFECT)})
        code, out, err = self.cli("transition", "post-row", "ready",
                                  "--session", "sess-1")
        self.assertEqual(code, 1, out + err)
        self.assertIn("application failed", out + err)
        text = (self.root / "notes" / "ready.md").read_text(encoding="utf-8")
        self.assertIn("| creative-work | scratch-x | 2026-12-11 | withdrawn |",
                      text)
        self.assertNotIn("posted", text)
        self.assertNotIn("https://example.invalid/x", text)

    def test_config_directory_rules_validation(self):
        # Directory-only needs no adapter.
        text = BASE_TOML + '[transitions]\ndirectory = "transitions"\n'
        (self.root / "otto.toml").write_text(text, encoding="utf-8")
        ws = load_workspace(self.root)
        self.assertEqual(ws.config.transitions.directory, "transitions")
        self.assertIsNone(ws.config.transitions.register)
        # rules alone is not an opt-in.
        text = (BASE_TOML + '[adapters]\nmodule = "adapter.py"\n'
                '[transitions]\nrules = "register_rules"\n')
        (self.root / "otto.toml").write_text(text, encoding="utf-8")
        (self.root / "adapter.py").write_text("def register_rules(w):\n    return None\n", encoding="utf-8")
        with self.assertRaises(LocatedError) as raised:
            load_workspace(self.root)
        self.assertIn("missing required key", str(raised.exception))
        # A bare rules name without an adapter is refused.
        text = BASE_TOML + '[transitions]\ndirectory = "transitions"\nrules = "register_rules"\n'
        (self.root / "otto.toml").write_text(text, encoding="utf-8")
        with self.assertRaises(LocatedError) as raised:
            load_workspace(self.root)
        self.assertIn("adapters.module", str(raised.exception))
        # A packaged rules factory needs no workspace adapter.
        text = (BASE_TOML + '[boards.types]\nRESERVE = "Reserve a slot."\n'
                '[transitions]\ndirectory = "transitions"\nrules = "packaged:dispatch"\n')
        (self.root / "otto.toml").write_text(text, encoding="utf-8")
        ws = load_workspace(self.root)
        self.assertIsNone(ws.config.adapters)
        self.assertIsNone(ws.config.transitions.rules)
        self.assertEqual(ws.config.transitions.packaged, "dispatch")
        # A workspace that declares dispatch loads with no adapter module.
        manifest = self.root / "transitions" / "dispatch" / "manifest.toml"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text((REPO / "tests/fixtures/task_dispatch/td-7/manifest.toml"
                             ).read_text(encoding="utf-8"), encoding="utf-8")
        (self.root / "otto.toml").write_text(
            text + '[dispatch]\nmanifest = "transitions/dispatch/manifest.toml"\n',
            encoding="utf-8")
        ws = load_workspace(self.root)
        self.assertEqual(ws.config.dispatch.manifest, "transitions/dispatch/manifest.toml")
        # An unknown packaged factory is a located refusal, not a silent pass.
        (self.root / "otto.toml").write_text(
            BASE_TOML + '[transitions]\ndirectory = "transitions"\nrules = "packaged:missing"\n',
            encoding="utf-8")
        with self.assertRaises(LocatedError) as raised:
            load_workspace(self.root)
        self.assertIn("unknown packaged rules factory", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
