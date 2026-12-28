"""SP-2: the Turn-1 permission block, its comms join and the ``PASSIVE-FLAG``.

Behavioural fixtures, not implementation tests: the four-line block and its
outcome-word-first order, the byte-identical envelope for a workspace that
declares no ledger, the **resolved** escalation that joins the comms side and a
miss that is reported as missing rather than guessed, the write-ahead flag store
(one line per act, deduplicated on retry, recovered after an interrupted write),
the once-a-day digest roll-up and the ``interrupt`` refusal outside the gates.
"""
import subprocess
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

from otto.core.workspace import CommsBinding, CommsConfig, CommsLine
from otto.packs.boards.correspondence import resolve_declared_line
from otto.permissions import (DigestStore, ESCALATION_KIND, FLAG_ID_LENGTH, FlagStore,
                              PermissionError, escalation_for, flag_for_act, flag_id,
                              flags_for_day, packaged_permissions, parse_source,
                              permission_block, permission_block_for, render_digest)
from otto.runtime.brief import _render_layer_envelope

ROOT = Path(__file__).resolve().parents[1]
LEDGER_PATH = ".otto/permissions.toml"
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)

BLOCK_LEDGER = """\
schema = 1
default = "ask_lead"

[[rules]]
id = "worker-core"
actor = "worker"
action = "*"
decision = "go"
notify = "silent"

[[rules]]
id = "worker-guidance"
actor = "worker"
action = "guidance.change"
decision = "ask_lead"
notify = "silent"

[[rules]]
id = "worker-machinery"
actor = "worker"
action = "machinery.*"
decision = "go"
notify = "daily_flag"

[[rules]]
id = "worker-fleet"
actor = "worker"
action = "fleet.*"
decision = "go"
notify = "daily_flag"

[[rules]]
id = "gate-spend"
actor = "*"
action = "spend.*"
decision = "owner_only"
notify = "interrupt"
"""


def _comms(role="worker", line_to="lead", purpose="ask", name="escalate",
           line_board="banodoco/otto#174", own_board="banodoco/otto#176"):
    """A real ``CommsConfig``: one declared line and its two bound role boards."""
    lines = {role: (CommsLine(name=name, to=line_to, purpose=purpose, tier="lead",
                              when="when an ask_* act is reached"),)}
    bindings = {
        f"{role}-a": CommsBinding(assignment=f"{role}-a", role=role, board=own_board),
        "lead-a": CommsBinding(assignment="lead-a", role=line_to, board=line_board),
    }
    return CommsConfig(lines=lines, bindings=bindings)


def _resolver(config, role="worker"):
    """The comms side's own resolver, bound exactly as ``otto launch`` binds it."""
    return lambda name: resolve_declared_line(name, config=config, role=role)


