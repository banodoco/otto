"""SP-1: the standing-permission ledger, its trusted reader and strict resolver.

Behavioural fixtures, not implementation tests: the strict order and its
deterministic tie-break, the two clean missing-ledger cases, the trusted-source
read that a dirty tree or a moved ref cannot widen, expiry, ceilings, the
temporary ``supersedes`` grant, the four gates, and the refusal of anything
outside the declared vocabularies.
"""
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from otto.permissions import (ACTION_SET, ACTIONS, ASK_CHAIRMAN, ASK_LEAD, DECISIONS,
                              DENY, GATES, GO, NOTIFIES, OWNER_ONLY, ROLES, SILENT,
                              INTERRUPT, DAILY_FLAG, PermissionError, declaration_source,
                              load_permissions, load_workspace_permissions, main,
                              owner_only_gates, packaged_permissions, parse_permissions,
                              parse_source, permissions_path, read_source_permissions,
                              who_decides_what)

ROOT = Path(__file__).resolve().parents[1]
LEDGER_PATH = ".otto/permissions.toml"
NOW = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)


def _ledger(body, default='ask_lead'):
    return parse_source(f'schema = 1\ndefault = "{default}"\n' + textwrap.dedent(body))


#: A ledger that exercises every field: a broad ``go``, a stricter specific
#: rule, an ``owner_only`` gate, a ``deny`` and a temporary bounded grant.
RICH = """
[[rules]]
id = "worker-core"
actor = "worker"
action = "*"
decision = "go"
notify = "silent"

[[rules]]
id = "worker-publish"
actor = "worker"
action = "publication.*"
decision = "ask_lead"
notify = "silent"

[[rules]]
id = "worker-gate"
actor = "worker"
action = "security.*"
decision = "owner_only"
notify = "silent"

[[rules]]
id = "worker-denied"
actor = "worker"
action = "fleet.lifecycle"
decision = "deny"
notify = "silent"

[[rules]]
id = "chairman-machinery"
actor = "chairman"
action = "machinery.*"
decision = "go"
notify = "daily_flag"
"""


