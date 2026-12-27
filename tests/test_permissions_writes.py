"""SP-3: the audited ``grant``/``revoke``/``tighten`` writes and ``--verify-fences``.

Behavioural fixtures for the HOLD bar (e): a non-owner write of an ``owner_only``
rule or any ``ceiling`` raise is refused and changes nothing; an owner write is
accepted only with broker-verified custody and an independently authenticated,
bound, single-use approval (S1); the Chairman's narrow shape (temporary,
expiring, bounded, lower role, inside an existing ceiling) is enforced and its
accepted grant supersedes only the rule it names, pins that rule's canonical
content hash and monotonic revision, restores it on expiry and writes its
``PASSIVE-FLAG``; ``--verify-fences`` refuses an over-claim and passes an
under-claim, refusing rather than guessing when a source is unavailable; and a
re-run of one ``grant`` for one ``rule`` is idempotent rather than additive.
"""
import json
import subprocess
import tempfile
import textwrap
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from otto.permissions import (ASK_LEAD, DAILY_FLAG, DENY, GO, INTERRUPT, OWNER_ONLY, SILENT,
                              Approval, ApprovalStore, LiveFence, MutationRequest,
                              PermissionError, flag_for_act, mutate, parse_source,
                              render_ledger, rule_content_hash, verify_fences)

NOW = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)
LATER = NOW + timedelta(days=2)

#: Every action the fixture ledger's rules match - what the live sources cover.
ALL_ACTIONS = frozenset(("board.read", "board.post", "repo.pr.merge", "security.iam",
                         "security.secrets", "security.rulesets", "security.codeowners"))

#: A ledger with a broad worker ``go``, a bounded worker rule and an owner gate.
LEDGER = """
[[rules]]
id = "worker-core"
actor = "worker"
action = "board.*"
decision = "go"
notify = "silent"

[[rules]]
id = "worker-merge"
actor = "worker"
action = "repo.pr.merge"
decision = "go"
notify = "silent"
ceiling = 5

[[rules]]
id = "gate-security"
actor = "*"
action = "security.*"
decision = "owner_only"
notify = "interrupt"
"""


def _ledger(text=LEDGER):
    return parse_source('schema = 1\ndefault = "ask_lead"\n' + textwrap.dedent(text))


def _owner_request(**overrides):
    fields = dict(kind="grant", rule_id="grant-sec", actor="worker",
                  action="security.iam", decision=OWNER_ONLY, notify=INTERRUPT,
                  policy_revision="rev-1")
    fields.update(overrides)
    return MutationRequest(**fields)


def _approval(**overrides):
    fields = dict(owner="peteromallet", token="tok-1", action="security.iam",
                  scope="grant-sec", revision="rev-1", expires=NOW + timedelta(hours=1),
                  custody="peteromallet")
    fields.update(overrides)
    return Approval(**fields)


def _chairman_grant(**overrides):
    fields = dict(kind="grant", rule_id="grant-tmp", actor="worker",
                  action="repo.pr.merge", decision=GO, notify=DAILY_FLAG,
                  expires=NOW + timedelta(days=1), supersedes="worker-merge",
                  revision=1, ceiling=3)
    fields.update(overrides)
    return MutationRequest(**fields)


