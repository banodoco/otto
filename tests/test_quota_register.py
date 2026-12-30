"""MQ-6 focused proof: the register is a redacted view of Fleet and changes nothing in it.

Every number is a fixture. The Hub is an in-memory :class:`FixtureHub`; the provider is a
counting fixture that spells its host ids like a cloud's, so a leak is recognisable. The
publisher is handed a read-only view of the store, so any attempt to write Fleet fails.
"""

import fcntl
import hashlib
import json
import pickle
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from otto.core.board_reader import continuation_link
from otto.core.machine_quotas import ControlledClock, CostBounds, DemandKey, MachineAsk, ScopePath
from otto.hosts.fleet_quota_writer import (
    FaultInjectingCountingProvider,
    FleetQuotaStore,
    FleetQuotaWriter,
    FleetRequest,
    ProtectedFleetConfig,
    TransferRequest,
    WriterIdentity,
)
from otto.hosts.quota_register import (
    AudiencePolicy,
    FixtureHub,
    HandoffRecord,
    MachineAllocationsPublisher,
    PrivacyViolation,
    RegisterDestination,
    RegisterRefused,
    SUMMARY_END,
    SUMMARY_START,
    assert_redacted,
    build_summary,
    read_fleet,
    redact_allocation,
    redact_handoff,
    render_entry,
    render_summary,
)
from otto.hosts.worker_limits import LimitRequest

HOUR = 3600
START = 1_800_000_000.0
COST = CostBounds(host_class="medium", hourly_rate_usd=0.05, storage_gib_month_usd=0.08,
                  max_machine_hours=400, max_storage_gib=4000, max_lease_seconds=2 * HOUR,
                  max_total_lifetime_seconds=8 * HOUR)
ASK = MachineAsk(host_class="medium", lease_seconds=2 * HOUR, lifetime_seconds=8 * HOUR, storage_gib=50)
SHORT_ASK = replace(ASK, lease_seconds=600)
LANE_A = ScopePath("acme", "studio", "r1", "A")
LANE_B = ScopePath("acme", "studio", "r1", "B")
WRITER = WriterIdentity("fleet-quota-writer", 1)
REPO = "banodoco/otto-hub"
ISSUE = 7
AUDIENCE = "org-members"
BOT = "otto-register-bot"
ADDRESS = "utility:machine-allocations"
INSTANCE_ID = re.compile(r"\bi-[0-9a-f]{8,17}\b")


def destination(**changes):
    settings = dict(repository=REPO, issue=ISSUE, hub_owner="hub-owner", approved_audience=AUDIENCE,
                    authorized_writer=BOT, recovery_contact="fleet-operator", stale_after_seconds=900)
    return RegisterDestination(**{**settings, **changes})


def config(**ceilings):
    limits = {"portfolio:acme": 40, "workspace:studio": 8, "release:studio/r1": 8,
              "lane:studio/A": 2, "lane:studio/B": 2, **ceilings}
    raw = ProtectedFleetConfig(policy_version=1, expires_at=START + 1000 * HOUR, ceilings=limits,
                               cost_bounds=COST, allowed_host_classes=("medium",))
    return ProtectedFleetConfig.verify(raw.to_bytes(), hashlib.sha256(raw.to_bytes()).hexdigest(), now=START)


class CloudShapedProvider(FaultInjectingCountingProvider):
    """Spells host ids the way a cloud does, so the redaction tests have real leaks to look for."""

    def provision(self, client_token, host_class, lease_seconds, metadata):
        host = super().provision(client_token, host_class, lease_seconds, metadata)
        cloud = replace(host, host_id="i-" + hashlib.sha256(client_token.encode()).hexdigest()[:17])
        with self._mutex:
            self._hosts[client_token] = cloud
        return cloud


class FixtureAuthority:
    def authorizes(self, query):
        return query.authority_token == "good"

    def donor_custody_ended(self, allocation_id, donor_scope):
        return False


class ReadOnlyStore:
    """All the publisher may touch of Fleet. Any write API is an AttributeError."""

    def __init__(self, store):
        self._store = store

    def allocations(self):
        return self._store.allocations()

    def history(self, allocation_id):
        return self._store.history(allocation_id)


class SharedFileHub:
    """A :class:`FixtureHub` whose whole state is one file, so independent OS processes share one Hub.

    Every call takes the file lock, loads the state, makes the call on a real ``FixtureHub`` and saves it back.
    """

    def __init__(self, path, **settings):
        self.path, self.settings = Path(path), settings

    @contextmanager
    def held(self):
        with open(f"{self.path}.lock", "a+b") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            hub = FixtureHub(**self.settings)
            if self.path.exists():
                hub._issues, hub._next_id, hub.calls = pickle.loads(self.path.read_bytes())
            yield hub
            self.path.write_bytes(pickle.dumps((hub._issues, hub._next_id, hub.calls)))

    def recorded(self):
        with self.held() as hub:
            return list(hub.calls)

    def comments_of(self, repository, issue):
        with self.held() as hub:
            return hub.comments_of(repository, issue)


def _delegate(name):
    def call(self, *arguments):
        with self.held() as hub:
            return getattr(hub, name)(*arguments)
    return call


for _name in ("authenticated_writer", "read_issue", "write_issue_body", "list_comments", "create_comment",
              "edit_comment", "delete_comment"):
    setattr(SharedFileHub, _name, _delegate(_name))


RACER = """
import json, sys, time
from pathlib import Path
spec = json.loads(sys.argv[1])
sys.path.insert(0, spec["tests"])
import test_quota_register as t
publisher = t.racing_publisher(spec)
root = Path(spec["root"])
(root / ("ready-" + spec["name"])).touch()
while not (root / "go").exists():
    time.sleep(0.005)
print(json.dumps([[r.ok, r.current] for r in (publisher.sync() for _ in range(3))]))
"""


def racing_publisher(spec):
    """What one independent publisher process builds: its own store handle, audience, Hub client and clock."""

    dest = destination()
    audience = AudiencePolicy(role_aliases={"lead": "Lead", "orchestrator-b": "Orchestrator B"})
    audience.verify(dest, observed_visibility=AUDIENCE, verified_by="hub-owner")
    hub = SharedFileHub(spec["hub"], writer=BOT, repository=REPO, issue=ISSUE, visibility=AUDIENCE)
    return MachineAllocationsPublisher(
        store=ReadOnlyStore(FleetQuotaStore(spec["store"])), ceilings=spec["ceilings"], destination=dest,
        audience=audience, hub=hub, clock=lambda: spec["now"], state_dir=spec["state"])