class ParseTests(unittest.TestCase):
    def test_unknown_top_level_field_is_refused(self):
        with self.assertRaises(PermissionError):
            parse_permissions({"schema": 1, "rules": [], "extra": 1})

    def test_unknown_schema_is_refused(self):
        with self.assertRaises(PermissionError):
            parse_permissions({"schema": 2, "rules": []})

    def test_default_outside_decisions_is_refused(self):
        with self.assertRaises(PermissionError):
            parse_permissions({"schema": 1, "default": "maybe", "rules": []})

    def test_unknown_rule_field_is_refused(self):
        with self.assertRaises(PermissionError):
            parse_permissions({"rules": [
                {"id": "a", "actor": "worker", "action": "*", "decision": "go",
                 "notify": "silent", "extra": 1}]})

    def test_missing_required_field_is_refused(self):
        with self.assertRaises(PermissionError):
            parse_permissions({"rules": [
                {"id": "a", "actor": "worker", "action": "*", "decision": "go"}]})

    def test_duplicate_rule_id_is_refused(self):
        rule = {"id": "a", "actor": "worker", "action": "*", "decision": "go",
                "notify": "silent"}
        with self.assertRaises(PermissionError):
            parse_permissions({"rules": [rule, dict(rule)]})

    def test_action_outside_the_vocabulary_is_refused(self):
        with self.assertRaises(PermissionError):
            parse_permissions({"rules": [
                {"id": "a", "actor": "worker", "action": "no.such.action",
                 "decision": "go", "notify": "silent"}]})

    def test_actor_outside_the_role_vocabulary_is_refused(self):
        with self.assertRaises(PermissionError):
            parse_permissions({"rules": [
                {"id": "a", "actor": "intern", "action": "*", "decision": "go",
                 "notify": "silent"}]})

    def test_fourth_notify_is_refused(self):
        with self.assertRaises(PermissionError):
            parse_permissions({"rules": [
                {"id": "a", "actor": "worker", "action": "*", "decision": "go",
                 "notify": "shout"}]})

    def test_interrupt_is_reserved_for_the_gates(self):
        with self.assertRaises(PermissionError):
            parse_permissions({"rules": [
                {"id": "a", "actor": "worker", "action": "board.*",
                 "decision": "go", "notify": "interrupt"}]})

    def test_a_bad_timestamp_is_refused(self):
        with self.assertRaises(PermissionError):
            parse_permissions({"rules": [
                {"id": "a", "actor": "worker", "action": "*", "decision": "go",
                 "notify": "silent", "expires": "soon"}]})


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.ledger = _ledger(RICH)

    def test_strictest_decision_wins(self):
        # deny > owner_only > ask_lead > go, over one matching (actor, action).
        self.assertEqual(self.ledger.resolve("worker", "fleet.lifecycle").decision, DENY)
        self.assertEqual(self.ledger.resolve("worker", "security.iam").decision, OWNER_ONLY)
        self.assertEqual(self.ledger.resolve("worker", "publication.release").decision, ASK_LEAD)
        self.assertEqual(self.ledger.resolve("worker", "board.post").decision, GO)

    def test_deny_is_refused_even_where_a_go_also_matches(self):
        # worker-core (go, *) and worker-denied (deny) both match; the refusal wins.
        decision = self.ledger.resolve("worker", "fleet.lifecycle")
        self.assertEqual(decision.outcome, "NO-GO")
        self.assertEqual(decision.rule, "worker-denied")

    def test_two_equal_rules_name_the_same_rule_on_every_run(self):
        ledger = _ledger("""
            [[rules]]
            id = "zeta"
            actor = "worker"
            action = "board.*"
            decision = "go"
            notify = "silent"

            [[rules]]
            id = "alpha"
            actor = "worker"
            action = "board.*"
            decision = "go"
            notify = "silent"
        """)
        ids = {ledger.resolve("worker", "board.post").rule for _ in range(20)}
        self.assertEqual(ids, {"zeta"})  # declaration order, then id

    def test_a_more_specific_globs_flag_wins_a_tie(self):
        ledger = _ledger("""
            [[rules]]
            id = "core"
            actor = "lead"
            action = "*"
            decision = "go"
            notify = "silent"

            [[rules]]
            id = "guidance"
            actor = "lead"
            action = "guidance.change"
            decision = "go"
            notify = "daily_flag"
        """)
        decision = ledger.resolve("lead", "guidance.change")
        self.assertEqual(decision.rule, "guidance")
        self.assertTrue(decision.is_flag)

    def test_action_outside_the_vocabulary_is_refused_at_resolve(self):
        with self.assertRaises(PermissionError):
            self.ledger.resolve("worker", "not.an.action")

    def test_a_recognised_action_no_rule_matches_reads_the_default(self):
        # A recognised action no rule matches reads the declared default, not a guess.
        ledger = _ledger("""
            [[rules]]
            id = "orch-only"
            actor = "orchestrator"
            action = "lane.*"
            decision = "go"
            notify = "silent"
        """, default="ask_lead")
        decision = ledger.resolve("worker", "board.post")
        self.assertEqual(decision.decision, ASK_LEAD)
        self.assertEqual(decision.rule, "(default)")

    def test_two_actors_resolve_one_action_differently(self):
        # The chairman's own ask resolves to go; the worker's escalates.
        self.assertEqual(self.ledger.resolve("worker", "publication.release").outcome,
                         "ESCALATE")
        self.assertEqual(self.ledger.resolve("chairman", "publication.release").outcome,
                         "ACT+FLAG")

    def test_only_a_daily_flag_act_flags(self):
        self.assertTrue(self.ledger.resolve("chairman", "machinery.repair").is_flag)
        self.assertFalse(self.ledger.resolve("worker", "board.post").is_flag)

    def test_ask_addressed_to_the_own_level_or_below_is_not_an_escalation(self):
        ledger = _ledger("""
            [[rules]]
            id = "ask-lead"
            actor = "*"
            action = "repo.pr.merge"
            decision = "ask_lead"
            notify = "silent"
        """)
        # A worker escalates; a lead resolves its own ask to go + daily_flag.
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").outcome, "ESCALATE")
        lead = ledger.resolve("lead", "repo.pr.merge")
        self.assertEqual(lead.decision, GO)
        self.assertEqual(lead.notify, DAILY_FLAG)
        chairman = ledger.resolve("chairman", "repo.pr.merge")
        self.assertEqual(chairman.decision, GO)

    def test_a_lower_roles_rule_never_constrains_a_higher_role(self):
        # worker-denied is scoped to the worker; a chairman is untouched by it.
        self.assertEqual(self.ledger.resolve("chairman", "fleet.lifecycle").decision, GO)

    def test_an_expired_rule_cannot_govern(self):
        ledger = _ledger("""
            [[rules]]
            id = "temp"
            actor = "worker"
            action = "board.post"
            decision = "go"
            notify = "silent"
            expires = "2026-12-22T23:59:59+00:00"
        """, default="ask_lead")
        before = ledger.resolve("worker", "board.post", at=NOW - timedelta(days=1))
        self.assertEqual(before.rule, "temp")
        self.assertEqual(before.decision, GO)
        after = ledger.resolve("worker", "board.post", at=NOW)
        self.assertEqual(after.rule, "(default)")
        self.assertEqual(after.decision, ASK_LEAD)

    def test_a_bounded_grant_cannot_exceed_its_ceiling(self):
        ledger = _ledger("""
            [[rules]]
            id = "core"
            actor = "worker"
            action = "*"
            decision = "go"
            notify = "silent"

            [[rules]]
            id = "temp"
            actor = "worker"
            action = "spend.commit"
            decision = "go"
            notify = "daily_flag"
            ceiling = 100
        """)
        inside = ledger.resolve("worker", "spend.commit", amount=100)
        self.assertEqual(inside.rule, "temp")
        outside = ledger.resolve("worker", "spend.commit", amount=101)
        self.assertEqual(outside.rule, "core")

    def test_a_superseding_grant_hides_only_the_rule_it_names(self):
        ledger = _ledger("""
            [[rules]]
            id = "core"
            actor = "worker"
            action = "*"
            decision = "ask_lead"
            notify = "silent"

            [[rules]]
            id = "other"
            actor = "worker"
            action = "board.post"
            decision = "deny"
            notify = "silent"

            [[rules]]
            id = "temp"
            actor = "worker"
            action = "board.post"
            decision = "go"
            notify = "daily_flag"
            supersedes = "core"
            expires = "2026-12-24T00:00:00+00:00"
        """)
        # The grant hides `core`; `other` (a deny on the same action) still governs.
        self.assertEqual(ledger.resolve("worker", "board.post", at=NOW).rule, "other")
        self.assertEqual(ledger.resolve("worker", "board.post",
                                        at=NOW + timedelta(days=2)).rule, "other")

    def test_a_superseding_grant_is_scoped_to_the_act_it_covers(self):
        ledger = _ledger("""
            [[rules]]
            id = "core"
            actor = "worker"
            action = "*"
            decision = "go"
            notify = "silent"

            [[rules]]
            id = "temp"
            actor = "worker"
            action = "board.post"
            decision = "go"
            notify = "daily_flag"
            supersedes = "core"
            expires = "2026-12-24T00:00:00+00:00"
        """)
        # Inside the grant's scope it governs and hides `core`.
        inside = ledger.resolve("worker", "board.post", at=NOW)
        self.assertEqual(inside.rule, "temp")
        self.assertEqual(inside.outcome, "ACT+FLAG")
        # Outside the grant's scope `core` is NOT hidden: the base rule governs,
        # not the declared default.
        outside = ledger.resolve("worker", "repo.pr.merge", at=NOW)
        self.assertEqual(outside.rule, "core")
        self.assertEqual(outside.decision, GO)

    def test_a_grant_over_its_ceiling_neither_matches_nor_hides_the_base(self):
        ledger = _ledger("""
            [[rules]]
            id = "core"
            actor = "worker"
            action = "*"
            decision = "go"
            notify = "silent"

            [[rules]]
            id = "temp"
            actor = "worker"
            action = "spend.commit"
            decision = "go"
            notify = "daily_flag"
            ceiling = 100
            supersedes = "core"
            expires = "2026-12-24T00:00:00+00:00"
        """)
        inside = ledger.resolve("worker", "spend.commit", amount=100, at=NOW)
        self.assertEqual(inside.rule, "temp")
        over = ledger.resolve("worker", "spend.commit", amount=200, at=NOW)
        self.assertEqual(over.rule, "core")

    def test_a_superseding_grant_restores_the_base_rule_on_expiry(self):
        ledger = _ledger("""
            [[rules]]
            id = "core"
            actor = "worker"
            action = "board.post"
            decision = "ask_lead"
            notify = "silent"

            [[rules]]
            id = "temp"
            actor = "worker"
            action = "board.post"
            decision = "go"
            notify = "daily_flag"
            supersedes = "core"
            expires = "2026-12-23T00:30:00+00:00"
        """)
        live = ledger.resolve("worker", "board.post", at=NOW)
        self.assertEqual(live.rule, "temp")
        self.assertEqual(live.outcome, "ACT+FLAG")
        lapsed = ledger.resolve("worker", "board.post", at=NOW + timedelta(hours=1))
        self.assertEqual(lapsed.rule, "core")
        self.assertEqual(lapsed.decision, ASK_LEAD)

    def test_a_grant_may_never_supersede_a_deny_or_owner_only(self):
        for target in ("deny", "owner_only"):
            with self.assertRaises(PermissionError):
                _ledger(f"""
                    [[rules]]
                    id = "base"
                    actor = "worker"
                    action = "security.iam"
                    decision = "{target}"
                    notify = "silent"

                    [[rules]]
                    id = "temp"
                    actor = "worker"
                    action = "security.iam"
                    decision = "go"
                    notify = "daily_flag"
                    supersedes = "base"
                """)

    def test_a_grant_superseding_an_unknown_rule_is_refused(self):
        with self.assertRaises(PermissionError):
            _ledger("""
                [[rules]]
                id = "temp"
                actor = "worker"
                action = "board.post"
                decision = "go"
                notify = "silent"
                supersedes = "ghost"
            """)