class BlockTests(unittest.TestCase):
    def ledger(self, text=BLOCK_LEDGER):
        return parse_source(text)

    def test_the_block_renders_four_lines_outcome_word_first(self):
        config = _comms()
        text = permission_block(self.ledger(), actor="worker",
                                escalation=escalation_for(
                                    self.ledger(), actor="worker", config=config,
                                    resolve=_resolver(config)))
        lines = text.rstrip("\n").splitlines()
        self.assertEqual(len(lines), 4)
        for line, outcome in zip(lines, ("GO", "ACT+FLAG", "ESCALATE", "NO-GO")):
            self.assertTrue(line.startswith(f"- **{outcome}**"), line)

    def test_each_outcome_word_appears_for_a_ledger_that_declares_it(self):
        text = permission_block(self.ledger(), actor="worker")
        for outcome in ("GO", "ACT+FLAG", "ESCALATE", "NO-GO"):
            self.assertIn(f"**{outcome}**", text)

    def test_the_go_line_is_a_compact_pointer_not_a_restatement(self):
        text = permission_block(self.ledger(), actor="worker", commit="abc123")
        go_line = text.splitlines()[0]
        self.assertIn("otto permissions show", go_line)
        self.assertIn("abc123", go_line)
        # The GO line summarises; it never enumerates the ledger's rules.
        for rule in self.ledger().rules:
            self.assertNotIn(rule.id, go_line)

    def test_the_escalation_names_the_resolved_recipient_and_prints_the_command(self):
        config = _comms()
        escalation = escalation_for(self.ledger(), actor="worker", config=config,
                                    resolve=_resolver(config))
        self.assertTrue(escalation.resolved)
        self.assertEqual((escalation.recipient, escalation.destination),
                         ("lead", "banodoco/otto#174"))
        text = permission_block(self.ledger(), actor="worker", escalation=escalation)
        escalate = [line for line in text.splitlines() if "**ESCALATE**" in line][0]
        self.assertIn("`lead`", escalate)
        self.assertIn("banodoco/otto#174", escalate)
        self.assertIn("otto comms send escalate --kind REQUEST --body-file", escalate)
        self.assertEqual(escalation.kind, ESCALATION_KIND)

    def test_a_missing_binding_is_reported_missing_and_never_authorizes_an_act(self):
        config = CommsConfig(lines=_comms().lines, bindings={})   # declared, but unbound
        escalation = escalation_for(self.ledger(), actor="worker", config=config,
                                    resolve=_resolver(config))
        self.assertFalse(escalation.resolved)
        self.assertIn("binds to no board", escalation.reason)
        text = permission_block(self.ledger(), actor="worker", escalation=escalation)
        escalate = [line for line in text.splitlines() if "**ESCALATE**" in line][0]
        self.assertIn("unresolved", escalate)
        self.assertIn("never authorizes the act", escalate)
        self.assertNotIn("otto comms send", escalate)

    def test_a_role_declaring_no_escalating_line_is_reported_missing(self):
        config = CommsConfig(lines={}, bindings={})
        escalation = escalation_for(self.ledger(), actor="worker", config=config,
                                    resolve=_resolver(config))
        self.assertFalse(escalation.resolved)
        self.assertIn("declares no escalating line", escalation.reason)

    def test_a_session_with_no_bound_resolver_is_reported_missing(self):
        escalation = escalation_for(self.ledger(), actor="worker",
                                    config=_comms(), resolve=None)
        self.assertFalse(escalation.resolved)
        self.assertIn("no comms resolver", escalation.reason)

    def test_a_role_with_no_escalating_act_renders_none_declared(self):
        ledger = parse_source("""\
schema = 1
default = "ask_lead"

[[rules]]
id = "owner-core"
actor = "owner"
action = "*"
decision = "go"
notify = "silent"
""")
        self.assertIsNone(escalation_for(ledger, actor="owner", config=_comms()))
        text = permission_block(ledger, actor="owner")
        self.assertIn("**ESCALATE**", text)
        self.assertIn("none declared", text)

    def test_an_unenrolled_workspace_renders_no_block_and_the_same_envelope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "otto.toml").write_text(
                'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n',
                encoding="utf-8")
            self.assertIsNone(permission_block_for(root, actor="worker"))

    def test_the_envelope_is_byte_identical_when_no_block_is_passed(self):
        kwargs = dict(role="worker", route="N", worktree="/tmp/wt", branch="task/x",
                      repo_dir=ROOT, base_sha="0" * 40, standing_grant=None,
                      lead_board="banodoco/otto#174", rulings=(), board="banodoco/otto#176",
                      lane=None, model="m", directory_rows=(), delivery_state=None,
                      held=(), inbox_block=None)
        without = _render_layer_envelope(**kwargs)
        explicit_none = _render_layer_envelope(**kwargs, permission_block=None)
        with_block = _render_layer_envelope(**kwargs, permission_block="- **GO** — x\n")
        self.assertEqual(without, explicit_none)
        self.assertNotIn("**GO** —", without)
        self.assertIn("**GO** — x", with_block)

    def test_the_block_renders_beside_the_comms_lines(self):
        kwargs = dict(role="worker", route="N", worktree="/tmp/wt", branch="task/x",
                      repo_dir=ROOT, base_sha="0" * 40, standing_grant=None,
                      lead_board="banodoco/otto#174", rulings=(), board="banodoco/otto#176",
                      lane=None, model="m", delivery_state=None, held=(), inbox_block=None,
                      directory_rows=[{"role": "lead", "board": "banodoco/otto#174"}])
        envelope = _render_layer_envelope(**kwargs, permission_block="- **GO** — x\n")
        self.assertLess(envelope.index("- **GO** — x"), envelope.index("Who you can message"))


class FlagTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = FlagStore(Path(self._tmp.name) / "flags.jsonl")
        self.ledger = packaged_permissions()

    def test_only_a_daily_flag_act_flags(self):
        flag = flag_for_act(self.ledger, actor="chairman", action="machinery.repair",
                            undo="revert #000000000000", ref="https://example.invalid/1")
        self.assertEqual(flag.rule, "chairman-machinery")
        self.assertEqual(len(flag.id), FLAG_ID_LENGTH)

    def test_a_go_silent_act_writes_no_flag_at_all(self):
        with self.assertRaises(PermissionError) as caught:
            flag_for_act(self.ledger, actor="worker", action="board.post",
                         undo="revert #1", ref="https://example.invalid/1")
        self.assertIn("PASSIVE-FLAG", str(caught.exception))
        self.assertEqual(self.store.entries(), ())

    def test_a_no_go_act_is_refused_rather_than_silently_flagged(self):
        with self.assertRaises(PermissionError):
            flag_for_act(self.ledger, actor="worker", action="spend.commit",
                         undo="revert #1", ref="https://example.invalid/1")

    def test_the_flag_line_carries_the_six_pipe_separated_fields(self):
        flag = flag_for_act(self.ledger, actor="chairman", action="machinery.repair",
                            undo="revert #abc", ref="https://example.invalid/9",
                            id="deadbeefcafe")
        self.assertEqual(flag.line(),
                         "id=deadbeefcafe | rule=chairman-machinery | actor=chairman | "
                         "action=machinery.repair | undo=revert #abc | "
                         "ref=https://example.invalid/9")

    def test_the_flag_id_is_stable_for_one_act(self):
        first = flag_for_act(self.ledger, actor="chairman", action="fleet.lifecycle",
                             undo="revert #1", ref="https://example.invalid/1")
        second = flag_for_act(self.ledger, actor="chairman", action="fleet.lifecycle",
                              undo="revert #1", ref="https://example.invalid/1")
        self.assertEqual(first.id, second.id)
        self.assertEqual(first.id, flag_id(rule="chairman-fleet", actor="chairman",
                                           action="fleet.lifecycle", undo="revert #1",
                                           ref="https://example.invalid/1"))

    def test_exactly_one_line_is_written_per_act_and_a_retry_is_a_duplicate(self):
        flag = flag_for_act(self.ledger, actor="chairman", action="machinery.repair",
                            undo="revert #1", ref="https://example.invalid/1")
        status, first = self.store.record(flag)
        self.assertEqual(status, "new")
        self.store.mark_posted(first.id)
        status, second = self.store.record(flag)
        self.assertEqual(status, "duplicate")
        self.assertTrue(second.posted)
        self.assertEqual(len(self.store.entries()), 1)

    def test_an_interrupted_write_is_recovered_rather_than_lost(self):
        flag = flag_for_act(self.ledger, actor="chairman", action="machinery.repair",
                            undo="revert #1", ref="https://example.invalid/1")
        self.store._append(flag)          # written, but the post never happened
        status, recovered = self.store.record(flag)
        self.assertEqual(status, "recovered")
        self.assertFalse(recovered.posted)
        self.assertEqual(len(self.store.entries()), 1)
        self.store.mark_posted(recovered.id)
        self.assertTrue(self.store.get(flag.id).posted)

    def test_two_acts_roll_into_one_digest_entry_never_two(self):
        acts = [flag_for_act(self.ledger, actor="chairman", action="machinery.repair",
                             undo="revert #1", ref="https://example.invalid/1"),
                flag_for_act(self.ledger, actor="chairman", action="fleet.lifecycle",
                             undo="revert #2", ref="https://example.invalid/2")]
        text = render_digest(acts, day="2026-12-23")
        self.assertIn("2 flagged acts", text)
        for act in acts:
            self.assertIn(act.line(), text)
        digests = DigestStore(Path(self._tmp.name) / "digests.jsonl")
        from otto.permissions import digest_id

        identifier = digest_id("2026-12-23", acts)
        self.assertTrue(digests.record_digest(identifier, day="2026-12-23"))
        self.assertFalse(digests.record_digest(identifier, day="2026-12-23"))

    def test_a_days_flags_are_deduplicated_by_stable_id(self):
        flag = flag_for_act(self.ledger, actor="chairman", action="machinery.repair",
                            undo="revert #1", ref="https://example.invalid/1")
        self.store.record(flag)
        self.store.record(flag)
        day = flag.created[:10]
        self.assertEqual(len(flags_for_day(self.store.entries(), day=day)), 1)
        self.assertEqual(flags_for_day(self.store.entries(), day="1999-01-01"), ())

    def test_interrupt_outside_the_gates_is_refused(self):
        with self.assertRaises(PermissionError) as caught:
            parse_source("""\
schema = 1
default = "ask_lead"

[[rules]]
id = "worker-loud"
actor = "worker"
action = "board.post"
decision = "go"
notify = "interrupt"
""")
        self.assertIn("reserved for the four gates", str(caught.exception))