class Register(unittest.TestCase):
    CEILINGS = {}
    PRIVATE = ()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.clock = ControlledClock(START)
        self.provider = CloudShapedProvider()
        self.start(self.CEILINGS)

    def start(self, ceilings):
        self.config = config(**ceilings)
        self.stores = getattr(self, "stores", 0) + 1
        self.store = FleetQuotaStore.provision(self.root / f"fleet-{self.stores}.db", self.config, WRITER, START)
        self.fleet = FleetQuotaWriter(config=self.config, store=self.store, provider=self.provider,
                                      authority=FixtureAuthority(), writer=WRITER, clock=self.clock)
        self.dest = destination()
        self.hub = FixtureHub(writer=BOT, repository=REPO, issue=ISSUE, visibility=AUDIENCE)
        self.audience = AudiencePolicy(role_aliases={"lead": "Lead", "orchestrator-b": "Orchestrator B"},
                                       private_scopes=self.PRIVATE)
        self.audience.verify(self.dest, observed_visibility=AUDIENCE, verified_by="hub-owner")
        self.publisher = self.make_publisher()
        self.escalated = []

    def make_publisher(self, **changes):
        settings = dict(store=ReadOnlyStore(self.store), ceilings=self.config.ceilings, destination=self.dest,
                        audience=self.audience, hub=self.hub, clock=self.clock)
        return MachineAllocationsPublisher(**{**settings, **changes})

    # ----- Fleet operations ---------------------------------------------------------

    @staticmethod
    def request(run, scope=LANE_A, *, operation=None, attempt="a1", ask=ASK, generation=1):
        return FleetRequest(demand=DemandKey("studio", run), scope=scope,
                            identity=LimitRequest(operation or f"op-{run}", attempt, generation), ask=ask,
                            requester="lead", holder="lead", cleanup_owner="lead", authority_token="good")

    def launch(self, run, scope=LANE_A, **changes):
        decision = self.fleet.reserve_and_launch(self.request(run, scope, **changes))
        self.assertEqual((decision.outcome, decision.code), ("granted", None))
        return decision.allocation

    def stop(self, allocation):
        self.fleet.stop_host(allocation.allocation_id, actor="lead", authority_token="good")
        return self.fleet.mark_stopped(allocation.allocation_id)

    def release(self, allocation):
        self.fleet.release_host(allocation.allocation_id, actor="lead", authority_token="good")
        return self.fleet.confirm_released(allocation.allocation_id, verified_by_provider=True).allocation

    def hand_over(self, allocation, target=LANE_B):
        return self.fleet.transfer_allocation(TransferRequest(
            allocation_id=allocation.allocation_id, operation_id="move-1", expected_version=allocation.version,
            donor_scope=allocation.scope, target_scope=target, new_holder="orchestrator-b",
            new_cleanup_owner="lead", authorized_by="lead", authority_token="good")).allocation

    def fingerprint(self):
        """Everything Fleet knows, and every provider effect so far."""

        allocations = self.store.allocations()
        return (allocations, {a.allocation_id: self.store.history(a.allocation_id) for a in allocations},
                (self.provider.provision_calls, self.provider.purchases, self.provider.stop_calls,
                 self.provider.release_calls))

    # ----- reading the Hub ------------------------------------------------------------

    def comments(self, hub=None, issue=ISSUE):
        return (hub or self.hub).comments_of(REPO, issue)

    def ours(self, hub=None, issue=ISSUE):
        return [c for c in self.comments(hub, issue) if c.author == BOT and "message_id: alloc-reg-" in c.body]

    def comment_for(self, allocation, issue=ISSUE):
        marker = f"message_id: alloc-reg-{self.audience.opaque('allocation', allocation.allocation_id)}"
        found = [c for c in self.ours(issue=issue) if marker in c.body.splitlines()]
        self.assertEqual(len(found), 1, f"{len(found)} comments for {allocation.allocation_id}")
        return found[0]

    def issue_body(self, issue=ISSUE):
        return self.hub.body_of(REPO, issue)

    def assertNoLeak(self, hub=None):
        text = (hub or self.hub).dump()
        self.assertIsNone(INSTANCE_ID.search(text))
        for allocation in self.store.allocations():
            for value in (allocation.provider_token, allocation.provider_host_id, allocation.config_digest):
                self.assertTrue(not value or value not in text)
        for forbidden in ("arn:aws", "$", "USD", "ssh", "client_token", "private brief"):
            self.assertNotIn(forbidden, text)

    def assertOneCommentEach(self, issue=ISSUE):
        for allocation in self.store.allocations():
            self.comment_for(allocation, issue)
        self.assertEqual(len(self.ours(issue=issue)), len(self.store.allocations()))


class SummaryTotals(Register):
    def test_distinct_total_once_and_scope_rows_never_summed(self):
        self.launch("p1")
        two = self.launch("p2")
        self.launch("p3", LANE_B, ask=SHORT_ASK)
        self.stop(two)
        self.clock.advance(1200)                              # p3's ten-minute lease is over
        before = self.fingerprint()

        report = self.publisher.sync()
        summary = build_summary(read_fleet(ReadOnlyStore(self.store), self.config.ceilings, self.clock()),
                                destination=self.dest, audience=self.audience, last_sync_at=START + 1200)
        rows = {row.scope: row for row in summary.rows}

        self.assertTrue(report.current)
        self.assertEqual((summary.distinct_total, summary.running, summary.held, summary.pending_cleanup), (3, 1, 1, 1))
        self.assertEqual(sum(row.held for row in summary.rows), 3 + 3 + 3 + 2 + 1, "rows overlap on purpose")
        self.assertNotEqual(sum(row.held for row in summary.rows), summary.distinct_total)
        self.assertEqual((rows["lane:studio/A"].held, rows["lane:studio/A"].remaining,
                          rows["lane:studio/A"].effective_ceiling, rows["lane:studio/A"].next_limiting_scope),
                         (2, 0, 2, "lane:studio/A"))
        self.assertEqual((rows["lane:studio/B"].held, rows["lane:studio/B"].remaining,
                          rows["lane:studio/B"].effective_ceiling, rows["lane:studio/B"].next_limiting_scope),
                         (1, 1, 2, "lane:studio/B"))
        self.assertEqual((rows["release:studio/r1"].held, rows["release:studio/r1"].remaining), (3, 5))
        self.assertEqual((rows["workspace:studio"].held, rows["portfolio:acme"].remaining), (3, 37))
        text = self.issue_body()
        self.assertEqual(text.count("machine(s)** hold a slot"), 1)
        self.assertIn("**3 machine(s)** hold a slot", text)
        self.assertIn("| Running | 1 |", text)
        self.assertIn("| Held reservations (reserved, starting, stopped or unsettled) | 1 |", text)
        self.assertIn("| Pending cleanup | 1 |", text)
        self.assertIn("**Fleet revision:** %d" % read_fleet(self.store, {}, 0).fleet_revision, text)
        self.assertEqual(self.fingerprint(), before)

    def test_a_tight_parent_is_the_next_limiting_scope_for_its_roomy_child(self):
        self.start({"release:studio/r1": 2})
        self.launch("p1")
        self.launch("p2", LANE_B)
        self.publisher.sync()
        rows = {row.scope: row for row in build_summary(
            read_fleet(self.store, self.config.ceilings, self.clock()), destination=self.dest,
            audience=self.audience, last_sync_at=START).rows}
        self.assertEqual((rows["lane:studio/A"].remaining, rows["lane:studio/A"].effective_ceiling,
                          rows["lane:studio/A"].next_limiting_scope), (0, 1, "release:studio/r1"))

    def test_the_view_is_marked_stale_after_the_refresh_window(self):
        self.launch("p1")
        self.publisher.sync()
        self.assertFalse(self.publisher.stale())
        self.assertNotIn("**STALE**", self.issue_body())
        self.clock.advance(901)
        self.assertTrue(self.publisher.stale())
        snapshot = read_fleet(self.store, self.config.ceilings, self.clock())
        old = render_summary(build_summary(snapshot, destination=self.dest, audience=self.audience,
                                           last_sync_at=START))
        self.assertIn("**STALE**", old)
        self.assertIn(f"last successful sync 2027-01-15T08:00:00Z", old)
        fresh = render_summary(build_summary(snapshot, destination=self.dest, audience=self.audience,
                                             last_sync_at=self.clock()))
        self.assertNotIn("**STALE**", fresh)
        never = render_summary(build_summary(snapshot, destination=self.dest, audience=self.audience,
                                             last_sync_at=None))
        self.assertIn("no successful sync yet", never)

    def test_a_hub_that_stays_down_goes_stale_and_the_summary_keeps_the_last_good_sync(self):
        self.launch("p1")
        self.publisher.sync()
        good = self.issue_body()
        self.hub.inject("outage")
        self.clock.advance(2000)
        self.assertFalse(self.publisher.sync().ok)
        self.assertTrue(self.publisher.stale())
        self.assertEqual(self.issue_body(), good)


