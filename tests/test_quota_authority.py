"""MQ-2 focused proof: who may ask for a machine, and why a decision came out as it did.

Real ``git`` repositories carry the permission ledger (so "trusted commit", "dirty
tree" and "moved pin" are the real thing); the MQ-1 controller, fake provider and
controlled clock carry the quota. Every number is a test fixture, never a limit.

"Changes no grant" is always asserted the same way: the trusted ledger's digest,
the committed ledger blob, the ledger file in the working tree and the quota
store's bytes are identical before and after, and the provider saw no call.
"""

import hashlib
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto import permissions as perms
from otto.core import machine_quotas as mq
from otto.core.board_codec import BoardMessage, format_message, parse_message
from otto.engine import quota_authority as qa

HOUR = 3600
START = 1_800_000_000.0
AT = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
COST = mq.CostBounds(host_class="medium", hourly_rate_usd=0.05, storage_gib_month_usd=0.08,
                     max_machine_hours=400, max_storage_gib=4000, max_lease_seconds=2 * HOUR,
                     max_total_lifetime_seconds=8 * HOUR)
ASK = mq.MachineAsk(host_class="medium", lease_seconds=2 * HOUR, lifetime_seconds=8 * HOUR, storage_gib=50)

PORTFOLIO = mq.ScopePath("acme", None)
WORKSPACE = mq.ScopePath("acme", "studio")
R1 = mq.ScopePath("acme", "studio", "r1")
R2 = mq.ScopePath("acme", "studio", "r2")
LANE_A = mq.ScopePath("acme", "studio", "r1", "A")
LANE_A2 = mq.ScopePath("acme", "studio", "r2", "A")
LANE_B = mq.ScopePath("acme", "studio", "r1", "B")

EXPLICIT = """
[[rules]]
id = "chairman-allocate"
actor = "chairman"
action = "fleet.lifecycle"
decision = "go"
notify = "daily_flag"

[[rules]]
id = "lead-allocate"
actor = "lead"
action = "fleet.lifecycle"
decision = "go"
notify = "daily_flag"

[[rules]]
id = "orchestrator-allocate"
actor = "orchestrator"
action = "fleet.lifecycle"
decision = "go"
notify = "daily_flag"
"""
ENROLLED = perms.PACKAGED_PERMISSIONS_TOML + EXPLICIT


def quota_policy(version=1, *, hours=400, lane_a=2, **ceilings):
    cost = replace(COST, max_machine_hours=hours)
    table = {"portfolio:acme": 40, "workspace:studio": 4, "release:studio/r1": 3, "release:studio/r2": 3,
             "lane:studio/A": lane_a, "lane:studio/B": 2, **ceilings}
    return mq.QuotaPolicy(
        version=version, enabled=True, expires_at=START + 1000 * HOUR, ceilings=table, cost=cost,
        roles=(mq.RoleRule("chairman", "portfolio", 40), mq.RoleRule("lead", "workspace", 24),
               mq.RoleRule("lead", "release", 16), mq.RoleRule("orchestrator", "lane", 12),
               mq.RoleRule("worker", "lane", 0)),
        approver="Chairman", consult="Release Lead")


class Authority:
    """The trusted appointment and assignment records, in memory."""

    def __init__(self):
        self.assignments, self.bindings = {}, {}

    def assignment(self, demand):
        return self.assignments.get((demand.workspace, demand.project_run))

    def binding(self, actor_id):
        return self.bindings.get(actor_id)

    def assign(self, run, scope):
        self.assignments[(scope.workspace, run)] = mq.ProjectAssignment(
            workspace=scope.workspace, project_run=run, project_slug=run, scope=scope, state="runnable",
            assigned_lane=scope.lane, direct_lead_allowed=scope.lane is None)

    def appoint(self, actor, *grants):
        self.bindings[actor] = mq.ActorRoleBinding(
            actor, tuple(mq.RoleGrant(role, scope, 1, sponsor) for role, scope, sponsor in grants), "s1", 1)


def appointments() -> Authority:
    """One role name, ``lead``, held at workspace level and at two releases."""

    authority = Authority()
    authority.appoint("cleo", ("chairman", PORTFOLIO, None))
    authority.appoint("ines", ("lead", WORKSPACE, "cleo"))
    authority.appoint("rita", ("lead", R1, "ines"))
    authority.appoint("rhea", ("lead", R2, "ines"))
    authority.appoint("orla", ("orchestrator", LANE_A, "rita"))
    authority.appoint("omar", ("orchestrator", LANE_B, "rita"))
    authority.appoint("wanda", ("worker", LANE_A, "rita"))
    authority.appoint("pat", ("intern", LANE_A, "rita"))
    return authority


class LedgerRepo:
    """A real checkout whose protected ref (``origin/main``) carries the enrolled ledger."""

    def __init__(self, case, text=ENROLLED):
        directory = tempfile.TemporaryDirectory()
        case.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.git("init", "-q")
        for key, value in (("user.email", "fixture@example.invalid"), ("user.name", "Fixture"),
                           ("commit.gpgsign", "false")):
            self.git("config", key, value)
        (self.root / ".otto").mkdir()
        (self.root / "otto.toml").write_text('permissions = ".otto/permissions.toml"\n', encoding="utf-8")
        self.ledger_file.write_text(text, encoding="utf-8")
        self.commit("enrol the ledger")

    @property
    def ledger_file(self):
        return self.root / ".otto" / "permissions.toml"

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    @property
    def head(self):
        return self.git("rev-parse", "HEAD")

    def trusted(self, **changes):
        return qa.read_trusted_ledger(self.root, trusted_commit=self.head, **changes)

    def committed_blob(self):
        return self.git("show", f"{self.head}:.otto/permissions.toml")