class PackagedDefaultTests(unittest.TestCase):
    def setUp(self):
        self.ledger = packaged_permissions()

    def test_the_pyramid_is_nested_low_to_high(self):
        self.assertEqual(ROLES, ("worker", "orchestrator", "lead", "chairman", "owner"))

    def test_owner_only_appears_at_exactly_the_four_gates(self):
        gates = owner_only_gates(self.ledger)
        expected = ("spend.*", "billing.*", "security.*", "publication.*",
                    "deletion.*", "flag.*")
        self.assertEqual(gates, expected)
        self.assertEqual(len(GATES), 4)

    def test_no_non_gate_action_is_owner_only(self):
        for rule in self.ledger.rules:
            if rule.decision == OWNER_ONLY:
                self.assertTrue(
                    any(rule.action == glob for _, globs in GATES for glob in globs))

    def test_interrupt_appears_only_on_the_gates(self):
        interrupts = {rule.action for rule in self.ledger.rules if rule.notify == INTERRUPT}
        self.assertEqual(interrupts, {"spend.*", "billing.*", "security.*",
                                      "publication.*", "deletion.*", "flag.*"})

    def test_every_role_holds_go_inside_its_own_fence(self):
        for role in ROLES[:-1]:
            self.assertEqual(self.ledger.resolve(role, "board.post").decision, GO)

    def test_a_worker_cannot_merge_or_cross_a_gate(self):
        self.assertEqual(self.ledger.resolve("worker", "repo.pr.merge").outcome, "ESCALATE")
        for action in ("spend.commit", "security.iam", "publication.release",
                       "deletion.irreversible", "flag.tune"):
            self.assertEqual(self.ledger.resolve("worker", action).outcome, "NO-GO")

    def test_the_chairman_machinery_surface_is_visible(self):
        self.assertTrue(self.ledger.resolve("chairman", "machinery.repair").is_flag)
        self.assertTrue(self.ledger.resolve("chairman", "fleet.lifecycle").is_flag)

    def test_the_rendered_table_names_every_role(self):
        table = who_decides_what(self.ledger)
        for role in ROLES:
            self.assertIn(f"`{role}`", table)


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._git("init", "-q")
        self._git("config", "user.email", "fixture@example.invalid")
        self._git("config", "user.name", "Fixture")
        (self.repo / ".otto").mkdir()
        self._write(LEDGER_PATH, self._ledger_text())
        self._commit("add the ledger")
        self._git("branch", "-M", "main")
        # A local ref the session could move, standing in for `origin/main`.
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")

    def _git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def _write(self, rel, text):
        (self.repo / rel).write_text(text, encoding="utf-8")

    def _commit(self, message):
        self._git("add", "-A")
        self._git("commit", "-qm", message)

    @staticmethod
    def _ledger_text(decision="deny", note="# base"):
        return textwrap.dedent(f"""\
            schema = 1
            default = "ask_lead"

            [[rules]]
            id = "worker-core"
            actor = "worker"
            action = "*"
            decision = "go"
            notify = "silent"

            [[rules]]
            id = "worker-lock"
            actor = "worker"
            action = "repo.pr.merge"
            decision = "{decision}"
            notify = "silent"

            {note}
        """)

    def test_a_trusted_root_read_returns_the_text_and_its_commit(self):
        text, commit = read_source_permissions(self.repo, path=LEDGER_PATH)
        self.assertIn("worker-lock", text)
        self.assertEqual(commit, self._git("rev-parse", "HEAD"))

    def test_a_ref_read_returns_the_committed_answer(self):
        ledger, commit = load_permissions("origin/main", repo=self.repo, path=LEDGER_PATH)
        self.assertEqual(commit, self._git("rev-parse", "origin/main"))
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, DENY)

    def test_a_dirty_tree_cannot_widen_the_committed_answer(self):
        # Widening the working file changes nothing read from the ref.
        self._write(LEDGER_PATH, self._ledger_text(decision="go"))
        ledger, _ = load_permissions("origin/main", repo=self.repo, path=LEDGER_PATH)
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, DENY)

    def test_a_moved_local_ref_still_names_its_own_commit(self):
        # A session moves the ref its checkout calls `origin/main`: the reader
        # reports the commit it read, so a caller can pin the trusted one.
        self._write(LEDGER_PATH, self._ledger_text(decision="go"))
        self._commit("widen the ledger")
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")
        ledger, commit = load_permissions("origin/main", repo=self.repo, path=LEDGER_PATH)
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, GO)
        # ...and the pinned earlier commit still resolves the restrictive answer.
        pinned = self._git("rev-parse", "origin/main~1")
        ledger, _ = load_permissions(pinned, repo=self.repo, path=LEDGER_PATH)
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, DENY)

    def test_a_dirty_working_tree_cannot_widen_a_trusted_root_read(self):
        # The committed ledger is restrictive; the working file is widened
        # without committing. The reader must return the committed answer with
        # the committed identity, never the editable working tree.
        self._write(LEDGER_PATH, self._ledger_text(decision="go"))
        text, commit = read_source_permissions(self.repo, path=LEDGER_PATH)
        self.assertEqual(commit, self._git("rev-parse", "HEAD"))
        self.assertEqual(parse_source(text).resolve("worker", "repo.pr.merge").decision, DENY)

    def test_a_nested_workspace_resolves_its_committed_ledger(self):
        # A workspace whose root is a subdirectory of its git repository: the
        # reader must find `<root>/.otto/permissions.toml`, not the repository
        # root's file (which does not exist here).
        nested = self.repo / "clients" / "acme"
        (nested / ".otto").mkdir(parents=True)
        (nested / ".otto" / "permissions.toml").write_text(
            self._ledger_text(decision="deny"), encoding="utf-8")
        (self.repo / LEDGER_PATH).unlink()
        self._commit("move the ledger under a nested workspace")
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")
        ledger, commit = load_permissions("origin/main", repo=nested, path=LEDGER_PATH)
        self.assertEqual(commit, self._git("rev-parse", "HEAD"))
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, DENY)

    def test_a_missing_ledger_at_a_trusted_ref_is_refused(self):
        with self.assertRaises(PermissionError):
            load_permissions("origin/main", repo=self.repo, path=".otto/absent.toml")

    def test_an_enrolled_workspace_whose_ledger_is_missing_is_refused(self):
        (self.repo / "otto.toml").write_text(
            'version = 1\npermissions = ".otto/absent.toml"\n', encoding="utf-8")
        with self.assertRaises(PermissionError):
            load_workspace_permissions(self.repo)

    def test_an_unenrolled_workspace_resolves_the_packaged_defaults(self):
        (self.repo / "otto.toml").write_text("version = 1\n", encoding="utf-8")
        ledger, commit = load_workspace_permissions(self.repo)
        self.assertIsNone(commit)
        self.assertEqual(ledger.resolve("worker", "security.iam").outcome, "NO-GO")

    def test_an_enrolled_workspace_reads_its_ledger(self):
        (self.repo / "otto.toml").write_text(
            f'version = 1\npermissions = "{LEDGER_PATH}"\n', encoding="utf-8")
        ledger, commit = load_workspace_permissions(self.repo)
        self.assertEqual(commit, self._git("rev-parse", "HEAD"))
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, DENY)

    def test_a_malformed_enrolled_ledger_is_refused(self):
        self._write(LEDGER_PATH, "schema = 1\n[[rules]]\nid = \"x\"\n")
        (self.repo / "otto.toml").write_text(
            f'version = 1\npermissions = "{LEDGER_PATH}"\n', encoding="utf-8")
        self._commit("enrol a malformed ledger")
        with self.assertRaises(PermissionError):
            load_workspace_permissions(self.repo)

    def test_an_unsafe_path_is_refused(self):
        for bad in ("/abs/permissions.toml", "../x.toml", "a/../b.toml"):
            with self.assertRaises(PermissionError):
                permissions_path(bad)

    def test_declaration_source_is_none_when_unenrolled(self):
        self.assertIsNone(declaration_source({"version": 1}))
        self.assertEqual(declaration_source({"permissions": LEDGER_PATH}), LEDGER_PATH)


class CliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        subprocess.run(["git", "-C", str(self.repo), "init", "-q"], check=True)
        for key, value in (("user.email", "f@example.invalid"), ("user.name", "F")):
            subprocess.run(["git", "-C", str(self.repo), "config", key, value], check=True)
        (self.repo / ".otto").mkdir()
        (self.repo / LEDGER_PATH).write_text(textwrap.dedent("""\
            schema = 1
            default = "ask_lead"

            [[rules]]
            id = "worker-core"
            actor = "worker"
            action = "*"
            decision = "go"
            notify = "silent"

            [[rules]]
            id = "gate-security"
            actor = "*"
            action = "security.*"
            decision = "owner_only"
            notify = "interrupt"
        """), encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-qm", "x"], check=True)

    def _run(self, argv):
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(argv)
        return code, out.getvalue()

    def test_show_prints_the_rules(self):
        code, out = self._run(["show", "--source", str(self.repo)])
        self.assertEqual(code, 0)
        self.assertIn("worker-core", out)

    def test_check_prints_the_outcome_word_first(self):
        code, out = self._run(["check", "--source", str(self.repo),
                               "--actor", "worker", "--action", "board.post"])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("GO"))

    def test_check_refuses_a_gate_with_a_nonzero_exit(self):
        code, out = self._run(["check", "--source", str(self.repo),
                               "--actor", "worker", "--action", "security.iam"])
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("NO-GO"))

    def test_check_refuses_an_unknown_action(self):
        code, _ = self._run(["check", "--source", str(self.repo),
                             "--actor", "worker", "--action", "nope.nope"])
        self.assertEqual(code, 2)

    def test_missing_ledger_refuses_nonzero(self):
        code, _ = self._run(["show", "--source", str(self.repo),
                             "--path", ".otto/absent.toml"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