class OneCommentPerAllocation(Register):
    def test_only_the_publishers_block_of_the_issue_body_is_edited(self):
        self.hub.write_issue_body(REPO, ISSUE, "Owner notes: keep this.\n\n" + SUMMARY_START + "\nold\n" + SUMMARY_END
                                  + "\n\nFooter written by a person.")
        self.launch("p1")
        for _ in range(2):
            self.publisher.sync()
        body = self.issue_body()
        self.assertTrue(body.startswith("Owner notes: keep this.\n\n" + SUMMARY_START))
        self.assertTrue(body.endswith(SUMMARY_END + "\n\nFooter written by a person."))
        self.assertEqual((body.count(SUMMARY_START), body.count(SUMMARY_END), body.count("old\n")), (1, 1, 0))

    def test_one_comment_follows_the_whole_lifecycle_and_survives_retirement(self):
        human = self.hub.post_as("peter", REPO, ISSUE, "Can someone say what alloc is for? message_id: alloc-reg-1234")
        allocation = self.launch("p1")
        before = self.fingerprint()
        self.publisher.sync()
        first = self.comment_for(allocation)
        self.assertIn("| Status | running |", first.body)
        self.assertIn("| Current holder | Lead |", first.body)
        self.assertEqual(first.author, BOT)
        self.assertIn(f"| Lease expires | {self._utc(allocation.lease_expires_at)} |", first.body)

        stopped = self.stop(allocation)
        self.publisher.sync()
        self.assertEqual(self.comment_for(allocation).comment_id, first.comment_id)
        self.assertIn("| Status | held (stopped) |", self.comment_for(allocation).body)

        moved = self.hand_over(stopped)
        self.publisher.sync()
        self.assertIn("| Current holder | Orchestrator B |", self.comment_for(allocation).body)
        self.assertIn("lane:studio/B", self.comment_for(allocation).body)

        self._extend_lease(moved, START + 5 * HOUR)
        self.publisher.sync()
        self.assertIn(f"| Lease expires | {self._utc(START + 5 * HOUR)} |", self.comment_for(allocation).body)

        self.release(moved)
        report = self.publisher.sync()
        final = self.comment_for(allocation)
        self.assertEqual(final.comment_id, first.comment_id)
        self.assertIn("| Status | released (terminated) |", final.body)
        self.assertIn("| Last holder | Orchestrator B |", final.body)
        self.assertIn("| Released at | 2027-01-15T08:00:00Z |", final.body)
        for gone in ("Current holder", "Lease expires"):
            self.assertNotIn(gone, final.body)
        self.assertEqual(report.edited, (final_marker(self, allocation),))
        self.assertEqual(len(self.ours()), 1)

        self.clock.advance(10 * HOUR)
        again = self.publisher.sync()                          # retirement does not remove it
        self.assertEqual((again.created, again.edited, again.unchanged), ((), (), (final_marker(self, allocation),)))
        self.assertEqual(self.comment_for(allocation).body, final.body)
        self.assertEqual(self.hub.comments_of(REPO, ISSUE)[0], human, "a person's comment is never edited")
        self.assertNoLeak()
        self.assertEqual(self.provider.provision_calls, 1)

    def test_a_replacement_gets_its_own_comment_linked_to_its_predecessor(self):
        old = self.launch("p1")
        self.release(old)
        self.publisher.sync()
        retired = self.comment_for(old)
        new = self.launch("p1", operation="op-p1-again", attempt="a2", generation=2)
        self.assertNotEqual(new.allocation_id, old.allocation_id)
        self.publisher.sync()
        replacement = self.comment_for(new)
        self.assertNotEqual(replacement.comment_id, retired.comment_id)
        self.assertIn(f"| Replaces | [alloc-reg-{self.audience.opaque('allocation', old.allocation_id)}]({retired.url}) |",
                      replacement.body)
        self.assertEqual(self.comment_for(old), retired, "the final comment of the predecessor stands untouched")
        self.assertOneCommentEach()

    def test_people_are_never_edited_even_when_they_quote_a_marker(self):
        allocation = self.launch("p1")
        marker = f"message_id: alloc-reg-{self.audience.opaque('allocation', allocation.allocation_id)}"
        impostor = self.hub.post_as("someone-else", REPO, ISSUE, f"quoting the bot\n{marker}\nfleet_revision: 0")
        self.publisher.sync()
        self.assertEqual(self.hub.comments_of(REPO, ISSUE)[0], impostor)
        self.assertEqual(len(self.ours()), 1)
        self.stop(allocation)
        self.publisher.sync()
        self.assertEqual(self.hub.comments_of(REPO, ISSUE)[0], impostor)
        self.assertEqual(len(self.ours()), 1)

    def test_two_publishers_for_one_destination_never_make_two_comments(self):
        for run in ("p1", "p2", "p3"):
            self.launch(run, LANE_A if run != "p3" else LANE_B)
        other = self.make_publisher()
        for _ in range(6):
            results = [None, None]
            barrier = threading.Barrier(2)

            def go(index, publisher):
                barrier.wait()
                results[index] = publisher.sync()
            threads = [threading.Thread(target=go, args=item) for item in enumerate((self.publisher, other))]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertTrue(all(r.ok for r in results))
            self.assertOneCommentEach()

    @staticmethod
    def _utc(timestamp):
        from otto.hosts.quota_register import utc
        return utc(timestamp)

    def _extend_lease(self, allocation, until):
        """A lease extension as Fleet's record would show it: a new expiry, a new version, one history event."""

        db = sqlite3.connect(self.store.path)
        try:
            db.execute("UPDATE reservations SET lease_expires_at = ?, version = version + 1 WHERE allocation_id = ?",
                       (until, allocation.allocation_id))
            db.execute("INSERT INTO provider_history (at, allocation_id, event, actor, writer_id, writer_generation, "
                       "provider_token, provider_host_id, detail_json) VALUES (?, ?, 'lease_extended', 'lead', ?, ?, ?, ?, '{}')",
                       (START, allocation.allocation_id, WRITER.writer_id, WRITER.generation,
                        allocation.provider_token, allocation.provider_host_id))
            db.commit()
        finally:
            db.close()


def final_marker(test, allocation):
    return "alloc-reg-" + test.audience.opaque("allocation", allocation.allocation_id)


class StatusAndFreshness(Register):
    def test_an_expired_lease_reads_the_same_in_the_comment_and_the_summary(self):
        expired = self.launch("p1", ask=SHORT_ASK)
        live = self.launch("p2")
        self.publisher.sync()
        self.assertIn("| Status | running |", self.comment_for(expired).body)
        self.clock.advance(1200)                              # p1's lease is over; Fleet still says active
        self.assertEqual(self.store.allocation(expired.allocation_id).state, "active")
        report = self.publisher.sync()
        self.assertEqual(report.edited, (final_marker(self, expired),))
        body = self.comment_for(expired).body
        self.assertIn("| Status | pending cleanup (lease expired) |", body)
        self.assertNotIn("running", body)
        self.assertIn("| Status | running |", self.comment_for(live).body)
        self.assertIn("| Running | 1 |", self.issue_body())
        self.assertIn("| Pending cleanup | 1 |", self.issue_body())

    def test_every_phase_has_its_own_words(self):
        allocation = self.launch("p1")
        at = self.clock()
        words = lambda **changes: redact_allocation(replace(allocation, **changes), revision=1, events=("reserve",),
                                                    now=at, audience=self.audience).status
        self.assertEqual(words(), "running")
        self.assertEqual(words(state="stopped_assigned"), "held (stopped)")
        self.assertEqual(words(state="uncertain"), "held (launch outcome unknown)")
        self.assertEqual(words(state="draining"), "pending cleanup (release requested)")
        self.assertEqual(words(state="stopped_assigned", lease_expires_at=at - 1), "pending cleanup (lease expired)")

    def test_the_summary_opens_with_a_freshness_line_and_every_comment_points_to_it(self):
        allocation = self.launch("p1")
        self.publisher.sync()
        block = self.issue_body().split(SUMMARY_START)[1].lstrip("\n").splitlines()
        self.assertEqual(block[0], "Current until 2027-01-15T08:15:00Z. After that, treat this page as STALE and ask "
                                   "Fleet, even if no banner appears.")
        text = self.issue_body()
        self.assertIn("| Scope | Ceiling | Slots used | Remaining | Effective ceiling | Next limiting scope |", text)
        self.assertIn("Comments here are not requests. Send capacity requests on the appropriate role board.", text)
        self.assertIn("Check the issue summary above for last sync time and freshness; comments here are not "
                      "requests.", self.comment_for(allocation).body)
        stale = render_summary(build_summary(read_fleet(self.store, self.config.ceilings, self.clock()),
                                             destination=self.dest, audience=self.audience, last_sync_at=None))
        self.assertTrue(stale.split("\n")[1].startswith("Not yet synced."))
        self.assertIn("**STALE**", stale)