class CliTests(unittest.TestCase):
    """The ``otto permissions flag|digest`` surface, end to end."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "otto.toml").write_text(
            'version = 1\npermissions = ".otto/permissions.toml"\n'
            '[workspace]\nname = "example"\nskill_namespace = "example-"\n',
            encoding="utf-8")
        (self.root / ".otto").mkdir()
        (self.root / ".otto" / "permissions.toml").write_text(
            BLOCK_LEDGER.replace('actor = "worker"', 'actor = "chairman"')
                        .replace('id = "worker-', 'id = "chairman-'),
            encoding="utf-8")

    def invoke(self, *args):
        from otto.cli import main

        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(["--root", str(self.root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue() + stderr.getvalue()

    def test_flag_writes_one_line_and_a_rerun_is_a_duplicate(self):
        args = ("permissions", "flag", "--actor", "chairman", "--action", "machinery.repair",
                "--undo", "revert #1", "--ref", "https://example.invalid/1")
        status, out = self.invoke(*args)
        self.assertEqual(status, 0, out)
        self.assertIn("id=", out)
        self.assertIn("rule=chairman-machinery", out)
        status, out = self.invoke(*args)
        self.assertEqual(status, 0, out)
        self.assertIn("duplicate", out)
        store = FlagStore(self.root / ".otto" / "flags.jsonl")
        self.assertEqual(len(store.entries()), 1)
        self.assertTrue(store.entries()[0].posted)

    def test_flag_refuses_a_go_silent_act(self):
        status, out = self.invoke("permissions", "flag", "--actor", "chairman",
                                  "--action", "board.post", "--undo", "revert #1",
                                  "--ref", "https://example.invalid/1")
        self.assertEqual(status, 1)
        self.assertIn("PASSIVE-FLAG", out)
        self.assertFalse((self.root / ".otto" / "flags.jsonl").exists())

    def test_digest_rolls_the_days_flags_into_one_entry(self):
        for action in ("machinery.repair", "fleet.lifecycle"):
            self.invoke("permissions", "flag", "--actor", "chairman", "--action", action,
                        "--undo", f"revert #{action}", "--ref", "https://example.invalid/1")
        status, out = self.invoke("permissions", "digest", "--day", "1999-01-01")
        self.assertEqual(status, 0, out)
        today = datetime.now(timezone.utc).date().isoformat()
        status, out = self.invoke("permissions", "digest", "--day", today)
        self.assertEqual(status, 0, out)
        self.assertIn("2 flagged acts", out)
        status, out = self.invoke("permissions", "digest", "--day", today)
        self.assertEqual(status, 0, out)
        self.assertIn("duplicate", out)
        self.assertEqual(len((self.root / ".otto" / "digests.jsonl").read_text().splitlines()), 1)


class LaunchTests(unittest.TestCase):
    """The block reaches the live Turn-1 brief through the real launch path."""

    def test_an_enrolled_workspace_launch_carries_the_block(self):
        import io

        from otto.runtime.launch import launch_role

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            workspace.mkdir()
            (workspace / "otto.toml").write_text(
                'version = 1\npermissions = ".otto/permissions.toml"\n'
                '[workspace]\nname = "example"\nskill_namespace = "example-"\n',
                encoding="utf-8")
            (workspace / ".otto").mkdir()
            (workspace / ".otto" / "permissions.toml").write_text(BLOCK_LEDGER,
                                                                  encoding="utf-8")
            profile = root / "host-profile.toml"
            profile.write_text('schema = "otto-host-profile/1"\ndefault_backend = "manual"\n'
                               'fallback = "allow"\n', encoding="utf-8")
            payload = launch_role(
                role="worker", target="banodoco/otto#176", workspace=workspace,
                workspace_name="example", backend="manual", profile_path=profile,
                state_dir=root / "state", stream=io.StringIO())
            self.assertTrue(payload["ok"], payload["reasons"])
            self.assertIn("- **GO** —", payload["launch_text"])
            self.assertIn("- **ESCALATE** —", payload["launch_text"])


class CheckoutTests(unittest.TestCase):
    """The block is read from the committed ledger, never the dirty tree."""

    def test_the_block_reads_the_committed_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._git(repo, "init", "-q")
            self._git(repo, "config", "user.email", "fixture@example.invalid")
            self._git(repo, "config", "user.name", "Fixture")
            (repo / "otto.toml").write_text(
                'version = 1\npermissions = ".otto/permissions.toml"\n'
                '[workspace]\nname = "example"\nskill_namespace = "example-"\n',
                encoding="utf-8")
            (repo / ".otto").mkdir()
            (repo / ".otto" / "permissions.toml").write_text(BLOCK_LEDGER, encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-qm", "ledger")
            self._git(repo, "branch", "-M", "main")
            self._git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
            block = permission_block_for(repo, actor="worker")
            self.assertIn("**GO**", block)
            # A dirty widening is not read: the committed ledger still governs.
            (repo / ".otto" / "permissions.toml").write_text(
                BLOCK_LEDGER.replace('decision = "owner_only"', 'decision = "go"'),
                encoding="utf-8")
            self.assertEqual(permission_block_for(repo, actor="worker"), block)

    @staticmethod
    def _git(repo, *args):
        subprocess.run(["git", "-C", str(repo), *args], check=True,
                       capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
