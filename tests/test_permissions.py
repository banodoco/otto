"""SP-1: the standing-permission ledger, its verified-commit reader, strict resolver.

Behavioural fixtures, not implementation tests: the strict order and its
deterministic tie-break, the two clean missing-ledger cases, the trusted-source
read that a dirty tree, an uncommitted file or a moved ref cannot widen, expiry,
ceilings, the **bound and scoped** temporary ``supersedes`` grant (S2), the
no-silent-self-approval fallback (S3), the four gates, and the refusal of
anything outside the declared vocabularies.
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
                              INTERRUPT, DAILY_FLAG, PermissionError, coverage_findings,
                              declaration_source, git_commit_time, load_permissions,
                              load_workspace_permissions, main, owner_only_gates,
                              packaged_permissions, parse_permissions, parse_source,
                              permissions_path, read_source_permissions, rule_content_hash,
                              who_decides_what)

ROOT = Path(__file__).resolve().parents[1]
LEDGER_PATH = ".otto/permissions.toml"
NOW = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)


def _ledger(body, default='ask_lead'):
    return parse_source(f'schema = 1\ndefault = "{default}"\n' + textwrap.dedent(body))


def _rule_block(**fields):
    """Render one ``[[rules]]`` table; ``supersedes_hash``/``revision`` included."""
    rows = ["[[rules]]"]
    for key, value in fields.items():
        rows.append(f'{key} = "{value}"' if isinstance(value, str) else f"{key} = {value}")
    return "\n".join(rows)


def _content_hash(**fields):
    """The canonical content hash the module assigns one simple rule (S2 binding)."""
    ledger = parse_source('schema = 1\ndefault = "ask_lead"\n' + _rule_block(**fields))
    return rule_content_hash(ledger.rules[0])


def _ledger_with(*blocks, default="ask_lead"):
    return parse_source(f'schema = 1\ndefault = "{default}"\n' + "\n".join(blocks) + "\n")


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

    def test_default_may_never_be_go(self):
        # S3: an unmatched action must never self-resolve to go.
        with self.assertRaises(PermissionError):
            parse_permissions({"schema": 1, "default": "go", "rules": []})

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

    def test_a_grant_without_a_binding_hash_is_refused(self):
        # S2: a supersedes grant must be bound to the base rule's content hash.
        with self.assertRaises(PermissionError):
            _ledger("""
                [[rules]]
                id = "base"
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
                supersedes = "base"
                revision = 1
            """)

    def test_a_grant_without_a_revision_is_refused(self):
        base = dict(id="base", actor="worker", action="board.post",
                    decision="ask_lead", notify="silent")
        with self.assertRaises(PermissionError):
            _ledger(_rule_block(**base) + "\n" + _rule_block(
                id="temp", actor="worker", action="board.post", decision="go",
                notify="daily_flag", supersedes="base",
                supersedes_hash=_content_hash(**base)))

    def test_a_grant_bound_to_a_changed_base_rule_is_refused(self):
        # The hash pins the base rule's canonical content: a later edit of the
        # base rule (same id, new decision) voids the binding and is refused.
        stale = _content_hash(id="base", actor="worker", action="board.post",
                              decision="ask_lead", notify="silent")
        changed = dict(id="base", actor="worker", action="board.post",
                       decision="deny", notify="silent")
        with self.assertRaises(PermissionError):
            _ledger(_rule_block(**changed) + "\n" + _rule_block(
                id="temp", actor="worker", action="board.post", decision="go",
                notify="daily_flag", supersedes="base",
                supersedes_hash=stale, revision=1))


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
        core = dict(id="core", actor="worker", action="*", decision="ask_lead", notify="silent")
        other = dict(id="other", actor="worker", action="board.post", decision="deny",
                     notify="silent")
        grant = dict(id="temp", actor="worker", action="board.post", decision="go",
                     notify="daily_flag", supersedes="core",
                     supersedes_hash=_content_hash(**core), revision=1,
                     expires="2026-12-24T00:00:00+00:00")
        ledger = _ledger_with(_rule_block(**core), _rule_block(**other), _rule_block(**grant))
        # The grant hides `core`; `other` (a deny on the same action) still governs.
        self.assertEqual(ledger.resolve("worker", "board.post", at=NOW).rule, "other")
        self.assertEqual(ledger.resolve("worker", "board.post",
                                        at=NOW + timedelta(days=2)).rule, "other")

    def test_a_grant_only_amends_inside_its_own_scope(self):
        # S2: the grant is scoped to the worker, so the actor-wide base rule is
        # not hidden from a chairman - the fix for a global ``superseded`` set.
        core = dict(id="core", actor="*", action="board.post", decision="go", notify="silent")
        grant = dict(id="temp", actor="worker", action="board.post", decision="ask_lead",
                     notify="silent", supersedes="core",
                     supersedes_hash=_content_hash(**core), revision=1,
                     expires="2026-12-24T00:00:00+00:00")
        ledger = _ledger_with(_rule_block(**core), _rule_block(**grant))
        self.assertEqual(ledger.resolve("worker", "board.post", at=NOW).rule, "temp")
        self.assertEqual(ledger.resolve("worker", "board.post", at=NOW).decision, ASK_LEAD)
        # The chairman is outside the grant's scope: the base rule governs unchanged.
        self.assertEqual(ledger.resolve("chairman", "board.post", at=NOW).rule, "core")
        self.assertEqual(ledger.resolve("chairman", "board.post", at=NOW).decision, GO)

    def test_a_superseding_grant_restores_the_base_rule_on_expiry(self):
        core = dict(id="core", actor="worker", action="board.post", decision="ask_lead",
                    notify="silent")
        grant = dict(id="temp", actor="worker", action="board.post", decision="go",
                     notify="daily_flag", supersedes="core",
                     supersedes_hash=_content_hash(**core), revision=1,
                     expires="2026-12-23T00:30:00+00:00")
        ledger = _ledger_with(_rule_block(**core), _rule_block(**grant))
        live = ledger.resolve("worker", "board.post", at=NOW)
        self.assertEqual(live.rule, "temp")
        self.assertEqual(live.outcome, "ACT+FLAG")
        lapsed = ledger.resolve("worker", "board.post", at=NOW + timedelta(hours=1))
        self.assertEqual(lapsed.rule, "core")
        self.assertEqual(lapsed.decision, ASK_LEAD)

    def test_two_live_grants_for_one_rule_are_refused(self):
        # S2: one live grant per scoped rule.
        core = dict(id="core", actor="worker", action="board.post", decision="ask_lead",
                    notify="silent")
        binding = dict(supersedes="core", supersedes_hash=_content_hash(**core),
                       expires="2026-12-24T00:00:00+00:00")
        first = dict(id="grant-a", actor="worker", action="board.post", decision="go",
                     notify="silent", revision=1, **binding)
        second = dict(id="grant-b", actor="worker", action="board.post", decision="go",
                      notify="daily_flag", revision=2, **binding)
        ledger = _ledger_with(_rule_block(**core), _rule_block(**first), _rule_block(**second))
        with self.assertRaises(PermissionError):
            ledger.resolve("worker", "board.post", at=NOW)

    def test_a_grant_may_never_supersede_a_deny_or_owner_only(self):
        for target in ("deny", "owner_only"):
            base = dict(id="base", actor="worker", action="security.iam",
                        decision=target, notify="silent")
            with self.assertRaises(PermissionError):
                _ledger(_rule_block(**base) + "\n" + _rule_block(
                    id="temp", actor="worker", action="security.iam", decision="go",
                    notify="daily_flag", supersedes="base",
                    supersedes_hash=_content_hash(**base), revision=1))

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
                supersedes_hash = "%s"
                revision = 1
            """ % ("0" * 64))