class LostReplies(Register):
    def test_a_lost_reply_after_the_post_is_reconciled_by_marker_not_reposted(self):
        allocation = self.launch("p1")
        before = self.fingerprint()
        self.hub.inject("lost_reply_after_post")
        report = self.publisher.sync()
        self.assertTrue(report.ok)
        self.assertEqual(len(self.ours()), 1)
        self.assertEqual(self.hub.calls.count("create_comment"), 1)
        self.assertEqual(self.publisher.sync().unchanged, (final_marker(self, allocation),))
        self.assertEqual(len(self.ours()), 1)
        self.assertEqual(self.fingerprint(), before)

    def test_a_reply_lost_to_an_earlier_process_is_adopted_not_duplicated(self):
        allocation = self.launch("p1")
        entry = redact_allocation(allocation, revision=self.store.history(allocation.allocation_id)[-1].sequence,
                                  events=("reserve",), now=self.clock(), audience=self.audience)
        self.hub.post_as(BOT, REPO, ISSUE, render_entry(entry))      # the post that nobody heard back about
        fresh = self.make_publisher()                              # a restarted publisher remembers nothing
        report = fresh.sync()
        self.assertEqual((len(self.ours()), report.created), (1, ()))
        self.assertEqual(self.hub.calls.count("create_comment"), 0)

    def test_a_lost_reply_after_an_edit_is_adopted(self):
        allocation = self.launch("p1")
        self.publisher.sync()
        self.stop(allocation)
        self.hub.inject("lost_reply_after_post")
        report = self.publisher.sync()
        self.assertTrue(report.ok)
        self.assertEqual(report.edited, (final_marker(self, allocation),))
        self.assertIn("held (stopped)", self.comment_for(allocation).body)
        self.assertEqual(len(self.ours()), 1)

    def test_duplicate_deliveries_collapse_to_one_comment(self):
        allocation = self.launch("p1")
        self.hub.inject("duplicate_delivery")
        report = self.publisher.sync()
        self.assertEqual(report.deduplicated, (final_marker(self, allocation),))
        self.assertTrue(report.current)
        self.assertEqual(len(self.ours()), 1)
        entry = redact_allocation(allocation, revision=self.store.history(allocation.allocation_id)[-1].sequence,
                                  events=("reserve",), now=self.clock(), audience=self.audience)
        for _ in range(3):
            self.publisher.publish(entry)
        self.assertEqual(len(self.ours()), 1)


class StaleAndReordered(Register):
    def test_an_older_revision_never_overwrites_a_newer_one(self):
        allocation = self.launch("p1")
        old = redact_allocation(allocation, revision=self._rev(allocation), events=("reserve",), now=self.clock(), audience=self.audience)
        self.publisher.sync()
        self.stop(allocation)
        self.publisher.sync()
        newer = self.comment_for(allocation)
        before = self.fingerprint()

        report = self.publisher.publish(old)

        self.assertFalse(report.ok)
        self.assertEqual(len(report.rejected), 1)
        self.assertIn("older than", report.rejected[0])
        self.assertEqual(self.comment_for(allocation), newer)
        self.assertEqual(self.fingerprint(), before)

    def test_a_delayed_delivery_of_an_old_edit_is_repaired_from_fleet(self):
        allocation = self.launch("p1")
        self.publisher.sync()
        self.stop(allocation)
        self.hub.inject("reordered_revision")
        held = self.publisher.sync()                                 # the edit is still in flight
        self.assertFalse(held.ok)
        self.assertEqual(len(self.publisher.pending()), 1)
        moved = self.hand_over(self.store.allocation(allocation.allocation_id))
        self.assertTrue(self.publisher.sync().current)               # the newer edit lands first
        self.assertEqual(self.hub.deliver_delayed(), 1)              # then the older one arrives
        self.assertIn("| Current holder | Lead |", self.comment_for(allocation).body)
        report = self.publisher.sync()
        self.assertEqual(report.edited, (final_marker(self, allocation),))
        self.assertTrue(report.current)
        self.assertIn("| Current holder | Orchestrator B |", self.comment_for(allocation).body)
        self.assertEqual(len(self.ours()), 1)
        self.assertIsNotNone(moved)

    def test_a_register_ahead_of_fleet_is_reported_and_never_overwritten(self):
        allocation = self.launch("p1")
        self.publisher.sync()
        comment = self.comment_for(allocation)
        ahead = comment.body.replace(f"fleet_revision: {self._rev(allocation)}", "fleet_revision: 9999")
        self.hub.edit_as(REPO, ISSUE, comment.comment_id, ahead)
        report = self.make_publisher().sync()
        self.assertFalse(report.current)
        self.assertEqual(self.comment_for(allocation).body, ahead)
        self.assertIn("older than 9999", report.discrepancies[0])
        self.assertEqual(len(report.discrepancies), 1)
        self.assertIn("**Unresolved discrepancies:** 1", self.issue_body())

    def _rev(self, allocation):
        return self.store.history(allocation.allocation_id)[-1].sequence


class OutageAndBackfill(Register):
    def test_a_machine_started_and_retired_during_an_outage_is_restored_with_its_final_disposition(self):
        kept = self.launch("p1")
        self.publisher.sync()
        self.assertTrue(self.publisher.sync().current)
        calls_before = self.provider.provision_calls
        self.hub.inject("outage")

        self.stop(kept)
        ghost = self.launch("p2", LANE_B)                              # started...
        self.release(ghost)                                           # ...and gone, with no Hub to hear of it
        fleet_before = self.fingerprint()
        reports = [self.publisher.sync() for _ in range(3)]

        self.assertTrue(all(not r.ok and r.fault == "HubOutageError" for r in reports))
        self.assertEqual(len(self.publisher.pending()), 2)
        self.assertEqual(self.fingerprint(), fleet_before)
        self.assertEqual(len(self.ours()), 1, "the Hub never heard of the second machine")
        self.assertEqual(len(self.escalated_via(self.publisher)), 1)
        escalation = self.publisher.escalations[0]
        self.assertEqual(escalation.route, "fleet-operator")
        self.assertEqual(escalation.attempts, 3)
        assert_redacted(escalation.text)

        self.hub.recover()
        report = self.publisher.sync()

        self.assertTrue(report.current and report.ok)
        self.assertEqual(report.created, (final_marker(self, ghost),))
        self.assertIn("| Status | released (terminated) |", self.comment_for(ghost).body)
        self.assertIn("| Status | held (stopped) |", self.comment_for(kept).body)
        self.assertEqual(self.publisher.pending(), ())
        self.assertEqual(report.discrepancies, ())
        self.assertIsNone(self.publisher._ledger.open_escalation)
        self.assertEqual(len(self.publisher.escalations), 1, "one record, not one per retry")
        self.assertEqual(self.fingerprint(), fleet_before)
        self.assertEqual(self.provider.provision_calls, calls_before + 1)    # only p2's real launch
        self.assertOneCommentEach()
        self.assertNoLeak()

    def escalated_via(self, publisher):
        return publisher.escalations

    def test_every_outage_retry_changes_nothing_in_fleet(self):
        for run in ("p1", "p2"):
            self.launch(run)
        before = self.fingerprint()
        self.hub.inject("outage")
        for _ in range(5):
            self.publisher.sync()
        self.assertEqual(self.fingerprint(), before)
        self.hub.recover()
        self.publisher.sync()
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(self.provider.provision_calls, 2)

    def test_the_escalation_reaches_the_recovery_contact_once(self):
        self.publisher = self.make_publisher(escalate=self.escalated.append, escalate_after=2)
        self.launch("p1")
        self.hub.inject("outage")
        for _ in range(4):
            self.publisher.sync()
        self.assertEqual([e.route for e in self.escalated], ["fleet-operator"])
        self.assertEqual(len(self.escalated[0].pending), 1)

    def test_an_outage_never_blocks_a_safe_shutdown_or_frees_capacity_early(self):
        allocation = self.launch("p1")
        self.hub.inject("outage")
        self.publisher.sync()
        released = self.release(allocation)
        self.assertEqual(released.state, "released")
        self.assertEqual(self.launch("p2").state, "active")

    def test_backfill_restores_active_retired_and_the_two_earlier_handoffs(self):
        active, retired = self.launch("p1"), self.launch("p2", LANE_B)
        self.release(retired)
        handoffs = (
            HandoffRecord("MQ-0A", "role-appointments", "waiting on operator", 1, requester="lead",
                          accountable_scope="lane:studio/A", links=("https://github.com/banodoco/otto/issues/175",)),
            HandoffRecord("MQ-0W", "workspace-practices", "ready; first work receipt pending", 1, run_ref="wop-1",
                          holder="lead", cleanup_owner="lead", links=("https://example.com/leak?token=abc",)))
        before = self.fingerprint()
        report = self.publisher.sync(handoffs)

        self.assertTrue(report.current)
        self.assertEqual(len(report.created), 4)
        text = self.hub.dump()
        self.assertIn("Earlier handoff", text)
        self.assertIn("| Run | unknown |", text)
        self.assertIn("earlier handoff recorded outside Fleet", text)
        self.assertNotIn("example.com", text)
        self.assertIn("https://github.com/banodoco/otto/issues/175", text)
        self.assertIn("Earlier handoffs listed (not Fleet reservations): 2.", self.issue_body())
        self.assertIn("**1 machine(s)** hold a slot", self.issue_body(), "a handoff is never counted as a machine")
        self.assertIn("released (terminated)", self.comment_for(retired).body)
        self.assertIn("| Status | running |", self.comment_for(active).body)
        self.assertEqual(self.fingerprint(), before)

        later = replace(handoffs[0], status="cleared; first work receipt linked", revision=2)
        second = self.publisher.sync((later, handoffs[1]))
        self.assertEqual(len(second.edited), 1)
        self.assertEqual(len(self.ours()), 4)

    def test_missing_history_is_shown_as_uncertain_not_invented(self):
        allocation = self.launch("p1")
        released = replace(self.release(allocation))
        gap = redact_allocation(released, revision=5, events=("reserve",), now=self.clock(), audience=self.audience)
        self.assertEqual(gap.evidence, "partial: final disposition not corroborated by Fleet history")
        self.assertEqual(redact_allocation(released, revision=5, events=(), now=self.clock(), audience=self.audience).evidence,
                         "partial: no Fleet history retained for this allocation")
        self.assertEqual(redact_allocation(released, revision=5, events=("reserve", "release"),
                                           now=self.clock(), audience=self.audience).evidence, "complete")

    def test_a_comment_this_writer_made_for_an_unknown_allocation_is_a_visible_discrepancy(self):
        self.launch("p1")
        self.hub.post_as(BOT, REPO, ISSUE, "message_id: alloc-reg-deadbeef0000\nfleet_revision: 3\n")
        report = self.publisher.sync()
        self.assertFalse(report.current)
        self.assertEqual(report.discrepancies, ("alloc-reg-deadbeef0000: published by this writer but unknown to Fleet",))
        self.assertEqual(len(self.ours()), 2, "nothing is deleted on a guess")