class OwnerOnlyWriteTests(unittest.TestCase):
    def setUp(self):
        self.ledger = _ledger()

    def test_a_non_owner_grant_of_an_owner_only_rule_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _owner_request(), by="lead", at=NOW)
        # Nothing changed: the ledger is the one we started from.
        self.assertEqual(len(self.ledger.rules), len(_ledger().rules))

    def test_a_non_owner_ceiling_raise_is_refused(self):
        request = MutationRequest(kind="grant", rule_id="w2", actor="worker",
                                  action="repo.pr.merge", decision=GO,
                                  notify=SILENT, ceiling=9)
        with self.assertRaises(PermissionError):
            mutate(self.ledger, request, by="lead", at=NOW)

    def test_a_bare_shared_login_never_authenticates_an_owner_write(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _owner_request(), by="owner", at=NOW)  # no approval at all

    def test_an_owner_write_without_custody_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _owner_request(), by="owner",
                   approval=_approval(custody=""), at=NOW)

    def test_a_bound_owner_write_applies(self):
        store = ApprovalStore(Path(tempfile.mkdtemp()) / "approvals.jsonl")
        new, status = mutate(self.ledger, _owner_request(), by="owner",
                             approval=_approval(), approval_store=store, at=NOW)
        self.assertEqual(status, "applied")
        self.assertIn("grant-sec", new._by_id())

    def test_a_replayed_approval_is_refused(self):
        store = ApprovalStore(Path(tempfile.mkdtemp()) / "approvals.jsonl")
        mutate(self.ledger, _owner_request(), by="owner",
               approval=_approval(), approval_store=store, at=NOW)
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _owner_request(), by="owner",
                   approval=_approval(), approval_store=store, at=NOW)

    def test_an_approval_bound_to_another_action_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _owner_request(), by="owner",
                   approval=_approval(action="board.read"), at=NOW)

    def test_an_expired_approval_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _owner_request(), by="owner",
                   approval=_approval(expires=NOW - timedelta(minutes=1)), at=NOW)

    def test_an_approval_bound_to_another_policy_revision_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _owner_request(), by="owner",
                   approval=_approval(revision="rev-0"), at=NOW)


class ChairmanWriteTests(unittest.TestCase):
    def setUp(self):
        self.ledger = _ledger()

    def test_a_chairman_may_not_grant_to_itself(self):
        request = _chairman_grant(actor="chairman", action="machinery.repair",
                                  supersedes="chairman-own", ceiling=3)
        ledger = _ledger("""
        [[rules]]
        id = "chairman-own"
        actor = "chairman"
        action = "machinery.repair"
        decision = "go"
        notify = "silent"
        ceiling = 5
        """)
        with self.assertRaises(PermissionError):
            mutate(ledger, request, by="chairman", at=NOW)

    def test_a_chairman_may_not_revoke_a_restrictive_rule(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, MutationRequest(kind="revoke", rule_id="gate-security"),
                   by="chairman", at=NOW)

    def test_a_chairman_may_not_raise_a_ceiling(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _chairman_grant(ceiling=9), by="chairman", at=NOW)

    def test_a_chairman_may_not_move_a_trusted_ref(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger,
                   MutationRequest(kind="grant", rule_id="w9", actor="worker",
                                   action="board.read", decision=GO, notify=SILENT,
                                   trusted_ref="origin/dev"),
                   by="chairman", at=NOW)

    def test_a_chairman_grant_that_does_not_expire_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _chairman_grant(expires=None), by="chairman", at=NOW)

    def test_a_chairman_grant_that_names_no_rule_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _chairman_grant(supersedes=None), by="chairman", at=NOW)

    def test_a_chairman_grant_without_an_existing_ceiling_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _chairman_grant(supersedes="worker-core"), by="chairman", at=NOW)

    def test_a_chairman_grant_outside_the_existing_ceiling_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, _chairman_grant(ceiling=99), by="chairman", at=NOW)

    def test_an_accepted_chairman_grant_supersedes_only_its_named_rule(self):
        new, status = mutate(self.ledger, _chairman_grant(), by="chairman", at=NOW)
        self.assertEqual(status, "applied")
        grant = new._by_id()["grant-tmp"]
        base = new._by_id()["worker-merge"]
        # It pins the base rule's canonical content hash and a monotonic revision.
        self.assertEqual(grant.supersedes_hash, rule_content_hash(base))
        self.assertEqual(grant.revision, 1)
        # Inside its own (actor, action) scope the grant governs...
        self.assertEqual(new.resolve("worker", "repo.pr.merge", amount=2, at=NOW).rule,
                         "grant-tmp")
        # ...and only there: another action still resolves through the base fence.
        self.assertEqual(new.resolve("worker", "board.read", at=NOW).rule, "worker-core")

    def test_the_base_rule_restores_the_moment_the_grant_lapses(self):
        new, _ = mutate(self.ledger, _chairman_grant(), by="chairman", at=NOW)
        self.assertEqual(new.resolve("worker", "repo.pr.merge", amount=2, at=LATER).rule,
                         "worker-merge")

    def test_the_accepted_chairman_grant_writes_its_passive_flag(self):
        new, _ = mutate(self.ledger, _chairman_grant(), by="chairman", at=NOW)
        flag = flag_for_act(new, actor="worker", action="repo.pr.merge", amount=2,
                            undo="revert", ref="https://example.invalid/1", at=NOW)
        self.assertEqual(flag.rule, "grant-tmp")

    def test_a_grant_voided_by_a_moved_base_rule_is_refused(self):
        new, _ = mutate(self.ledger, _chairman_grant(), by="chairman", at=NOW)
        moved = render_ledger(new).replace(
            'id = "worker-merge"\nactor = "worker"\naction = "repo.pr.merge"\ndecision = "go"',
            'id = "worker-merge"\nactor = "worker"\naction = "repo.pr.merge"\ndecision = "ask_lead"')
        with self.assertRaises(PermissionError):
            parse_source(moved)