class CoverageTests(unittest.TestCase):
    def test_the_lint_reports_actions_no_explicit_rule_pins(self):
        # S3: the packaged defaults ride broad globs, so most actions are unpinned.
        findings = coverage_findings(packaged_permissions())
        self.assertIn(("worker", "spend.commit"), findings)
        self.assertIn(("chairman", "board.post"), findings)

    def test_a_fully_pinned_ledger_has_no_findings(self):
        blocks = []
        for role in ROLES:
            for action in ACTIONS:
                blocks.append(_rule_block(id=f"{role}-{action.replace('.', '-')}",
                                          actor=role, action=action, decision="go",
                                          notify="silent"))
        ledger = _ledger_with(*blocks)
        self.assertEqual(coverage_findings(ledger), ())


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

    def test_a_checkout_read_never_consults_the_dirty_tree(self):
        # The committed blob is read, so an uncommitted widening changes nothing.
        self._write(LEDGER_PATH, self._ledger_text(decision="go"))
        ledger, commit = load_permissions(self.repo, path=LEDGER_PATH)
        self.assertEqual(commit, self._git("rev-parse", "origin/main"))
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, DENY)

    def test_an_uncommitted_ledger_is_not_trusted(self):
        (self.repo / "dev").mkdir()
        self._write("dev/.otto-marker", "x")
        self._commit("a committed tree")
        (self.repo / "dev" / ".otto").mkdir()
        self._write("dev/.otto/permissions.toml", self._ledger_text(decision="go"))
        with self.assertRaises(PermissionError):
            read_source_permissions(self.repo / "dev", path=".otto/permissions.toml")

    def test_an_enrolment_the_protected_branch_lacks_is_refused(self):
        # SP-3.1/F3(i): a checkout that already has `origin/main` never silently
        # falls back to its own `HEAD`. An enrolment the protected branch does
        # not carry is refused, naming the branch, rather than read from the ref
        # the session is standing on - a session may not widen its own authority
        # by committing a ledger the protected branch has not landed.
        bronze = "dev/.otto/permissions.toml"
        (self.repo / "dev" / ".otto").mkdir(parents=True)
        self._write(bronze, self._ledger_text(decision="go", note="# ahead of main"))
        self._commit("enrol the ledger, not yet on the protected branch")
        # The protected branch predates the enrolment entirely.
        self._git("update-ref", "refs/remotes/origin/main", "HEAD~1")
        with self.assertRaises(PermissionError):
            read_source_permissions(self.repo / "dev", path=".otto/permissions.toml")
        # The dirty tree is not consulted either: widening it changes nothing.
        self._write(bronze, self._ledger_text(decision="go", note="# widened in the tree"))
        with self.assertRaises(PermissionError):
            read_source_permissions(self.repo / "dev", path=".otto/permissions.toml")
        # A checkout with no `origin/main` at all still resolves its own commit.
        self._git("update-ref", "-d", "refs/remotes/origin/main")
        text, commit = read_source_permissions(self.repo / "dev", path=".otto/permissions.toml")
        self.assertIn("ahead of main", text)
        self.assertEqual(commit, self._git("rev-parse", "HEAD"))

    def test_a_pin_reads_that_exact_commit_and_a_dirty_tree_cannot_widen_it(self):
        # SP-3.1/F3(ii): the host/broker-verified pin is the trusted identity -
        # it reads that exact immutable commit and reports it, so the dirty tree
        # a session is editing can never widen the answer it resolves.
        pinned = self._git("rev-parse", "origin/main")
        self._write(LEDGER_PATH, self._ledger_text(decision="go"))
        text, commit = read_source_permissions(self.repo, path=LEDGER_PATH,
                                               trusted_commit=pinned)
        self.assertEqual(commit, pinned)
        ledger = parse_source(text)
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, DENY)

    def test_a_moved_local_ref_is_refused_under_a_pinned_commit(self):
        # SP-3.1/F3(ii): a session that widens the ledger and moves the local ref
        # its checkout calls `origin/main` is refused when a pin names the
        # trusted commit - the ref name is never trusted over the attested one.
        trusted = self._git("rev-parse", "origin/main")
        self._write(LEDGER_PATH, self._ledger_text(decision="go", note="# widened"))
        self._commit("widen the ledger")
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")
        with self.assertRaises(PermissionError) as caught:
            read_source_permissions(self.repo, path=LEDGER_PATH, trusted_commit=trusted)
        self.assertIn("moved local ref", str(caught.exception))
        # The same refusal holds for a caller that names the ref directly.
        with self.assertRaises(PermissionError):
            read_source_permissions("origin/main", repo=self.repo, path=LEDGER_PATH,
                                    trusted_commit=trusted)
        # A pin that names no commit at all is refused, never guessed at.
        with self.assertRaises(PermissionError):
            read_source_permissions(self.repo, path=LEDGER_PATH, trusted_commit="0" * 40)
        with self.assertRaises(PermissionError):
            read_source_permissions(self.repo, path=LEDGER_PATH, trusted_commit="origin/main")

    def test_an_installed_workspace_outside_a_checkout_reads_its_own_file(self):
        # A release extracted or a wheel-installed consumer has no git work tree
        # to resolve a protected branch against, and no dirty tree a session
        # could widen from, so its declared ledger is read directly - and a
        # missing one is still refused rather than defaulted.
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        (root / ".otto").mkdir()
        (root / ".otto" / "permissions.toml").write_text(
            self._ledger_text(decision="deny", note="# installed"), encoding="utf-8")
        text, commit = read_source_permissions(root, path=LEDGER_PATH)
        self.assertIn("installed", text)
        self.assertEqual(commit, "")
        (root / ".otto" / "permissions.toml").unlink()
        with self.assertRaises(PermissionError):
            read_source_permissions(root, path=LEDGER_PATH)

    def test_a_work_tree_with_no_commit_reads_its_own_declared_file(self):
        # ``git init`` and nothing else: the checkout has a work tree but no
        # commit, so there is no protected branch and no committed blob to
        # refuse against - the declared ledger is read directly, exactly as for
        # an installed workspace, and a missing one is still refused.
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
        (root / ".otto").mkdir()
        (root / ".otto" / "permissions.toml").write_text(
            self._ledger_text(decision="deny", note="# unborn head"), encoding="utf-8")
        text, commit = read_source_permissions(root, path=LEDGER_PATH)
        self.assertIn("unborn head", text)
        self.assertEqual(commit, "")
        (root / ".otto" / "permissions.toml").unlink()
        with self.assertRaises(PermissionError):
            read_source_permissions(root, path=LEDGER_PATH)

    def test_a_nested_workspace_reads_its_own_dev_dot_otto(self):
        nested = self._ledger_text(decision="go").replace("worker-lock", "dev-lock")
        (self.repo / "dev" / ".otto").mkdir(parents=True)
        self._write("dev/.otto/permissions.toml", nested)
        self._commit("add the nested workspace ledger")
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")
        # The `dev/` workspace resolves `dev/.otto/permissions.toml`...
        text, commit = read_source_permissions(self.repo / "dev", path=".otto/permissions.toml")
        self.assertIn("dev-lock", text)
        self.assertNotIn("worker-lock", text)
        self.assertEqual(commit, self._git("rev-parse", "HEAD"))
        # ...while the repository root resolves its own `.otto/permissions.toml`.
        root_text, _ = read_source_permissions(self.repo, path=".otto/permissions.toml")
        self.assertIn("worker-lock", root_text)
        self.assertNotIn("dev-lock", root_text)

    def test_a_ref_read_returns_the_committed_answer(self):
        ledger, commit = load_permissions("origin/main", repo=self.repo, path=LEDGER_PATH)
        self.assertEqual(commit, self._git("rev-parse", "origin/main"))
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, DENY)

    def test_a_dirty_tree_cannot_widen_the_committed_answer(self):
        # Widening the working file changes nothing read from the ref.
        self._write(LEDGER_PATH, self._ledger_text(decision="go"))
        ledger, _ = load_permissions("origin/main", repo=self.repo, path=LEDGER_PATH)
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, DENY)

    def test_an_explicitly_named_ref_is_read_at_the_commit_it_names(self):
        # A caller that names a ref gets that ref's committed blob, reported with
        # the commit read - so binding the identity stays the caller's (and the
        # host's) decision rather than a ref name the reader trusts blindly.
        self._write(LEDGER_PATH, self._ledger_text(decision="go"))
        self._commit("widen the ledger")
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")
        ledger, commit = load_permissions("origin/main", repo=self.repo, path=LEDGER_PATH)
        self.assertEqual(commit, self._git("rev-parse", "origin/main"))
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, GO)
        # The commit named explicitly is immutable: it still resolves the
        # restrictive answer after the ref has moved on.
        pinned = self._git("rev-parse", "origin/main~1")
        ledger, _ = load_permissions(pinned, repo=self.repo, path=LEDGER_PATH)
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, DENY)
        # ...and a dirty tree cannot widen the ref's committed answer.
        self._write(LEDGER_PATH, self._ledger_text(decision="go", note="# dirtier"))
        ledger, _ = load_permissions("origin/main~0", repo=self.repo, path=LEDGER_PATH)
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, GO)

    def test_a_missing_ledger_at_a_trusted_ref_is_refused(self):
        with self.assertRaises(PermissionError):
            load_permissions("origin/main", repo=self.repo, path=".otto/absent.toml")

    def test_git_commit_time_is_the_trusted_instant(self):
        when = git_commit_time(self.repo, self._git("rev-parse", "HEAD"))
        self.assertEqual(when.tzinfo, timezone.utc)
        self.assertIsInstance(when, datetime)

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
        self._commit("malform the ledger")
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")
        (self.repo / "otto.toml").write_text(
            f'version = 1\npermissions = "{LEDGER_PATH}"\n', encoding="utf-8")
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