class DeletionRotationAndVisibility(Register):
    def test_a_deleted_comment_is_rebuilt_from_fleet_and_never_doubled(self):
        live, retired = self.launch("p1"), self.launch("p2", LANE_B)
        self.release(retired)
        self.publisher.sync()
        expected = {a.allocation_id: self.comment_for(a).body for a in (live, retired)}
        before = self.fingerprint()
        for allocation in (live, retired):
            self.hub.human_delete(REPO, ISSUE, self.comment_for(allocation).comment_id)
        self.assertEqual(self.ours(), [])

        report = self.publisher.sync()

        self.assertTrue(report.current)
        self.assertEqual(len(report.created), 2)
        self.assertOneCommentEach()
        for allocation in (live, retired):
            self.assertEqual(self.comment_for(allocation).body, expected[allocation.allocation_id])
        self.assertEqual(self.fingerprint(), before)

    def test_a_rotated_thread_keeps_one_current_destination_and_its_links(self):
        allocation = self.launch("p1")
        self.publisher.sync()
        old_comments = self.comments()
        new = self.hub.rotate(REPO, ISSUE, board=ADDRESS, run="register")
        self.assertEqual(new, ISSUE + 1)

        report = self.publisher.sync()

        self.assertEqual(report.thread, f"{REPO}#{ISSUE + 1}")
        self.assertTrue(report.current)
        self.assertEqual(len(self.ours(issue=ISSUE + 1)), 1)
        self.assertEqual(self.comments(), old_comments, "the previous thread is kept as it was")
        body = self.issue_body(ISSUE + 1)
        self.assertIn(f"Previous threads: {REPO}#{ISSUE}", body)
        self.assertEqual(continuation_link(body, "predecessor")["issue"], ISSUE)
        self.assertEqual(continuation_link(self.issue_body(), "successor")["issue"], ISSUE + 1)
        self.stop(allocation)
        self.publisher.sync()
        self.assertEqual(self.comments(), old_comments)
        self.assertIn("held (stopped)", self.comment_for(allocation, ISSUE + 1).body)
        again = self.hub.rotate(REPO, ISSUE + 1, board=ADDRESS, run="register")
        self.assertEqual(self.publisher.sync().thread, f"{REPO}#{again}")
        self.assertNoLeak()

    def test_a_chain_that_does_not_link_back_is_refused(self):
        self.launch("p1")
        self.publisher.sync()
        new = self.hub.rotate(REPO, ISSUE, board=ADDRESS, run="register")
        self.hub._issues[(REPO, new)].body = "no link back"
        with self.assertRaises(RegisterRefused) as caught:
            self.publisher.sync()
        self.assertEqual(caught.exception.code, "continuation-unverified")
        self.assertEqual(self.ours(issue=new), [])

    def test_a_visibility_change_is_refused_until_the_audience_is_verified_again(self):
        allocation = self.launch("p1")
        self.publisher.sync()
        self.stop(allocation)
        before, posted = self.fingerprint(), len(self.hub.calls)
        stale_comment = self.comment_for(allocation)

        self.hub.inject("visibility_changed", to="public")
        with self.assertRaises(RegisterRefused) as caught:
            self.publisher.sync()
        self.assertEqual(caught.exception.code, "audience-unverified")
        self.assertEqual(self.comment_for(allocation), stale_comment)
        self.assertEqual(len(self.publisher.pending()), 1)
        self.assertTrue(self.publisher.pending()[0].startswith(final_marker(self, allocation)))
        self.assertFalse([c for c in self.hub.calls[posted:] if c in ("create_comment", "edit_comment", "write_issue_body")])

        self.hub.set_visibility(REPO, ISSUE, AUDIENCE)            # restored, but nobody has looked
        with self.assertRaises(RegisterRefused):
            self.publisher.sync()
        with self.assertRaises(RegisterRefused) as wrong:
            self.audience.verify(self.dest, observed_visibility="public", verified_by="hub-owner")
        self.assertEqual(wrong.exception.code, "audience-unverified")

        self.audience.verify(self.dest, observed_visibility=AUDIENCE, verified_by="hub-owner")
        self.assertTrue(self.publisher.sync().current)
        self.assertIn("held (stopped)", self.comment_for(allocation).body)
        self.assertEqual(self.fingerprint(), before)

    def test_a_changed_destination_publishes_nothing_until_its_audience_is_verified(self):
        self.launch("p1")
        self.publisher.sync()
        moved = destination(issue=ISSUE + 5)
        self.hub._issues[(REPO, ISSUE + 5)] = type(self.hub._issues[(REPO, ISSUE)])("Register", AUDIENCE)
        self.publisher.retarget(moved)
        writes = len(self.hub.calls)
        with self.assertRaises(RegisterRefused) as caught:
            self.publisher.sync()
        self.assertEqual(caught.exception.code, "audience-unverified")
        self.assertEqual(self.ours(issue=ISSUE + 5), [])
        self.assertFalse([c for c in self.hub.calls[writes:] if c.startswith(("create", "edit", "write"))])
        self.audience.verify(moved, observed_visibility=AUDIENCE, verified_by="hub-owner")
        self.assertTrue(self.publisher.sync().current)
        self.assertEqual(len(self.ours(issue=ISSUE + 5)), 1)

    def test_a_fresh_policy_cannot_publish_at_all(self):
        self.launch("p1")
        publisher = self.make_publisher(audience=AudiencePolicy())
        with self.assertRaises(RegisterRefused) as caught:
            publisher.sync()
        self.assertEqual(caught.exception.code, "audience-unverified")
        self.assertEqual(self.comments(), ())