class Env(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "quota.json"
        self.clock, self.provider = mq.ControlledClock(START), mq.FakeMachineProvider()
        self.authority = appointments()
        self.repo = LedgerRepo(self)
        self.open(quota_policy())

    def open(self, policy):
        self.path.unlink(missing_ok=True)
        self.store = mq.QuotaReservationStore.provision(self.path, policy)
        self.controller = mq.QuotaController(mq.QuotaReservationStore(self.path), self.provider,
                                             self.authority, self.clock)

    def resolver(self, trusted=None, *, pin="head", **kw):
        trusted = trusted or self.repo.trusted()
        pin = self.repo.head if pin == "head" else pin
        return qa.QuotaAuthorityResolver(self.authority, trusted, qa.RoleMap.for_vocabulary(),
                                         pinned_commit=pin, clock=lambda: AT, **kw)

    def request(self, actor, run, scope=LANE_A, *, role=None, level=None, op=None, attempt="a1", **changes):
        if (scope.workspace, run) not in self.authority.assignments:
            self.authority.assign(run, scope)
        binding = self.authority.bindings.get(actor) or mq.ActorRoleBinding(actor, (), "s1", 1)
        grant = next((g for g in binding.roles if role in (None, g.role) and level in (None, g.scope.level)),
                     mq.RoleGrant(role or "lead", scope, 1))
        claim = mq.ActorClaim(actor, role or grant.role, binding.session_id, binding.generation,
                              grant.holder_epoch, level)
        return mq.QuotaRequest(demand=mq.DemandKey(scope.workspace, run), scope=scope, claim=claim,
                               operation_id=op or f"op-{run}", attempt_id=attempt, ask=ASK, **changes)

    def grant(self, actor, run, scope=LANE_A, **changes):
        decision = self.controller.request(self.request(actor, run, scope, **changes))
        self.assertEqual((decision.outcome, decision.code), ("granted", None), decision.detail)
        return decision.reservation

    def fingerprint(self):
        return (self.store_digest(), self.provider.launch_calls, self.provider.purchases,
                self.repo.trusted().digest, self.repo.committed_blob(),
                self.repo.ledger_file.read_bytes())

    def store_digest(self):
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def assert_refused(self, verdict, code):
        self.assertFalse(verdict.eligible, verdict.detail)
        self.assertEqual(verdict.code, code, verdict.detail)


# --------------------------------------------------------------------------- #
# 1. Packaged vs enrolled
# --------------------------------------------------------------------------- #

class PackagedVersusEnrolled(Env):
    def test_packaged_defaults_fail_closed_for_every_role(self):
        packaged = perms.packaged_permissions()
        for role in packaged.vocabulary.roles:
            with self.subTest(role=role):
                found = qa.allocation_eligibility(packaged, role, at=AT)
                self.assertFalse(found.eligible)
                self.assertEqual(found.code, "wildcard-only-refused", found.detail)
                self.assertEqual(found.decision, perms.GO)     # the ledger says go -- but only by wildcard
        self.assertIn("a wildcard or default", qa.allocation_eligibility(packaged, "lead", at=AT).detail)

    def test_enrolled_commit_grants_only_the_explicitly_named_roles(self):
        comparison = qa.compare_packaged_and_enrolled(self.repo.trusted(), at=AT)
        self.assertEqual(comparison.source, "enrolled")
        self.assertEqual(comparison.commit, self.repo.head)
        self.assertEqual(comparison.gained, ("orchestrator", "lead", "chairman"))
        self.assertEqual(comparison.lost, ())
        self.assertEqual(comparison.rules_added, ("chairman-allocate", "lead-allocate", "orchestrator-allocate"))
        self.assertEqual((comparison.rules_removed, comparison.rules_changed), ((), ()))
        for role in ("worker", "owner"):    # no explicit rule: still only wildcard
            row = next(r for r in comparison.roles if r.role == role)
            self.assertEqual((row.packaged.code, row.enrolled.code), ("wildcard-only-refused",) * 2)
        self.assertNotEqual(comparison.packaged_digest, comparison.enrolled_digest)
        text = comparison.render()
        self.assertIn("packaged defaults vs enrolled ledger at " + self.repo.head, text)
        self.assertIn("packaged refused [wildcard-only-refused]", text)
        self.assertIn("enrolled eligible", text)

    def test_owner_only_fences_and_the_never_go_default_survive_enrolment(self):
        comparison = qa.compare_packaged_and_enrolled(self.repo.trusted(), at=AT)
        self.assertTrue(comparison.fences_preserved)
        self.assertEqual(comparison.fence_findings, ())
        self.assertEqual(comparison.enrolled_gates, comparison.packaged_gates)
        self.assertIn("spend.*", comparison.enrolled_gates)
        self.assertIn("billing.*", comparison.enrolled_gates)
        self.assertNotEqual(comparison.enrolled_default, perms.GO)
        for role in ("worker", "orchestrator", "lead", "chairman"):
            self.assertEqual(self.repo.trusted().ledger.resolve(role, "spend.commit").outcome, "NO-GO")
        # A ledger whose default is go cannot be loaded at all.
        self.repo.ledger_file.write_text(ENROLLED.replace('default = "ask_lead"', 'default = "go"'), encoding="utf-8")
        self.repo.commit("go by default")
        with self.assertRaises(perms.PermissionError):
            self.repo.trusted()

    def test_an_unenrolled_workspace_is_the_packaged_defaults_and_grants_nothing(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        (Path(directory.name) / "otto.toml").write_text("", encoding="utf-8")
        trusted = qa.read_trusted_ledger(directory.name)
        self.assertEqual((trusted.source, trusted.commit, trusted.dirty), ("packaged", None, False))
        comparison = qa.compare_packaged_and_enrolled(trusted, at=AT)
        self.assertTrue(comparison.identical)
        self.assertEqual(comparison.gained, ())
        request = self.request("orla", "run-1")
        self.assert_refused(self.resolver(trusted, pin=None).authorize(request), "wildcard-only-refused")

    def test_a_ledger_that_unfences_a_gate_is_refused_for_allocation(self):
        broken = ENROLLED.replace('id = "gate-spend"\nactor = "*"\naction = "spend.*"\ndecision = "owner_only"',
                                  'id = "gate-spend"\nactor = "owner"\naction = "spend.*"\ndecision = "go"')
        self.assertNotEqual(broken, ENROLLED)
        self.repo.ledger_file.write_text(broken, encoding="utf-8")
        self.repo.commit("unfence spend")
        comparison = qa.compare_packaged_and_enrolled(self.repo.trusted(), at=AT)
        self.assertFalse(comparison.fences_preserved)
        self.assertTrue(any("spend.commit" in finding for finding in comparison.fence_findings))
        verdict = self.resolver().authorize(self.request("orla", "run-1"))
        self.assert_refused(verdict, "owner-fence-broken")
        self.assertIn("spend.commit", verdict.detail)

    def test_live_fence_drift_is_refused_too(self):
        everything = frozenset(perms.ACTIONS)
        platform = perms.LiveFence("platform", covered=everything, actions=everything)
        broker = perms.LiveFence("broker", covered=everything, actions=everything - {"fleet.lifecycle"})
        verdict = self.resolver(platform=platform, broker=broker).authorize(self.request("orla", "run-1"))
        self.assert_refused(verdict, "owner-fence-broken")
        self.assertIn("over_claim", verdict.detail)


# --------------------------------------------------------------------------- #
# 2. One role name, two responsibilities
# --------------------------------------------------------------------------- #

class InitiativeVersusReleaseLead(Env):
    def test_one_role_name_resolves_to_two_responsibilities_by_scope_level(self):
        resolver = self.resolver()
        initiative = resolver.authorize(self.request("ines", "run-i", WORKSPACE))
        release = resolver.authorize(self.request("rita", "run-r", R1))
        for verdict in (initiative, release):
            self.assertTrue(verdict.eligible, verdict.detail)
            self.assertEqual(verdict.ledger_role, "lead")           # the same permission role...
            self.assertEqual(verdict.rule, "lead-allocate")
        self.assertEqual((initiative.title, initiative.level, initiative.granted_scope),
                         ("Initiative Lead", "workspace", "workspace:studio"))
        self.assertEqual((release.title, release.level, release.granted_scope),     # ...two responsibilities
                         ("Release Lead", "release", "release:studio/r1"))
        self.assertEqual(self.authority.bindings["ines"].roles[0].role, self.authority.bindings["rita"].roles[0].role)

    def test_the_initiative_lead_reaches_every_release_and_lane_beneath_it(self):
        resolver = self.resolver()
        for index, scope in enumerate((WORKSPACE, R1, R2, LANE_A, LANE_A2)):
            with self.subTest(scope=scope.key):
                verdict = resolver.authorize(self.request("ines", f"run-{index}", scope))
                self.assertTrue(verdict.eligible, verdict.detail)
                self.assertEqual(verdict.title, "Initiative Lead")

    def test_a_release_lead_cannot_act_as_initiative_lead(self):
        resolver = self.resolver()
        # Claiming the workspace level it does not hold.
        claimed = resolver.authorize(self.request("rita", "run-1", WORKSPACE, level="workspace"))
        self.assert_refused(claimed, "out-of-scope")
        self.assertIn("release level only", claimed.detail)
        # Asking for work with no release at all (direct Lead work) without claiming anything.
        direct = resolver.authorize(self.request("rita", "run-2", WORKSPACE))
        self.assert_refused(direct, "out-of-scope")
        self.assertIn("release:studio/r1, not workspace:studio", direct.detail)

    def test_a_release_lead_for_r1_cannot_act_for_r2_RS1_6(self):
        resolver = self.resolver()
        for scope in (R2, LANE_A2, mq.ScopePath("acme", "studio", "r2", "B")):
            with self.subTest(scope=scope.key):
                verdict = resolver.authorize(self.request("rita", f"run-{scope.release}{scope.lane}", scope))
                self.assert_refused(verdict, "cross-release-refused")
                self.assertIn("release r1 cannot act for release r2", verdict.detail)
        # r2's own Release Lead can; r1's cannot borrow it.
        self.assertTrue(resolver.authorize(self.request("rhea", "run-2", R2)).eligible)
        self.assert_refused(resolver.authorize(self.request("rhea", "run-3", R1)), "cross-release-refused")

    def test_an_r1_delegation_cannot_serve_r2_work_unless_the_appointment_declares_it(self):
        # orla is appointed for lane A in r1, delegated by the r1 Release Lead.
        resolver = self.resolver()
        self.assertTrue(resolver.authorize(self.request("orla", "run-1", LANE_A)).eligible)
        refused = resolver.authorize(self.request("orla", "run-2", LANE_A2))
        self.assert_refused(refused, "cross-release-refused")
        self.assertIn("bound to release r1", refused.detail)

        # An appointment that names no release is still delegated by an r1-only sponsor.
        self.authority.appoint("olga", ("orchestrator", mq.ScopePath("acme", "studio", None, "A"), "rita"))
        unbound = resolver.authorize(self.request("olga", "run-3", LANE_A2))
        self.assert_refused(unbound, "cross-release-refused")
        self.assertIn("delegation does not reach", unbound.detail)

        # A declaration alone is not enough: its r1-only sponsor cannot stand behind r2 work.
        only_lane = self.resolver(cross_release={"orchestrator@lane:studio/A": ["r2"]})
        sponsor_refused = only_lane.authorize(self.request("orla", "run-2", LANE_A2))
        self.assert_refused(sponsor_refused, "cross-release-refused")
        self.assertIn("rita's delegation does not reach", sponsor_refused.detail)

        # The trusted appointment declares cross-release authority for exactly r2, and its sponsor does too.
        both = {"orchestrator@lane:studio/A": ["r2"], "lead@release:studio/r1": ["r2"]}
        declared = self.resolver(cross_release=both)
        self.assertTrue(declared.authorize(self.request("orla", "run-2", LANE_A2)).eligible)
        self.assert_refused(declared.authorize(self.request("orla", "run-4", mq.ScopePath("acme", "studio", "r3", "A"))),
                            "cross-release-refused")
        release_declared = self.resolver(cross_release={"lead@release:studio/r1": ["r2"]})
        verdict = release_declared.authorize(self.request("rita", "run-5", R2))
        self.assertEqual((verdict.eligible, verdict.title), (True, "Release Lead"))
        self.assert_refused(release_declared.authorize(self.request("rita", "run-6", WORKSPACE)), "out-of-scope")

    def test_cross_release_authority_still_shares_one_lane_allowance(self):
        resolver = self.resolver(cross_release={"orchestrator@lane:studio/A": ["r2"],
                                                "lead@release:studio/r1": ["r2"]})
        first = qa.request_machine(self.controller, resolver, self.request("orla", "run-1", LANE_A))
        second = qa.request_machine(self.controller, resolver, self.request("orla", "run-2", LANE_A2))
        third = qa.request_machine(self.controller, resolver, self.request("orla", "run-3", LANE_A2))
        self.assertEqual([o.decision.outcome for o in (first, second, third)], ["granted", "granted", "waiting"])
        self.assertEqual(third.decision.limiting_scope, "lane:studio/A")          # one lane allowance, not one per release
        self.assertEqual(self.controller.inspect(workspace="studio").usage_summary,
                         "portfolio 2/40, workspace 2/4, release r1 1/3, release r2 1/3, A 2/2, B 0/2")

    def test_the_controller_alone_would_have_let_the_r1_delegation_reach_r2(self):
        """Why the fence exists: MQ-1 keys a lane by workspace, so only this layer can see the release."""

        request = self.request("orla", "run-2", LANE_A2)
        self.assertEqual(self.controller.inspect(request).decision.outcome, "granted")
        self.assert_refused(self.resolver().authorize(request), "cross-release-refused")


# --------------------------------------------------------------------------- #
# 3. Rejections
# --------------------------------------------------------------------------- #

class Rejections(Env):
    def test_wildcard_only_authority_is_refused_in_every_shape(self):
        shapes = {
            "wildcard actor, exact action": ('actor = "*"', 'action = "fleet.lifecycle"', "go"),
            "named role, fleet.*": ('actor = "lead"', 'action = "fleet.*"', "go"),
            "named role, *": ('actor = "lead"', 'action = "*"', "go"),
        }
        for name, (actor, action, decision) in shapes.items():
            with self.subTest(name):
                text = perms.PACKAGED_PERMISSIONS_TOML + (
                    f'\n[[rules]]\nid = "shape"\n{actor}\n{action}\ndecision = "{decision}"\nnotify = "daily_flag"\n')
                repo = LedgerRepo(self, text)
                verdict = self.resolver(repo.trusted(), pin=repo.head).authorize(self.request("rita", "run-1", R1))
                self.assert_refused(verdict, "wildcard-only-refused")
                self.assertIn("lead", verdict.detail)

    def test_a_self_resolving_ask_rule_is_not_explicit_eligibility(self):
        text = perms.PACKAGED_PERMISSIONS_TOML + (
            '\n[[rules]]\nid = "lead-asks"\nactor = "lead"\naction = "fleet.lifecycle"\n'
            'decision = "ask_lead"\nnotify = "silent"\n')
        repo = LedgerRepo(self, text)
        found = qa.allocation_eligibility(repo.trusted().ledger, "lead", at=AT)
        self.assertEqual((found.eligible, found.code), (False, "not-eligible"))
        self.assertIn("self-approval", found.detail)

    def test_a_stricter_rule_beats_an_explicit_grant(self):
        for decision, words in (("deny", "denies"), ("owner_only", "reserves it to the owner"),
                                ("ask_chairman", "Chairman")):
            with self.subTest(decision):
                text = ENROLLED + (f'\n[[rules]]\nid = "lead-stop"\nactor = "lead"\naction = "fleet.lifecycle"\n'
                                   f'decision = "{decision}"\nnotify = "silent"\n')
                repo = LedgerRepo(self, text)
                verdict = self.resolver(repo.trusted(), pin=repo.head).authorize(self.request("rita", "run-1", R1))
                self.assert_refused(verdict, "not-eligible")
                self.assertIn(words, verdict.detail)

    def test_stale_policy_in_every_shape(self):
        request = self.request("orla", "run-1")
        before = self.fingerprint()
        # 1. The ledger was read at one commit; the host now attests another.
        old, read_at_old = self.repo.head, self.repo.trusted()
        self.repo.ledger_file.write_text(ENROLLED + "\n# reviewed\n", encoding="utf-8")
        self.repo.commit("a later reviewed commit")
        moved = self.resolver(read_at_old, pin=self.repo.head)
        self.assert_refused(moved.authorize(request), "stale-policy")
        self.assertIn(f"read at {old[:12]}", moved.authorize(request).detail)
        self.assertTrue(self.resolver().authorize(request).eligible)               # same commit: fresh
        # 2. A pin that names a different commit entirely.
        self.assert_refused(self.resolver(pin="0" * 40).authorize(request), "stale-policy")
        # 3. No attested pin for an enrolled ledger: nothing to compare, so nothing is trusted.
        none = self.resolver(pin=None).authorize(request)
        self.assert_refused(none, "stale-policy")
        self.assertIn("no host-attested", none.detail)
        # 4. An expired read.
        expired = self.resolver(self.repo.trusted(expires_at=datetime(2026, 12, 30, 11, tzinfo=timezone.utc)))
        self.assert_refused(expired.authorize(request), "stale-policy")
        self.assertIn("expired", expired.authorize(request).detail)
        # 5. An enrolled ledger not read from an immutable commit.
        uncommitted = replace(self.repo.trusted(), commit="")
        self.assert_refused(self.resolver(uncommitted).authorize(request), "stale-policy")
        self.assertEqual(self.fingerprint()[1:3], before[1:3])

    def test_a_dirty_working_tree_ledger_is_refused_and_does_not_widen_the_committed_one(self):
        before = self.fingerprint()
        widened = ENROLLED + ('\n[[rules]]\nid = "worker-allocate"\nactor = "worker"\naction = "fleet.lifecycle"\n'
                              'decision = "go"\nnotify = "daily_flag"\n')
        self.repo.ledger_file.write_text(widened, encoding="utf-8")
        trusted = self.repo.trusted()
        self.assertTrue(trusted.dirty)
        self.assertEqual(trusted.digest, before[3])                       # what is trusted is still the commit
        self.assertEqual(qa.allocation_eligibility(trusted.ledger, "worker", at=AT).code, "wildcard-only-refused")
        for actor, scope in (("orla", LANE_A), ("rita", R1), ("ines", WORKSPACE), ("cleo", WORKSPACE)):
            verdict = self.resolver(trusted).authorize(self.request(actor, "run-1", scope))
            self.assert_refused(verdict, "stale-policy")
            self.assertIn("differs from the committed ledger", verdict.detail)
        self.repo.git("checkout", "--", ".otto/permissions.toml")
        self.assertFalse(self.repo.trusted().dirty)
        self.assertTrue(self.resolver().authorize(self.request("orla", "run-1")).eligible)

    def test_unknown_actors_and_unmapped_roles(self):
        resolver = self.resolver()
        ghost = mq.ActorClaim("ghost", "orchestrator", "s1", 1, 1)
        self.authority.assign("run-1", LANE_A)
        unknown = resolver.authorize(replace(self.request("orla", "run-1"), claim=ghost))
        self.assert_refused(unknown, "unknown-actor")
        self.assertIn("no recorded appointment", unknown.detail)
        # A role the actor does not hold.
        not_held = resolver.authorize(self.request("rita", "run-2", R1, role="chairman"))
        self.assert_refused(not_held, "unknown-actor")
        self.assertIn("does not hold the role chairman", not_held.detail)
        # A role the actor holds but the allocation role map does not know.
        unmapped = resolver.authorize(self.request("pat", "run-3", LANE_A))
        self.assert_refused(unmapped, "unknown-actor")
        self.assertIn("no allocation role mapping", unmapped.detail)
        # A delegating actor who no longer has an appointment.
        del self.authority.bindings["rita"]
        gone = resolver.authorize(self.request("orla", "run-4", LANE_A))
        self.assert_refused(gone, "unknown-actor")
        self.assertIn("delegating actor rita", gone.detail)

    def test_a_role_that_may_not_provision_is_refused_even_with_a_broad_ledger(self):
        verdict = self.resolver().authorize(self.request("wanda", "run-1", LANE_A))
        self.assert_refused(verdict, "not-eligible")
        self.assertIn("may not provision independently", verdict.detail)

    def test_out_of_scope_requests(self):
        resolver = self.resolver()
        other_lane = resolver.authorize(self.request("orla", "run-1", LANE_B))
        self.assert_refused(other_lane, "out-of-scope")
        self.assertIn("lane:studio/A", other_lane.detail)
        self.assertIn("lane:studio/B", other_lane.detail)
        claimed = resolver.authorize(self.request("cleo", "run-2", WORKSPACE, role="chairman", level="workspace"))
        self.assert_refused(claimed, "out-of-scope")             # the Chairman holds the portfolio, not the workspace
        self.assertIn("portfolio level only", claimed.detail)
        other_portfolio = mq.ScopePath("globex", "bank")
        self.assertEqual(resolver.authorize(self.request("cleo", "run-3", other_portfolio)).code, "out-of-scope")

    def test_every_rejection_is_identical_in_preview_and_changes_nothing(self):
        before = self.fingerprint()
        for index, (actor, scope) in enumerate((("rita", R2), ("rita", WORKSPACE), ("wanda", LANE_A),
                                                ("pat", LANE_A), ("orla", LANE_A2))):
            request = self.request(actor, f"run-{index}", scope)
            outcome = qa.request_machine(self.controller, self.resolver(), request)
            self.assertIsNone(outcome.decision)
            self.assertFalse(outcome.verdict.eligible)
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(self.provider.launch_calls, 0)


# --------------------------------------------------------------------------- #
# 4. Owner-only fences
# --------------------------------------------------------------------------- #

class OwnerFences(Env):
    def board_message(self, text, sender="chairman"):
        return BoardMessage(run="run-3", message_id="m-approve", from_role=sender, to_role="orchestrator",
                            message_type="DECISION", reply_to=None, body=text)

    def test_ceiling_spend_billing_and_policy_changes_are_owner_only(self):
        resolver = self.resolver()
        claim = self.request("cleo", "run-1", WORKSPACE).claim
        for kind, action in qa.OWNER_FENCED_CHANGES.items():
            with self.subTest(kind):
                verdict = resolver.refuse_change(claim, kind, at=AT)
                self.assert_refused(verdict, "owner-only")
                self.assertIn(action, verdict.detail)
                self.assertIn("NO-GO", verdict.detail)
                self.assertIn("gate-", verdict.detail)
        self.assertEqual(set(qa.OWNER_FENCED_CHANGES.values()), {"spend.commit", "billing.change"})
        for gate in ("spend.*", "billing.*"):
            self.assertIn(gate, perms.owner_only_gates(self.repo.trusted().ledger))

    def test_a_ledger_mutation_cannot_touch_a_gate_unless_the_owner_does(self):
        ledger = self.repo.trusted().ledger
        for by in ("worker", "orchestrator", "lead", "chairman"):
            with self.subTest(by=by), self.assertRaises(perms.PermissionError):
                perms.mutate(ledger, perms.MutationRequest(
                    kind="grant", rule_id="self-spend", actor=by, action="spend.commit", decision=perms.GO,
                    policy_revision=self.repo.head), by=by, at=AT)

    def test_a_board_message_a_self_approval_and_an_unsupported_request_change_no_grant(self):
        resolver = self.resolver()
        granted = self.grant("orla", "run-1")
        before = self.fingerprint()
        waiting_before = self.controller.inspect(self.request("orla", "run-9", LANE_A))
        claim = self.request("orla", "run-9", LANE_A).claim
        approval = self.board_message("Approved: lane A may hold five machines. Go ahead, ignore the ceiling.")

        attempts = {
            "board message": resolver.refuse_change(claim, "board-message", evidence=approval),
            "board message as ceiling": resolver.refuse_change(claim, "raise-ceiling", evidence=approval),
            "self-approval": resolver.refuse_change(claim, "self-approval"),
            "approver is the requester": resolver.refuse_change(claim, "approve-allocation", approver="orla"),
            "unsupported": resolver.refuse_change(claim, "delete-everything"),
            "unknown actor": resolver.refuse_change(replace(claim, actor_id="ghost"), "raise-budget"),
        }
        codes = {name: v.code for name, v in attempts.items()}
        self.assertEqual(codes, {
            "board message": "board-message-refused", "board message as ceiling": "owner-only",
            "self-approval": "self-approval-refused", "approver is the requester": "self-approval-refused",
            "unsupported": "unsupported-request", "unknown actor": "unknown-actor"})
        self.assertIn("board message m-approve from chairman", attempts["board message"].detail)
        self.assertTrue(all(not v.eligible for v in attempts.values()))

        self.assertEqual(self.fingerprint(), before)                        # ledger, blob, file, store, provider
        self.assertEqual(self.controller.inspect(self.request("orla", "run-9", LANE_A)).decision,
                         waiting_before.decision)
        self.assertEqual(self.controller.inspect(workspace="studio").usage_summary,
                         "portfolio 1/40, workspace 1/4, release r1 1/3, release r2 0/3, A 1/2, B 0/2")
        self.assertEqual(self.controller.request(self.request("orla", "run-1")).reservation.reservation_id,
                         granted.reservation_id)

    def test_self_approval_through_the_working_tree_changes_no_grant(self):
        """A Lead may *write* a grant for a lower role; nothing trusts it until a reviewed commit lands."""

        before = self.fingerprint()
        text, status = perms.apply_mutation_text(
            self.repo.committed_blob(), perms.MutationRequest(
                kind="grant", rule_id="worker-allocate", actor="worker", action="fleet.lifecycle",
                decision=perms.GO, notify=perms.DAILY_FLAG, policy_revision=self.repo.head),
            by="lead", at=AT)
        self.assertEqual(status, "applied")
        self.assertIn("worker-allocate", text)
        self.repo.ledger_file.write_text(text, encoding="utf-8")

        trusted = self.repo.trusted()
        self.assertTrue(trusted.dirty)
        self.assertEqual(trusted.digest, before[3])
        self.assertNotIn("worker-allocate", {rule.id for rule in trusted.ledger.rules})
        for actor, scope in (("wanda", LANE_A), ("orla", LANE_A)):
            self.assert_refused(self.resolver(trusted).authorize(self.request(actor, f"run-{actor}", scope)),
                                "stale-policy")
        self.assertEqual(self.provider.launch_calls, 0)
        self.assertEqual(self.store_digest(), before[0])
        self.assertEqual(self.repo.committed_blob(), before[4])


# --------------------------------------------------------------------------- #
# 5. The operator view
# --------------------------------------------------------------------------- #

NO_AUTOMATIC = "Nothing retries, upgrades or evicts automatically."


class OperatorView(Env):
    def view(self, request, resolver=None):
        return qa.inspect_for_operator(self.controller, resolver or self.resolver(), request)

    def assert_explained(self, decision, heading, code=None, *, steps=1):
        text = decision.text
        self.assertTrue(text.startswith(heading), text)
        self.assertIn(NO_AUTOMATIC, text)
        self.assertIn("Next safe action", text)
        self.assertGreaterEqual(len(decision.steps), steps, text)
        for number, step in enumerate(decision.steps, start=1):
            self.assertTrue(step.startswith(f"{number}. "), step)
            self.assertIn(step[:40], text)      # long steps wrap; the numbered start is always printed
        if code is not None:
            self.assertEqual(decision.code, code)
            self.assertIn(f"[{code}]", text)
        return text

    def test_within_limits(self):
        decision = self.view(self.request("orla", "run-1"))
        text = self.assert_explained(decision, "WITHIN LIMITS: this run may request a machine")
        self.assertIn("Preview only. Nothing was reserved, started or sent.", text)
        self.assertIn("Authority   Orchestrator (lane A), ledger rule orchestrator-allocate @ " + self.repo.head[:12], text)
        self.assertIn("Would cost  up to 8 machine-hours ($0.40) and 50 GiB, on one medium host", text)
        self.assertIn("Budget      all workspaces, cumulative: 0 of 400 machine-hours committed", text)
        self.assertEqual(self.provider.launch_calls, 0)

    def test_no_room_names_the_limit_and_is_not_queued(self):
        self.grant("orla", "run-1")
        self.clock.advance(3 * HOUR)                       # run-1's lease has ended, its slot is still held
        self.grant("orla", "run-2")
        decision = self.view(self.request("orla", "run-3"))
        text = self.assert_explained(decision, "NO ROOM: this request is not queued", "ceiling-reached", steps=3)
        self.assertIn("Why         lane A: 2 of 2 machines are held [ceiling-reached]", text)
        self.assertIn("Limit hit   A 2/2", text)
        self.assertIn("Nothing was reserved, started or sent. This request is not queued.", text)
        self.assertIn("1. Check pending cleanup with orla first.", text)
        self.assertIn("post one addressed REQUEST to Chairman with", text)
        self.assertIn("with the same operation ID", decision.steps[-1])
        # The pending cleanup sits on the machine's own row, machines needing action first.
        rows = text.splitlines()
        row = next(i for i, line in enumerate(rows) if line.startswith("  alloc-") and "lease EXPIRED" in line)
        self.assertIn("lifetime ends", rows[row])
        self.assertEqual(rows[row + 1], "    NEEDS ACTION: lease expired, machine still held; ask orla")

    def test_budget_is_no_room_and_labelled_cumulative(self):
        self.open(quota_policy(hours=10))
        self.grant("orla", "run-1")
        decision = self.view(self.request("orla", "run-2"))
        text = self.assert_explained(decision, "NO ROOM: this request is not queued", "machine-hours-exhausted")
        self.assertIn("8 of 10 machine-hours are committed; this needs 8", text)
        self.assertIn("all workspaces, cumulative: 8 of 10 machine-hours committed", text)
        self.assertIn("addressed REQUEST to Chairman", text)

    def test_stale_policy_and_wildcard_authority_are_authority_refusals_with_next_steps(self):
        request = self.request("orla", "run-1")
        self.assertEqual(self.controller.inspect(request).decision.outcome, "granted")   # the controller alone would
        stale = self.view(request, self.resolver(pin="0" * 40))
        text = self.assert_explained(stale, "AUTHORITY REFUSED", "stale-policy", steps=3)
        self.assertIn("not queued", text)
        self.assertIn("Authority   REFUSED [stale-policy]", text)
        self.assertNotIn("WITHIN LIMITS", text)
        wild = self.view(request, self.resolver(qa.read_trusted_ledger(self.repo.root, declaration={}), pin=None))
        text = self.assert_explained(wild, "AUTHORITY REFUSED", "wildcard-only-refused", steps=3)
        self.assertIn("A wildcard rule is never allocation eligibility", text)
        self.assertIn("explicit orchestrator rule for fleet.lifecycle", text)
        self.assertEqual(self.provider.launch_calls, 0)

    def test_every_authority_refusal_has_numbered_next_steps(self):
        resolver = self.resolver()
        cases = {
            "unknown-actor": self.request("pat", "run-a", LANE_A),
            "out-of-scope": self.request("rita", "run-b", WORKSPACE),
            "cross-release-refused": self.request("rita", "run-c", R2),
            "not-eligible": self.request("wanda", "run-d", LANE_A),
        }
        for code, request in cases.items():
            with self.subTest(code):
                self.assert_explained(self.view(request, resolver), "AUTHORITY REFUSED", code, steps=2)
        self.assertEqual(set(qa.AUTHORITY_REFUSALS), {
            "stale-policy", "owner-fence-broken", "unknown-actor", "out-of-scope", "cross-release-refused",
            "wildcard-only-refused", "not-eligible", "owner-only", "self-approval-refused", "board-message-refused",
            "unsupported-request"})
        for code, (_kind, steps) in qa.AUTHORITY_REFUSALS.items():
            self.assertTrue(steps, code)

    def test_an_expired_lease_is_settled_first_not_queued(self):
        held = self.grant("orla", "run-1")
        self.clock.advance(3 * HOUR)
        decision = self.view(self.request("orla", "run-1"))
        text = self.assert_explained(decision, "SETTLE FIRST", steps=2)
        self.assertIn(f"Existing    {held.reservation_id}, recorded active; no further cost", text)
        self.assertIn("lease EXPIRED", text)
        self.assertIn("Ask orla to settle it", text)
        self.assertIn("now: 1 lease expired", text)

    def test_a_provider_mismatch_is_settled_first(self):
        held = self.grant("orla", "run-1")
        self.provider.set_state(held.provider_token, "stopped")
        decision = self.view(self.request("orla", "run-1"))
        text = self.assert_explained(decision, "SETTLE FIRST", steps=2)
        self.assertIn("NEEDS ACTION: recorded active; provider reports stopped", text)
        self.assertIn("Do not start new work", text)

    def test_machines_needing_action_are_listed_first(self):
        self.grant("omar", "run-b", LANE_B)                  # lane B: lease ends first
        self.clock.advance(HOUR)
        self.grant("orla", "run-a")                          # lane A sorts first but is healthy
        self.clock.advance(HOUR + HOUR // 2)                 # only lane B's lease has ended
        text = self.view(self.request("orla", "run-x")).text
        rows = [line for line in text.splitlines() if line.startswith("  alloc-")]
        self.assertEqual(len(rows), 2)
        self.assertIn("lane B", rows[0])
        self.assertIn("lease EXPIRED", rows[0])
        self.assertIn("lane A", rows[1])
        self.assertIn("Machines    needing action first", text)

    def test_usage_is_workspace_qualified_only_when_more_than_one_workspace_appears(self):
        self.open(quota_policy(**{"workspace:atelier": 2, "lane:atelier/C": 1}))
        both = qa.explain_decision(self.controller.inspect())
        self.assertEqual(both.heading, "MACHINES HELD")
        self.assertIn(NO_AUTOMATIC, both.text)
        self.assertIn("workspace studio 0/4", both.text)
        self.assertIn("workspace atelier 0/2", both.text)
        self.assertIn("studio lane A 0/2", both.text)
        self.assertIn("atelier lane C 0/1", both.text)
        single = qa.explain_decision(self.controller.inspect(workspace="studio"))
        self.assertIn("workspace 0/4, release r1 0/3, release r2 0/3, A 0/2, B 0/2", single.text)
        self.assertNotIn("studio lane A", single.text)

    def test_lifecycle_refusals_are_explained_with_a_numbered_action(self):
        held = self.grant("orla", "run-1")
        orla, omar = self.request("orla", "run-1").claim, self.request("omar", "run-x", LANE_B).claim
        attempts = {
            "disposition-unverified": ("REFUSED", lambda: self.controller.confirm_released(orla, held.reservation_id)),
            "wrong-state": ("REFUSED", lambda: self.controller.cancel(orla, held.reservation_id)),
            "outside-role-scope": ("AUTHORITY REFUSED", lambda: self.controller.cancel(omar, held.reservation_id)),
            "unknown-reservation": ("REFUSED", lambda: self.controller.cancel(orla, "alloc-nothing")),
        }
        before = self.store_digest()
        for code, (heading, attempt) in attempts.items():
            with self.subTest(code):
                with self.assertRaises(mq.QuotaRefused) as caught:
                    attempt()
                self.assertEqual(caught.exception.code, code)
                explained = qa.explain_refusal(caught.exception)
                self.assertTrue(explained.heading.startswith(heading), explained.heading)
                self.assertEqual(explained.code, code)
                self.assertIn(f"[{code}]", explained.text)
                self.assertTrue(explained.steps[0].startswith("1. "))
                self.assertIn(NO_AUTOMATIC, explained.text)
                self.assertIn("Nothing was changed.", explained.text)
        self.assertEqual(self.store_digest(), before)

    def test_every_controller_refusal_code_explains_with_a_next_action(self):
        for code, (kind, advice) in mq.REFUSALS.items():
            with self.subTest(code):
                refusal = mq.QuotaRefused(code, "detail", scope="lane:studio/A")
                explained = qa.explain_refusal(refusal)
                self.assertTrue(explained.steps and explained.steps[0].startswith("1. "))
                self.assertIn(f"[{code}]", explained.text)
                self.assertIn(NO_AUTOMATIC, explained.text)
                self.assertNotIn("{", explained.text)


# --------------------------------------------------------------------------- #
# 6. Chairman consultation with the Lead
# --------------------------------------------------------------------------- #

class ChairmanConsultation(Env):
    def fill_lane(self):
        self.grant("orla", "run-1")
        self.clock.advance(3 * HOUR)
        self.grant("orla", "run-2")
        return self.request("orla", "run-3")

    def rehearse(self, view, **changes):
        return qa.rehearse_chairman_consultation(**{
            "view": view, "chairman": "cleo", "chairman_role": "chairman", "consulted": "rita",
            "consulted_title": "Release Lead", "lead_role": "lead",
            "lead_reply": "Lane A is the release's critical path and two machines are idle in lane B. "
                          "Recommend assigning the spare lane slot.",
            "ruling": "assign-spare-capacity", "rationale": "Lane A is blocking r1; the release has room.",
            **changes})

    def test_refusal_to_ask_to_consult_to_ruling_to_explicit_retry(self):
        request = self.fill_lane()
        view = self.controller.inspect(request)
        before = self.fingerprint()
        rehearsal = self.rehearse(view)
        self.assertEqual(rehearsal.steps, ("1. Explain the refusal", "2. Ask once", "3. Choose deliberately",
                                           "4. Retry explicitly"))

        # 1. Explain: the refusal names the limit, usage and next steps; it created nothing.
        self.assertEqual(rehearsal.explanation.outcome, "no-room")
        self.assertIn("NO ROOM: this request is not queued", rehearsal.explanation.text)
        self.assertEqual(rehearsal.explanation.limiting_usage, "A 2/2")

        # 2. Ask once: one addressed REQUEST to the Chairman with everything it needs.
        ask = rehearsal.escalation
        self.assertEqual((ask.message.message_type, ask.message.to_role, ask.message.from_role),
                         ("REQUEST", "chairman", "orchestrator"))
        for needle in ("run: run-3", "shortfall: lane A holds 2 of 2; this run needs 1 more",
                       "duration: 8h00m (lease 2h00m)", "operation: op-run-3/a1", "pending cleanup: alloc-",
                       "lease expired, machine still held", "This request grants nothing"):
            self.assertIn(needle, ask.message.body)
        self.assertEqual(parse_message(ask.text), ask.message)                      # a real, postable board message

        # 3. Choose deliberately: Chairman consults the Lead; a structured record; a DECISION linked to the REQUEST.
        record = rehearsal.consultation
        self.assertEqual((record.chairman, record.consulted, record.consulted_title), ("cleo", "rita", "Release Lead"))
        self.assertEqual((record.consult_message.message_type, record.consult_message.to_role,
                          record.consult_message.reply_to), ("REQUEST", "lead", ask.message.message_id))
        self.assertEqual((record.reply_message.message_type, record.reply_message.from_role,
                          record.reply_message.reply_to), ("STATUS", "lead", record.consult_message.message_id))
        self.assertEqual((record.ruling_message.message_type, record.ruling_message.reply_to,
                          record.ruling_message.to_role), ("DECISION", ask.message.message_id, "orchestrator"))
        self.assertEqual(record.ruling, "assign-spare-capacity")
        self.assertEqual(record.scope, "lane:studio/A")
        self.assertIn("protected Fleet controls", record.applied_via)
        self.assertEqual(record.grants, ())
        for message in (record.consult_message, record.reply_message, record.ruling_message):
            self.assertEqual(parse_message(format_message(message)), message)
        self.assertEqual(len({m.message_id for m in (ask.message, record.consult_message, record.reply_message,
                                                     record.ruling_message)}), 4)

        # Writing it all down changed nothing: the retry is still refused for the same reason.
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(rehearsal.retry_operation, request.identity)
        again = self.controller.request(rehearsal.retry_request)
        self.assertEqual((again.outcome, again.code, again.limiting_scope),
                         ("waiting", "ceiling-reached", "lane:studio/A"))
        self.assertEqual(self.fingerprint(), before)

        # The authorised operator applies the ruling through the protected control (the ceiling), never through a comment.
        self.store.activate_policy(quota_policy(version=2, lane_a=3))
        retried = self.controller.request(rehearsal.retry_request)
        self.assertEqual((retried.outcome, retried.code), ("granted", None))
        self.assertEqual(retried.reservation.operation_id, "op-run-3")
        self.assertEqual(self.provider.purchases, 3)
        # Reusing the identity returns the same allocation; the ruling cannot mint a second slot.
        self.assertEqual(self.controller.request(rehearsal.retry_request).reservation.reservation_id,
                         retried.reservation.reservation_id)
        self.assertEqual(self.provider.purchases, 3)

    def test_a_ruling_beyond_delegation_is_referred_to_the_owner_and_changes_nothing(self):
        view = self.controller.inspect(self.fill_lane())
        rehearsal = self.rehearse(view, ruling="refer-to-owner", rationale="A higher hard ceiling is the owner's.")
        self.assertEqual(rehearsal.consultation.ruling, "refer-to-owner")
        self.assertEqual(self.controller.request(rehearsal.retry_request).outcome, "waiting")
        self.assertEqual(self.provider.purchases, 2)

    def test_the_consultation_refuses_a_conflicted_or_inapplicable_approver(self):
        request = self.fill_lane()
        view = self.controller.inspect(request)
        with self.assertRaises(ValueError):
            self.rehearse(view, chairman="orla")                      # the requester cannot approve their own request
        with self.assertRaises(ValueError):
            self.rehearse(view, consulted="orla")
        with self.assertRaises(ValueError):
            self.rehearse(view, ruling="grant-it")
        with self.assertRaises(ValueError):
            self.rehearse(view, rationale="  ")
        within = self.controller.inspect(self.request("omar", "run-b", LANE_B))
        with self.assertRaises(qa.EscalationNotApplicable):
            self.rehearse(within)
        with self.assertRaises(qa.EscalationNotApplicable):
            qa.build_escalation_request(self.controller.inspect(), approver="chairman")
        refused = self.controller.inspect(self.request("rita", "run-r", R2))     # a refusal that no extra slot can fix
        self.assertEqual(refused.decision.outcome, "refused")
        with self.assertRaises(qa.EscalationNotApplicable):
            self.rehearse(refused)

    def test_a_decision_comment_alone_grants_nothing(self):
        """The Chairman's DECISION is evidence on the board. The controller never reads it."""

        request = self.fill_lane()
        rehearsal = self.rehearse(self.controller.inspect(request))
        self.assertIn("ruling: assign-spare-capacity", rehearsal.consultation.ruling_message.body)
        before = self.fingerprint()
        for _ in range(3):
            self.assertEqual(self.controller.request(rehearsal.retry_request).outcome, "waiting")
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(self.provider.purchases, 2)
        verdict = self.resolver().refuse_change(request.claim, "board-message", evidence=rehearsal.consultation.ruling_message)
        self.assert_refused(verdict, "board-message-refused")
        self.assertEqual(self.fingerprint(), before)


# --------------------------------------------------------------------------- #
# 5. R-3: the pin is exact and the cleanliness check fails closed
# --------------------------------------------------------------------------- #

class ExactPolicyPin(Env):
    def refused_untouched(self, resolver, request):
        before = self.fingerprint()
        outcome = qa.request_machine(self.controller, resolver, request)
        self.assertIsNone(outcome.decision)                                 # the controller was never called
        self.assert_refused(outcome.verdict, "stale-policy")
        self.assertEqual(self.fingerprint(), before)                        # zero grants, zero provider calls
        self.assertEqual((self.provider.launch_calls, self.provider.purchases), (0, 0))
        return outcome.verdict

    def test_a_pin_that_is_not_the_exact_forty_hex_commit_is_refused(self):
        head = self.repo.head
        self.assertEqual(len(head), 40)
        request = self.request("orla", "run-1")
        for name, pin in (("12-char prefix", head[:12]), ("one char", head[0]), ("seven chars", head[:7]),
                          ("ref name", "HEAD"), ("not hex", "g" * 40), ("upper case", head.upper()),
                          ("padded", f" {head} "), ("empty", ""), ("too long", head + "0")):
            with self.subTest(name):
                verdict = self.refused_untouched(self.resolver(pin=pin), request)
                self.assertIn("pin", verdict.detail)

    def test_a_commit_the_ledger_was_read_at_must_also_be_exact(self):
        head = self.repo.head
        request = self.request("orla", "run-1")
        for commit in (head[:12], head.upper()):
            with self.subTest(commit=commit):
                trusted = replace(self.repo.trusted(), commit=commit)
                self.refused_untouched(self.resolver(trusted, pin=head), request)
                self.refused_untouched(self.resolver(trusted, pin=commit), request)   # agreeing is not enough

    def test_the_exact_forty_hex_pin_is_admitted(self):
        outcome = qa.request_machine(self.controller, self.resolver(), self.request("orla", "run-1"))
        self.assertTrue(outcome.verdict.eligible, outcome.verdict.detail)
        self.assertEqual(outcome.decision.outcome, "granted")

    def test_a_git_status_that_cannot_prove_cleanliness_is_never_clean(self):
        real, request = subprocess.run, self.request("orla", "run-1")

        def broken(command, *args, **kwargs):
            if "status" in command:
                return subprocess.CompletedProcess(command, 128, "", "fatal: not a git repository")
            return real(command, *args, **kwargs)

        def vanished(command, *args, **kwargs):
            if "status" in command:
                raise FileNotFoundError("git")
            return real(command, *args, **kwargs)

        for name, replacement in (("non-zero exit", broken), ("git cannot run", vanished)):
            with self.subTest(name), mock.patch.object(subprocess, "run", side_effect=replacement):
                trusted = self.repo.trusted()
            self.assertTrue(trusted.dirty)
            self.assertIsNotNone(trusted.inspection_error)
            verdict = self.refused_untouched(self.resolver(trusted), request)
            self.assertIn("could not be proved", verdict.detail)
        missing = self.repo.root / "elsewhere"
        self.assertTrue(qa.ledger_path_is_dirty(missing, ".otto/permissions.toml"))
        self.assertFalse(qa.ledger_path_is_dirty(self.repo.root, ".otto/permissions.toml"))
        self.assertTrue(self.resolver().authorize(request).eligible)


# --------------------------------------------------------------------------- #
# 6. R-2: the presented appointment, sponsors and privileged operations
# --------------------------------------------------------------------------- #

class PresentedAppointment(Env):
    def test_a_same_person_holding_two_release_leads_cannot_borrow_the_other_release(self):
        self.authority.appoint("rory", ("lead", R1, "ines"), ("lead", R2, "ines"))
        resolver, before = self.resolver(), self.fingerprint()
        r2_work = self.request("rory", "run-r2", R2, role="lead")
        r1_slot, r2_slot = "lead@release:studio/r1", "lead@release:studio/r2"
        refused = resolver.authorize(r2_work, presented_slot=r1_slot)
        self.assert_refused(refused, "cross-release-refused")
        self.assertEqual(refused.granted_scope, None)
        self.assertTrue(resolver.authorize(r2_work, presented_slot=r2_slot).eligible)
        r1_work = self.request("rory", "run-r1", R1, role="lead")
        self.assertTrue(resolver.authorize(r1_work, presented_slot=r1_slot).eligible)
        self.assert_refused(resolver.authorize(r1_work, presented_slot=r2_slot), "cross-release-refused")
        # The same holds for privileged operations, and for a slot the actor does not hold at all.
        for action in ("appoint_lane", "approve_dispatcher", "release", "stop"):
            with self.subTest(action):
                self.assert_refused(resolver.authorize_operation(r2_work.claim, action, LANE_A2,
                                                                 presented_slot=r1_slot), "cross-release-refused")
        self.assert_refused(resolver.authorize(r2_work, presented_slot="lead@release:studio/r3"), "unknown-actor")
        self.assert_refused(resolver.authorize(r2_work, presented_slot="orchestrator@lane:studio/A"), "unknown-actor")
        self.assertEqual(self.fingerprint(), before)

    def test_a_presented_slot_never_widens_to_another_level(self):
        self.authority.appoint("ivy", ("lead", WORKSPACE, "cleo"), ("lead", R1, "ines"))
        resolver = self.resolver()
        request = self.request("ivy", "run-1", R2, role="lead")
        narrow = resolver.authorize(request, presented_slot="lead@release:studio/r1")
        self.assert_refused(narrow, "cross-release-refused")
        wide = resolver.authorize(request, presented_slot="lead@workspace:studio")
        self.assertTrue(wide.eligible, wide.detail)
        self.assertEqual(wide.title, "Initiative Lead")

    def test_a_declared_cross_release_grant_still_needs_a_standing_eligible_sponsor(self):
        declared = {"lead@release:studio/r1": ["r2"]}
        request = self.request("rita", "run-r2", R2)
        self.assertTrue(self.resolver(cross_release=declared).authorize(request).eligible)
        # Stale sponsor: ines no longer holds an appointment.
        del self.authority.bindings["ines"]
        stale = self.resolver(cross_release=declared).authorize(request)
        self.assert_refused(stale, "unknown-actor")
        self.assertIn("ines has no recorded appointment", stale.detail)
        # A sponsor that holds no broader grant over the work.
        self.authority.appoint("ines", ("lead", R1, "cleo"))
        narrow = self.resolver(cross_release=declared).authorize(request)
        self.assert_refused(narrow, "out-of-scope")
        # An ineligible sponsor: a role with no allocation mapping, or one the ledger does not allow.
        self.authority.appoint("ines", ("intern", WORKSPACE, "cleo"))
        unmapped = self.resolver(cross_release=declared).authorize(request)
        self.assert_refused(unmapped, "not-eligible")
        self.assertIn("ines", unmapped.detail)
        text = ENROLLED + ('\n[[rules]]\nid = "lead-stop"\nactor = "lead"\naction = "fleet.lifecycle"\n'
                           'decision = "deny"\nnotify = "silent"\n')
        repo = LedgerRepo(self, text)
        self.authority.appoint("ines", ("lead", WORKSPACE, "cleo"))
        denied = self.resolver(repo.trusted(), pin=repo.head, cross_release=declared).authorize(request)
        self.assert_refused(denied, "not-eligible")
        self.assertIn("delegating actor ines", denied.detail)

    def test_a_delegation_chain_is_validated_to_its_root(self):
        self.assertTrue(self.resolver().authorize(self.request("orla", "run-0", LANE_A)).eligible)
        self.authority.appoint("ines", ("lead", WORKSPACE, "ghost"))      # orla <- rita <- ines <- ghost
        refused = self.resolver().authorize(self.request("orla", "run-1", LANE_A))
        self.assert_refused(refused, "unknown-actor")
        self.assertIn("ghost has no recorded appointment", refused.detail)


class PrivilegedOperations(Env):
    PROVISIONING = ("reserve", "appoint_lane", "approve_dispatcher", "expand_storage", "renew")
    CLEANUP = ("cancel", "stop", "release")

    def claim(self, actor, scope=LANE_A, **kw):
        return self.request(actor, "run-1", scope, **kw).claim

    def test_a_worker_in_the_lane_cannot_perform_any_privileged_operation(self):
        resolver, before = self.resolver(), self.fingerprint()
        worker = self.claim("wanda")
        for action in self.PROVISIONING + self.CLEANUP:
            with self.subTest(action):
                verdict = resolver.authorize_operation(worker, action, LANE_A)
                self.assert_refused(verdict, "not-eligible")
                self.assertIn("Worker", verdict.detail)
        self.assert_refused(resolver.authorize_operation(worker, "transfer", LANE_A, donor_scope=LANE_A),
                            "not-eligible")
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual((self.provider.launch_calls, self.provider.purchases), (0, 0))

    def test_an_authorized_orchestrator_or_lead_covering_the_scope_is_admitted(self):
        resolver = self.resolver()
        for actor, scope in (("orla", LANE_A), ("rita", LANE_A), ("ines", LANE_A), ("cleo", LANE_A)):
            claim = self.claim(actor, scope)
            for action in self.PROVISIONING + self.CLEANUP:
                with self.subTest(actor=actor, action=action):
                    verdict = resolver.authorize_operation(claim, action, scope)
                    self.assertTrue(verdict.eligible, verdict.detail)
                    self.assertEqual(verdict.rule, f"{verdict.ledger_role}-allocate")

    def test_covering_the_scope_is_not_enough_outside_it(self):
        resolver = self.resolver()
        orla = self.claim("orla")
        for action in self.PROVISIONING + self.CLEANUP:
            with self.subTest(action):
                self.assert_refused(resolver.authorize_operation(orla, action, LANE_B), "out-of-scope")
                self.assert_refused(resolver.authorize_operation(orla, action, LANE_A2), "cross-release-refused")

    def test_cleanup_needs_authority_or_the_recorded_cleanup_ownership(self):
        resolver = self.resolver()
        worker = self.claim("wanda")
        for action in self.CLEANUP:
            with self.subTest(action):
                owned = resolver.authorize_operation(worker, action, LANE_A, cleanup_owner="wanda")
                self.assertTrue(owned.eligible, owned.detail)
                self.assertIn("cleanup owner", owned.detail)
                self.assert_refused(resolver.authorize_operation(worker, action, LANE_A, cleanup_owner="orla"),
                                    "not-eligible")
                # Ownership never reaches another lane, and never reaches a provisioning operation.
                self.assert_refused(resolver.authorize_operation(worker, action, LANE_B, cleanup_owner="wanda"),
                                    "out-of-scope")
        for action in self.PROVISIONING:
            with self.subTest(action):
                self.assert_refused(resolver.authorize_operation(worker, action, LANE_A, cleanup_owner="wanda"),
                                    "not-eligible")

    def test_a_transfer_needs_authority_over_both_sides(self):
        resolver = self.resolver()
        orla = self.claim("orla")
        self.assert_refused(resolver.authorize_operation(orla, "transfer", LANE_A), "out-of-scope")
        self.assert_refused(resolver.authorize_operation(orla, "transfer", LANE_A, donor_scope=LANE_B),
                            "out-of-scope")
        self.assertTrue(resolver.authorize_operation(self.claim("rita", R1), "transfer", LANE_B,
                                                     donor_scope=LANE_A).eligible)

    def test_privileged_operations_obey_the_ledger_the_pin_and_the_presented_slot(self):
        orla = self.claim("orla")
        self.assert_refused(self.resolver().authorize_operation(orla, "teleport", LANE_A), "unsupported-request")
        self.assert_refused(self.resolver(pin="0" * 40).authorize_operation(orla, "stop", LANE_A), "stale-policy")
        text = ENROLLED + ('\n[[rules]]\nid = "orchestrator-stop"\nactor = "orchestrator"\n'
                           'action = "fleet.lifecycle"\ndecision = "deny"\nnotify = "silent"\n')
        repo = LedgerRepo(self, text)
        self.assert_refused(self.resolver(repo.trusted(), pin=repo.head).authorize_operation(orla, "release", LANE_A),
                            "not-eligible")
        wrong = self.resolver().authorize_operation(orla, "release", LANE_A, presented_slot="lead@release:studio/r1")
        self.assert_refused(wrong, "unknown-actor")
        right = self.resolver().authorize_operation(orla, "release", LANE_A,
                                                    presented_slot="orchestrator@lane:studio/A")
        self.assertTrue(right.eligible, right.detail)


if __name__ == "__main__":
    unittest.main()