class IdempotenceTests(unittest.TestCase):
    def test_a_re_run_of_one_grant_for_one_rule_is_idempotent(self):
        ledger = _ledger()
        request = MutationRequest(kind="grant", rule_id="w-read", actor="worker",
                                  action="board.read", decision=GO, notify=SILENT)
        first, status = mutate(ledger, request, by="lead", at=NOW)
        self.assertEqual(status, "applied")
        second, status = mutate(first, request, by="lead", at=NOW)
        self.assertEqual(status, "idempotent")
        self.assertEqual(len(second.rules), len(first.rules))

    def test_a_grant_colliding_with_a_different_rule_is_refused(self):
        ledger = _ledger()
        first, _ = mutate(ledger, MutationRequest(kind="grant", rule_id="w-read",
                                                  actor="worker", action="board.read",
                                                  decision=GO, notify=SILENT),
                          by="lead", at=NOW)
        with self.assertRaises(PermissionError):
            mutate(first, MutationRequest(kind="grant", rule_id="w-read", actor="worker",
                                          action="board.post", decision=GO, notify=SILENT),
                   by="lead", at=NOW)


class BoundedRevokeTests(unittest.TestCase):
    """SP-3.1/F2: a bounded (non-owner) revoke may only ever narrow."""

    LEDGER = """
    [[rules]]
    id = "worker-core"
    actor = "worker"
    action = "*"
    decision = "go"
    notify = "silent"

    [[rules]]
    id = "worker-denied"
    actor = "worker"
    action = "fleet.lifecycle"
    decision = "deny"
    notify = "silent"

    [[rules]]
    id = "worker-lock"
    actor = "worker"
    action = "repo.pr.merge"
    decision = "ask_lead"
    notify = "silent"

    [[rules]]
    id = "chairman-machinery"
    actor = "chairman"
    action = "machinery.repair"
    decision = "go"
    notify = "silent"
    """

    def setUp(self):
        self.ledger = _ledger(self.LEDGER)

    def test_a_non_owner_revoke_of_a_deny_rule_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, MutationRequest(kind="revoke", rule_id="worker-denied"),
                   by="worker", at=NOW)
        # Nothing changed: the worker's own effective authority is still `deny`.
        self.assertEqual(self.ledger.resolve("worker", "fleet.lifecycle").decision, DENY)

    def test_a_revoke_that_widens_the_actors_own_authority_is_refused(self):
        # `worker-lock` is not `deny`, but removing it leaves the worker a wider
        # answer for `repo.pr.merge` than it holds at the trusted base.
        self.assertEqual(self.ledger.resolve("worker", "repo.pr.merge").decision, ASK_LEAD)
        with self.assertRaises(PermissionError):
            mutate(self.ledger, MutationRequest(kind="revoke", rule_id="worker-lock"),
                   by="worker", at=NOW)

    def test_a_revoke_a_higher_role_may_apply_narrows_and_is_accepted(self):
        new, status = mutate(self.ledger,
                             MutationRequest(kind="revoke", rule_id="worker-core"),
                             by="lead", at=NOW)
        self.assertEqual(status, "applied")
        self.assertNotIn("worker-core", new._by_id())

    def test_a_revoke_of_a_higher_roles_rule_is_refused(self):
        with self.assertRaises(PermissionError):
            mutate(self.ledger, MutationRequest(kind="revoke", rule_id="chairman-machinery"),
                   by="worker", at=NOW)