class Privacy(Register):
    PRIVATE = ("lane:studio/B",)

    def test_no_provider_detail_or_private_scope_reaches_the_hub(self):
        public, private = self.launch("p1"), self.launch("secret-run", LANE_B)
        self.assertTrue(INSTANCE_ID.fullmatch(private.provider_host_id))
        self.publisher.sync()

        self.assertNoLeak()
        text = self.hub.dump()
        for hidden in ("secret-run", "lane:studio/B", "studio/B"):
            self.assertNotIn(hidden, text)
        body = self.comment_for(private).body
        self.assertIn("restricted:", body)
        self.assertIn("Details for this scope are restricted", body)
        self.assertIn("| Project | studio |", self.comment_for(public).body)
        self.assertIn("| Run | p1/primary |", self.comment_for(public).body)
        issue = self.issue_body()
        self.assertIn("**Coverage:** incomplete coverage: 1 private scope(s) redacted", issue)
        self.assertIn("| restricted:", issue)
        self.assertIn("withheld", issue)
        self.assertIn("**2 machine(s)** hold a slot", issue, "withheld scopes still count in the one fleet total")

    def test_a_restricted_handoff_names_no_real_project_run_or_scope(self):
        record = HandoffRecord("MQ-0X", "secret-project", "ready", 1, run_ref="secret-run", requester="lead",
                               accountable_scope="lane:studio/B",
                               links=("https://github.com/acme/secret-repo/issues/1",))
        self.publisher.sync((record,))
        text = self.hub.dump()
        for hidden in ("secret-project", "secret-run", "studio/B", "secret-repo"):
            self.assertNotIn(hidden, text)
        body = [c.body for c in self.ours() if "Earlier handoff" in c.body][0]
        self.assertRegex(body, r"\| Project \| restricted:[0-9a-f]{8} \|")
        self.assertRegex(body, r"\| Run \| restricted:[0-9a-f]{8} \|")
        self.assertRegex(body, r"\| Accountable scope \| restricted:[0-9a-f]{8} \|")
        self.assertIn("withheld from this audience", body)

    def test_a_restricted_handoff_leaks_no_configured_link_or_free_text_status(self):
        self.audience.links["MQ-0S"] = ("https://github.com/acme/secret-repo/issues/9",)
        records = (
            HandoffRecord("MQ-0S", "secret-project", "waiting on secret-operator for secret-repo", 1,
                          run_ref="secret-run", accountable_scope="lane:studio/B",
                          links=("https://github.com/acme/other-secret/issues/3",)),
            HandoffRecord("MQ-0T", "secret-project", "dispatching the launch codes", 1,
                          accountable_scope="lane:studio/B"),
            HandoffRecord("MQ-0P", "open-project", "waiting on the operator", 1, accountable_scope="lane:studio/A",
                          links=("https://github.com/banodoco/otto/issues/175",)))
        self.publisher.sync(records)
        text = self.hub.dump()
        for hidden in ("secret-repo", "secret-operator", "other-secret", "secret-project", "secret-run",
                       "launch codes", "dispatching", "github.com/acme", "studio/B"):
            self.assertNotIn(hidden, text)
        withheld = {c.body.splitlines()[1]: c.body for c in self.ours() if "Earlier handoff" in c.body}
        restricted = [body for body in withheld.values() if "withheld from this audience" in body]
        self.assertEqual(len(restricted), 2)
        for body in restricted:
            self.assertNotIn("| Link |", body)
        self.assertEqual(sorted(re.search(r"\| Status \| (.*) \|", body).group(1) for body in restricted),
                         ["waiting", "withheld"])
        public = [body for body in withheld.values() if "withheld from this audience" not in body][0]
        self.assertIn("| Status | waiting on the operator |", public)
        self.assertIn("https://github.com/banodoco/otto/issues/175", public)

    def test_a_restricted_allocation_leaks_no_configured_link_or_disposition(self):
        public, private = self.launch("p1"), self.launch("secret-run", LANE_B)
        self.release(private)
        self.audience.links[public.allocation_id] = ("https://github.com/banodoco/otto/issues/175",)
        self.audience.links[private.allocation_id] = ("https://github.com/acme/secret-repo/issues/2",)
        self.publisher.sync()
        self.assertNotIn("secret-repo", self.hub.dump())
        self.assertNotIn("| Link |", self.comment_for(private).body)
        self.assertIn("| Status | retired |", self.comment_for(private).body)
        self.assertNotIn("terminated", self.comment_for(private).body)
        self.assertIn("https://github.com/banodoco/otto/issues/175", self.comment_for(public).body)

    def test_the_fence_refuses_every_kind_of_leak(self):
        for leak in ("host i-0abcdef0123456789 is up", "arn:aws:ec2:us-east-1:123456789012:instance/x",
                     "account 123456789012", "token " + "a" * 40, "AKIAABCDEFGHIJKLMNOP",
                     "ghp_abcdefghijklmnopqrstuv", "connect over SSH", "client_token abc", "see the private brief",
                     "costs $12.50", "9 USD"):
            with self.subTest(leak=leak):
                with self.assertRaises(PrivacyViolation) as caught:
                    assert_redacted(leak)
                self.assertNotIn(leak, str(caught.exception))
        with self.assertRaises(PrivacyViolation):
            assert_redacted("host-1 is up", secrets=("host-1",))
        assert_redacted("alloc-123456789012 and message_id: alloc-reg-123456789012")

    def test_a_leak_in_a_configured_alias_stops_publication_before_anything_is_posted(self):
        self.audience.role_aliases["lead"] = "Lead (i-0abcdef0123456789)"
        self.launch("p1")
        with self.assertRaises(PrivacyViolation):
            self.publisher.sync()
        self.assertEqual(self.comments(), ())

    def test_unknown_actors_get_an_opaque_alias_and_unsafe_links_are_dropped(self):
        allocation = self.launch("p1")
        policy = AudiencePolicy(links={allocation.allocation_id: (
            "https://github.com/banodoco/otto/issues/175", "https://evil.example/x",
            "https://github.com/x?token=abc", "http://github.com/plain")})
        entry = redact_allocation(allocation, revision=1, events=("reserve",), now=self.clock(), audience=policy)
        self.assertEqual(entry.links, ("https://github.com/banodoco/otto/issues/175",))
        self.assertTrue(re.fullmatch(r"role-[0-9a-f]{8}", entry.requester))
        self.assertNotIn("lead", render_entry(entry).replace("Lead", ""))


class PrivateParentScope(Register):
    CEILINGS = {"workspace:secret": 4, "release:secret/r1": 4, "lane:secret/A": 2}
    PRIVATE = ("workspace:secret",)

    def test_a_private_workspace_hides_its_releases_and_lanes_everywhere(self):
        public = self.launch("p1")
        hidden = self.fleet.reserve_and_launch(FleetRequest(
            demand=DemandKey("secret", "launch-codes"), scope=ScopePath("acme", "secret", "r1", "A"),
            identity=LimitRequest("op-secret", "a1", 1), ask=ASK, requester="lead", holder="lead",
            cleanup_owner="lead", authority_token="good")).allocation
        self.publisher.sync()

        text = self.hub.dump()
        for name in ("secret", "launch-codes"):
            self.assertNotIn(name, text)
        body = self.comment_for(hidden).body
        for field in ("Project", "Run", "Accountable scope"):
            self.assertRegex(body, rf"\| {field} \| restricted:[0-9a-f]{{8}} \|")
        summary = self.issue_body()
        self.assertEqual(summary.count("| restricted:"), 3, "workspace, release and lane rows are all withheld")
        self.assertIn("incomplete coverage: 3 private scope(s) redacted", summary)
        self.assertIn("| lane:studio/A | 2 | 1 | 1 | 2 | lane:studio/A |", summary)
        self.assertIn("**2 machine(s)** hold a slot", summary)
        self.assertIn("| Accountable scope | lane:studio/A |", self.comment_for(public).body)

    def test_a_scope_key_alone_is_private_when_its_workspace_is(self):
        policy = AudiencePolicy(private_scopes=("workspace:secret",))
        for key in ("workspace:secret", "release:secret/r1", "lane:secret/A"):
            self.assertTrue(policy.scope_ref(key).startswith("restricted:"), key)
        self.assertEqual(policy.scope_ref("lane:studio/A"), "lane:studio/A")
        self.assertTrue(AudiencePolicy(private_scopes=("release:x/r1",)).is_private("lane:x/A", ("release:x/r1",)))


class SharedLaneAcrossReleases(Register):
    """Lane keys do not name their release: one lane can serve a public release and a private one."""

    CEILINGS = {"release:studio/r2": 4}
    PRIVATE = ("release:studio/r2",)
    SECRET_A, SECRET_B = ScopePath("acme", "studio", "r2", "A"), ScopePath("acme", "studio", "r2", "B")
    HIDDEN = ("secret-run", "r2", "studio/A", "studio/B", "p1/primary", "p2/primary")

    def assertHidden(self):
        text = self.hub.dump()
        for hidden in self.HIDDEN:
            self.assertNotIn(hidden, text)
        self.assertNoLeak()

    def test_a_private_release_sharing_a_public_releases_lane_is_hidden_in_every_order(self):
        for order in ("public first", "private first"):
            with self.subTest(order=order):
                self.setUp()
                if order == "public first":
                    public = self.launch("p1", LANE_A)
                    self.publisher.sync()
                    self.assertHidden()
                    secret = self.launch("secret-run", self.SECRET_A)
                else:
                    secret = self.launch("secret-run", self.SECRET_A)
                    self.publisher.sync()
                    self.assertHidden()
                    public = self.launch("p1", LANE_A)
                before = self.fingerprint()
                self.publisher.sync()
                self.assertHidden()
                self.assertEqual(self.fingerprint(), before)
                for allocation in (public, secret):
                    self.assertIn("Details for this scope are restricted", self.comment_for(allocation).body)
                    self.assertRegex(self.comment_for(allocation).body, r"\| Accountable scope \| restricted:[0-9a-f]{8} \|")

                secret = self.hand_over(secret, self.SECRET_B)                  # transferred
                self.publisher.sync()
                self.assertHidden()
                self.release(secret)                                           # retired
                self.publisher.sync()
                self.assertHidden()
                self.release(public)
                report = self.publisher.sync()
                self.assertTrue(report.current)
                self.assertHidden()
                self.assertOneCommentEach()
                issue = self.issue_body()
                self.assertNotIn("lane:studio/A", issue)
                self.assertIn("release:studio/r1", issue, "the public release alone is still shown")

    def test_a_lane_whose_ancestry_is_ambiguous_is_withheld_even_before_any_allocation(self):
        self.audience.links["MQ-0Z"] = ("https://github.com/acme/secret-repo/issues/1",)
        record = HandoffRecord("MQ-0Z", "secret-project", "waiting on secret-operator", 1, run_ref="secret-run",
                               accountable_scope="lane:studio/A")
        report = self.publisher.sync((record,))
        self.assertTrue(report.ok)
        text = self.hub.dump()
        for hidden in ("secret-project", "secret-run", "secret-operator", "secret-repo", "lane:studio/A", "studio/A"):
            self.assertNotIn(hidden, text)
        self.assertNotIn("lane:studio/B", self.issue_body())

    def test_a_handoff_is_withheld_for_any_private_ancestor_and_for_an_unknown_scope(self):
        policy = AudiencePolicy(private_scopes=("release:studio/r2",))
        for record in (HandoffRecord("H1", "p", "ready", 1, accountable_scope="lane:studio/Q",
                                     ancestors=("release:studio/r2",)),
                       HandoffRecord("H2", "p", "ready", 1),
                       HandoffRecord("H3", "p", "ready", 1, accountable_scope="not a scope key")):
            with self.subTest(handoff=record.handoff_id):
                entry = redact_handoff(record, policy)
                self.assertTrue(entry.restricted)
                self.assertEqual((entry.project_ref.startswith("restricted:"), entry.links), (True, ()))
        self.assertTrue(redact_handoff(HandoffRecord("H4", "p", "ready", 1, accountable_scope="lane:studio/Q"),
                                       policy, ancestors=("release:studio/r2",)).restricted)
        self.assertFalse(redact_handoff(HandoffRecord("H5", "p", "ready", 1, accountable_scope="lane:studio/Q"),
                                        policy).restricted)
        self.assertFalse(redact_handoff(HandoffRecord("H6", "p", "ready", 1), AudiencePolicy()).restricted)


class RetiredPrivateRelease(Register):
    """A private release that left the current ceilings still limits what an earlier handoff may reveal."""

    PRIVATE = ("release:studio/r-secret",)
    HIDDEN = ("secret-project", "secret-run", "secret-operator", "secret-repo", "r-secret", "studio/A",
              "p1/primary")

    def test_a_handoff_on_a_lane_once_shared_with_a_removed_private_release_stays_withheld(self):
        self.audience.links["MQ-0Z"] = ("https://github.com/acme/secret-repo/issues/1",)
        public = self.launch("p1", LANE_A)
        self.assertNotIn("release:studio/r-secret", self.config.ceilings)
        records = (HandoffRecord("MQ-0Z", "secret-project", "waiting on secret-operator", 1, run_ref="secret-run",
                                 accountable_scope="lane:studio/A",
                                 links=("https://github.com/acme/secret-repo/issues/2",)),)
        report = self.publisher.sync(records)
        self.assertTrue(report.ok)

        text = self.hub.dump()
        for hidden in self.HIDDEN:
            self.assertNotIn(hidden, text)
        self.assertNoLeak()
        handoff = [c.body for c in self.ours() if "Earlier handoff" in c.body][0]
        self.assertIn("withheld from this audience", handoff)
        self.assertNotIn("| Link |", handoff)
        self.assertRegex(self.comment_for(public).body, r"\| Accountable scope \| restricted:[0-9a-f]{8} \|")
        summary = self.issue_body()
        self.assertIn("| release:studio/r1 |", summary, "the public release alone is still shown")
        self.assertIn("| restricted:", summary, "the lane's summary row is withheld")

    def test_ancestry_recorded_by_any_handoff_withholds_the_lane_for_every_other_handoff(self):
        self.launch("p1", LANE_A)
        records = (HandoffRecord("MQ-0Y", "secret-project", "ready", 1, run_ref="secret-run",
                                 accountable_scope="lane:studio/B", ancestors=("release:studio/r-secret",)),
                   HandoffRecord("MQ-0X", "secret-project", "ready", 1, run_ref="secret-run",
                                 accountable_scope="lane:studio/A"))
        self.publisher.sync(records)
        text = self.hub.dump()
        for hidden in self.HIDDEN:
            self.assertNotIn(hidden, text)


class AuthorizedWriter(Register):
    def test_a_hub_authenticated_as_someone_else_is_refused_with_no_hub_write(self):
        self.dest = destination(authorized_writer="quota-publisher")
        self.audience.verify(self.dest, observed_visibility=AUDIENCE, verified_by="hub-owner")
        self.hub = FixtureHub(writer="rogue-bot", repository=REPO, issue=ISSUE, visibility=AUDIENCE)
        publisher = self.make_publisher()
        allocation = self.launch("p1")
        body, before = self.issue_body(), self.fingerprint()
        entry = redact_allocation(allocation, revision=1, events=("reserve",), now=self.clock(), audience=self.audience)

        for _ in range(3):
            with self.assertRaises(RegisterRefused) as caught:
                publisher.sync()
            self.assertEqual(caught.exception.code, "unauthorized-writer")
        with self.assertRaises(RegisterRefused):
            publisher.publish(entry)

        self.assertEqual(self.comments(), ())
        self.assertEqual(self.issue_body(), body)
        self.assertEqual(set(self.hub.calls), {"authenticated_writer"}, "nothing else was even read")
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(publisher.consecutive_failures, 3)

    def test_the_authorized_writer_publishes(self):
        self.launch("p1")
        self.assertEqual(self.hub.authenticated_writer(), BOT)
        self.assertTrue(self.publisher.sync().current)


class DurableState(Register):
    def state_dir(self):
        return self.root / "publisher-state"

    def test_a_restarted_publisher_keeps_what_it_owed_during_an_outage(self):
        first = self.make_publisher(state_dir=self.state_dir(), escalate_after=2)
        kept = self.launch("p1")
        self.assertTrue(first.sync().current)
        self.hub.inject("outage")
        self.stop(kept)
        ghost = self.launch("p2", LANE_B)
        self.release(ghost)
        for _ in range(2):
            self.assertFalse(first.sync().ok)
        owed = first.pending()
        self.assertEqual(len(owed), 2)

        restarted = self.make_publisher(state_dir=self.state_dir(), escalate=self.escalated.append, escalate_after=2)
        self.assertEqual(restarted.pending(), owed)
        self.assertEqual(restarted.consecutive_failures, 2)
        self.assertIsNotNone(restarted.open_escalation)
        self.assertEqual(restarted.open_escalation.route, "fleet-operator")
        self.assertEqual(restarted.last_success_at, first.last_success_at)
        self.assertFalse(restarted.sync().ok)
        self.assertEqual((restarted.consecutive_failures, self.escalated), (3, []), "the open escalation is not raised twice")

        self.hub.recover()
        report = restarted.sync()
        self.assertTrue(report.current and report.ok)
        self.assertEqual(report.created, (final_marker(self, ghost),))
        self.assertOneCommentEach()
        for publisher in (restarted, self.make_publisher(state_dir=self.state_dir())):
            self.assertEqual((publisher.pending(), publisher.consecutive_failures, publisher.open_escalation),
                             ((), 0, None))
        self.assertEqual(self.escalated, [])

    def test_an_in_memory_publisher_forgets_a_restart_and_adopts_the_hub(self):
        self.launch("p1")
        self.assertTrue(self.publisher.sync().current)
        again = self.make_publisher()
        self.assertEqual(again.pending(), ())
        self.assertTrue(again.sync().current)
        self.assertOneCommentEach()

    def test_two_os_processes_racing_one_register_make_one_comment_per_allocation(self):
        allocations = [self.launch("p1"), self.launch("p2"), self.launch("p3", LANE_B), self.launch("p4", LANE_B)]
        self.release(allocations[3])
        before = self.fingerprint()
        hub = SharedFileHub(self.root / "hub.pickle", writer=BOT, repository=REPO, issue=ISSUE, visibility=AUDIENCE)
        spec = {"tests": str(Path(__file__).resolve().parent), "root": str(self.root), "hub": str(self.root / "hub.pickle"),
                "store": self.store.path, "ceilings": dict(self.config.ceilings), "state": str(self.state_dir()),
                "now": self.clock()}
        processes = [subprocess.Popen([sys.executable, "-B", "-c", RACER, json.dumps({**spec, "name": name})],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                     for name in ("one", "two")]
        try:
            deadline = time.monotonic() + 60
            while not all((self.root / f"ready-{name}").exists() for name in ("one", "two")):
                self.assertTrue(all(p.poll() is None for p in processes), "a publisher process died at start-up")
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.01)
            (self.root / "go").touch()
            results = [(p.communicate(timeout=120), p.returncode) for p in processes]
        finally:
            for process in processes:
                process.kill()
                process.wait()
        for (out, err), code in results:
            self.assertEqual(code, 0, err)
            self.assertTrue(all(ok for ok, _ in json.loads(out)))
            self.assertTrue(json.loads(out)[-1][1])

        comments = [c for c in hub.comments_of(REPO, ISSUE) if c.author == BOT]
        markers = [line for c in comments for line in c.body.splitlines() if line.startswith("message_id: alloc-reg-")]
        self.assertEqual(sorted(markers), sorted({f"message_id: {final_marker(self, a)}" for a in allocations}))
        self.assertEqual(len(comments), 4)
        calls = hub.recorded()
        self.assertEqual((calls.count("create_comment"), calls.count("delete_comment")), (4, 0),
                         "one writer at a time: no duplicate was ever made, then cleaned up")
        self.assertEqual(self.fingerprint(), before)