class RenderTests(unittest.TestCase):
    def test_a_rendered_ledger_round_trips(self):
        new, _ = mutate(_ledger(), _chairman_grant(), by="chairman", at=NOW)
        parsed = parse_source(render_ledger(new))
        self.assertEqual([rule_content_hash(rule) for rule in parsed.rules],
                         [rule_content_hash(rule) for rule in new.rules])


class VerifyFencesTests(unittest.TestCase):
    def setUp(self):
        self.ledger = _ledger()
        self.all = ALL_ACTIONS
        self.platform = LiveFence("platform", covered=self.all, actions=self.all)
        self.broker = LiveFence("broker", covered=frozenset({"repo.pr.merge"}),
                                actions=frozenset({"repo.pr.merge"}))

    def test_a_clean_ledger_reports_no_finding(self):
        self.assertEqual(
            verify_fences(self.ledger, platform=self.platform, broker=self.broker), ())

    def test_an_over_claim_is_refused(self):
        blocked = LiveFence("platform", covered=self.all,
                            actions=self.all - {"board.read"})
        findings = verify_fences(self.ledger, platform=blocked, broker=self.broker)
        self.assertIn("over_claim", {finding.kind for finding in findings})

    def test_a_workspace_that_tightens_below_the_default_passes(self):
        tight = _ledger("""
        [[rules]]
        id = "worker-tight"
        actor = "worker"
        action = "board.read"
        decision = "ask_lead"
        notify = "silent"
        """)
        findings = verify_fences(tight, platform=self.platform, broker=self.broker)
        self.assertEqual({finding.kind for finding in findings}, {"under_claim"})

    def test_an_unavailable_source_is_refused_rather_than_guessed(self):
        findings = verify_fences(self.ledger,
                                 platform=LiveFence("platform", available=False),
                                 broker=self.broker)
        self.assertIn("unavailable", {finding.kind for finding in findings})

    def test_a_rule_outside_every_source_coverage_is_refused(self):
        narrow = LiveFence("platform", covered=frozenset({"board.read"}),
                           actions=frozenset({"board.read"}))
        findings = verify_fences(self.ledger, platform=narrow, broker=self.broker)
        self.assertIn("unavailable", {finding.kind for finding in findings})


class CliWriteTests(unittest.TestCase):
    """The CLI path: a refusal exits non-zero and changes nothing."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._git("init", "-q")
        self._git("config", "user.email", "fixture@example.invalid")
        self._git("config", "user.name", "Fixture")
        (self.root / ".otto").mkdir()
        (self.root / "otto.toml").write_text(
            'version = 1\npermissions = ".otto/permissions.toml"\n\n'
            '[workspace]\nname = "fixture"\nskill_namespace = "fixture-"\n',
            encoding="utf-8")
        (self.root / ".otto" / "permissions.toml").write_text(
            "schema = 1\ndefault = \"ask_lead\"\n" + textwrap.dedent(LEDGER), encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-qm", "fixture")
        self._git("branch", "-M", "main")
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")

    def _git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def _run(self, *args):
        from otto.cli import main
        return main(["--root", str(self.root), "permissions", *args])

    def test_a_lead_grant_dry_run_prints_the_proposal_without_writing(self):
        before = (self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8")
        code = self._run("grant", "--rule", "w-read", "--actor", "worker",
                         "--action", "board.read", "--decision", "go", "--by", "lead")
        self.assertEqual(code, 0)
        self.assertEqual((self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8"),
                         before)

    def test_a_refused_grant_exits_two_and_changes_nothing(self):
        before = (self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8")
        code = self._run("grant", "--rule", "g-sec", "--actor", "worker",
                         "--action", "security.iam", "--decision", "owner_only",
                         "--notify", "interrupt", "--by", "lead")
        self.assertEqual(code, 2)
        self.assertEqual((self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8"),
                         before)

    def test_a_revoke_dry_run_applies_and_a_write_lands_it(self):
        # SP-3.1/F1: `revoke` declares neither `--decision` nor `--notify`, so an
        # end-to-end revoke must not read them; a lead narrowing a worker's `go`
        # fence applies, and `--write` lands exactly that change.
        code = self._run("revoke", "--rule", "worker-core", "--by", "lead")
        self.assertEqual(code, 0)
        self.assertIn("worker-core",
                      (self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8"))
        code = self._run("revoke", "--rule", "worker-core", "--by", "lead", "--write")
        self.assertEqual(code, 0)
        landed = (self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8")
        self.assertNotIn("worker-core", landed)
        self.assertIn("worker-merge", landed)

    def _land(self, body):
        (self.root / ".otto" / "permissions.toml").write_text(
            'schema = 1\ndefault = "ask_lead"\n' + textwrap.dedent(body), encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-qm", "land the ledger")
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")

    def test_a_non_owner_revoke_of_a_restrictive_rule_is_refused(self):
        # SP-3.1/F2: revoking a restrictive rule widens the actor's own
        # authority, so it is refused and the ledger is untouched.
        self._land("""
        [[rules]]
        id = "worker-core"
        actor = "worker"
        action = "board.*"
        decision = "go"
        notify = "silent"

        [[rules]]
        id = "worker-denied"
        actor = "worker"
        action = "fleet.lifecycle"
        decision = "deny"
        notify = "silent"
        """)
        before = (self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8")
        code = self._run("revoke", "--rule", "worker-denied", "--by", "worker")
        self.assertEqual(code, 2)
        self.assertEqual(
            (self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8"), before)
        # The refusal is the same one the Chairman path already gives.
        code = self._run("revoke", "--rule", "worker-denied", "--by", "chairman")
        self.assertEqual(code, 2)
        self.assertEqual(
            (self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8"), before)

    def test_a_revoke_that_would_widen_the_actors_authority_is_refused(self):
        # The rule itself is not `deny`, but removing it leaves the worker a
        # wider answer for `repo.pr.merge` than it holds at the trusted base.
        self._land("""
        [[rules]]
        id = "worker-open"
        actor = "worker"
        action = "repo.pr.merge"
        decision = "go"
        notify = "silent"

        [[rules]]
        id = "worker-lock"
        actor = "worker"
        action = "repo.pr.merge"
        decision = "ask_lead"
        notify = "silent"
        """)
        before = (self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8")
        code = self._run("revoke", "--rule", "worker-lock", "--by", "worker")
        self.assertEqual(code, 2)
        self.assertEqual(
            (self.root / ".otto" / "permissions.toml").read_text(encoding="utf-8"), before)

    def test_verify_fences_refuses_when_no_live_source_is_configured(self):
        code = self._run("check", "--actor", "worker", "--action", "board.read",
                         "--verify-fences")
        self.assertEqual(code, 1)

    def test_a_bare_verify_fences_check_needs_no_actor_or_action(self):
        # SP-3.1/F5: `--actor`/`--action` are required only to resolve one pair.
        code = self._run("check", "--verify-fences")
        self.assertEqual(code, 1)
        code = self._run("check")
        self.assertEqual(code, 2)

    def test_verify_fences_passes_against_a_supplied_clean_source(self):
        platform = self.root / "platform.json"
        platform.write_text(json.dumps({"name": "platform",
                                        "covered": sorted(ALL_ACTIONS),
                                        "actions": sorted(ALL_ACTIONS)}),
                            encoding="utf-8")
        broker = self.root / "broker.json"
        broker.write_text(json.dumps({"name": "broker", "covered": ["repo.pr.merge"],
                                      "actions": ["repo.pr.merge"]}), encoding="utf-8")
        code = self._run("check", "--actor", "worker", "--action", "board.read",
                         "--verify-fences", "--platform-allowlist", str(platform),
                         "--broker-allowlist", str(broker))
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