class NewestDuplicateStands(Register):
    @staticmethod
    def revision(comment):
        return int(re.search(r"^fleet_revision: (\d+)$", comment.body, re.MULTILINE).group(1))

    def test_a_later_duplicate_ahead_of_fleet_is_kept_and_the_older_one_removed(self):
        allocation = self.launch("p1")
        self.publisher.sync()
        first = self.comment_for(allocation)
        ahead = first.body.replace(f"fleet_revision: {self.revision(first)}", f"fleet_revision: {self.revision(first) + 5}")
        later = self.hub.post_as(BOT, REPO, ISSUE, ahead)
        before = self.fingerprint()

        report = self.publisher.sync()

        self.assertEqual(self.ours(), [later], "the newer evidence stands")
        self.assertEqual(report.deduplicated, (final_marker(self, allocation),))
        self.assertEqual(len(report.rejected), 1)
        self.assertIn("older than", report.rejected[0])
        self.assertFalse(report.current)
        self.assertEqual(self.fingerprint(), before)

    def test_the_newer_duplicate_is_updated_when_fleet_has_moved_past_both(self):
        allocation = self.launch("p1")
        self.publisher.sync()
        first = self.comment_for(allocation)
        newer = first.body.replace(f"fleet_revision: {self.revision(first)}", f"fleet_revision: {self.revision(first) + 1}")
        later = self.hub.post_as(BOT, REPO, ISSUE, newer)
        self.stop(allocation)
        fleet_revision = self.store.history(allocation.allocation_id)[-1].sequence
        self.assertGreater(fleet_revision, self.revision(first) + 1)

        report = self.publisher.sync()

        self.assertTrue(report.current)
        (survivor,) = self.ours()
        self.assertEqual(survivor.comment_id, later.comment_id)
        self.assertEqual(self.revision(survivor), fleet_revision)
        self.assertIn("held (stopped)", survivor.body)

    def test_equal_revisions_keep_the_earliest_comment(self):
        allocation = self.launch("p1")
        self.publisher.sync()
        first = self.comment_for(allocation)
        self.hub.post_as(BOT, REPO, ISSUE, first.body)
        self.assertEqual(self.publisher.sync().deduplicated, (final_marker(self, allocation),))
        self.assertEqual(self.ours(), [first])


class BoardlessWorkspace(Register):
    def scenario(self, hub_faults):
        """The same operations, with the register on, broken or absent. Returns what Fleet decided and kept."""

        self.setUp()
        publisher = (self.make_publisher(destination=None) if hub_faults == "boardless" else self.publisher)
        if hub_faults == "outage":
            self.hub.inject("outage")
        decisions, calls = [], []
        steps = (
            lambda: self.fleet.reserve_and_launch(self.request("p1")),
            lambda: self.fleet.reserve_and_launch(self.request("p2")),
            lambda: self.fleet.reserve_and_launch(self.request("p3")),            # lane A is full: a refusal
            lambda: self.fleet.reserve_and_launch(self.request("p1")),            # the same ask: the same machine
            lambda: self.hand_over(self.store.allocations()[0]),
            lambda: self.stop(self.store.allocations()[1]),
            lambda: self.release(self.store.allocations()[0]),
            lambda: self.fleet.reserve_and_launch(self.request("p3", operation="op-p3b")),
        )
        for step in steps:
            decisions.append(step())
            publisher.sync()
            if hub_faults == "deleted":
                for comment in self.ours():
                    self.hub.human_delete(REPO, ISSUE, comment.comment_id)
            calls.append(len(self.hub.calls))
        history = {a.allocation_id: self.store.history(a.allocation_id) for a in self.store.allocations()}
        return decisions, self.store.allocations(), history, self.provider.provision_calls, calls

    def test_decisions_and_history_are_identical_with_the_register_off_broken_or_on(self):
        boardless = self.scenario("boardless")
        self.assertEqual(self.hub.calls, [], "a boardless workspace makes zero Hub calls")
        self.assertEqual(boardless[4], [0] * 8)
        self.assertEqual([d.outcome for d in boardless[0][:4]], ["granted", "granted", "waiting", "existing"])
        self.assertEqual(boardless[0][2].code, "ceiling-reached")
        self.assertEqual(len(boardless[2]), 3, "complete Fleet history for every allocation")
        for mode in ("published", "outage", "deleted"):
            with self.subTest(mode=mode):
                other = self.scenario(mode)
                self.assertEqual(other[:4], boardless[:4])
                self.assertGreater(other[4][-1], 0)

    def test_a_boardless_publisher_needs_no_hub_and_reports_nothing_pending(self):
        self.launch("p1")
        publisher = MachineAllocationsPublisher(store=ReadOnlyStore(self.store), ceilings=self.config.ceilings,
                                                destination=None, clock=self.clock)
        report = publisher.sync()
        self.assertTrue(report.ok and report.boardless)
        self.assertFalse(publisher.stale())
        self.assertEqual(publisher.pending(), ())
        with self.assertRaises(RegisterRefused):
            MachineAllocationsPublisher(store=ReadOnlyStore(self.store), ceilings={}, destination=self.dest,
                                        clock=self.clock)


class PublicationNeverActs(Register):
    def test_every_hostile_hub_leaves_fleet_and_provider_exactly_as_they_were(self):
        allocations = [self.launch("p1"), self.launch("p2", LANE_B)]
        self.release(allocations[1])
        before = self.fingerprint()
        sabotage = (
            lambda: self.hub.inject("outage"),
            lambda: self.hub.recover(),
            lambda: self.hub.inject("lost_reply_after_post"),
            lambda: self.hub.inject("duplicate_delivery"),
            lambda: [self.hub.human_delete(REPO, ISSUE, c.comment_id) for c in self.ours()],
            lambda: self.hub.rotate(REPO, ISSUE, board=ADDRESS, run="register"),
            lambda: self.hub.inject("visibility_changed", to="public"),
        )
        for action in sabotage:
            action()
            try:
                self.publisher.sync()
            except RegisterRefused:
                pass
            self.assertEqual(self.fingerprint(), before)
        self.assertEqual(self.provider.provision_calls, 2)
        self.assertEqual(self.provider.purchases, 2)

    def test_the_publisher_cannot_reach_a_write_api(self):
        self.launch("p1")
        publisher = self.make_publisher()
        publisher.sync()
        for name in ("transaction", "activate", "fence", "provision", "reserve_and_launch", "release_host"):
            self.assertFalse(hasattr(publisher._store, name), name)

    def test_a_hub_failure_is_a_publication_failure_not_a_fleet_failure(self):
        self.launch("p1")
        self.hub.inject("outage")
        report = self.publisher.sync()
        self.assertEqual((report.ok, report.fault), (False, "HubOutageError"))
        self.assertEqual(self.store.allocations()[0].state, "active")


if __name__ == "__main__":
    unittest.main()
