"""AW-3 focused proof: offline provider task operations.

The card is ``dev/projects/aws-worker-environment/tasks.md`` row AW-3 and the
checklist is ``dev/releases/managed-workers/aws.md``. The proof drives the
driver against ``driver.SimulatedEcsTransport`` only, so no account, credential,
socket or billing permission is involved:

- a lost ``RunTask`` reply is recovered by readback with the original client
  token, and a retry after a crash reuses that token instead of launching twice;
- partial provider failure (``failures[]``) leaves no resource and stays
  retryable, and an identity the paginated read cannot describe is surfaced, not
  dropped;
- a retry that changes the immutable launch parameters is refused before the
  provider is called;
- paged reads walk every page, and a bounded walk reports incomplete coverage;
- eventual consistency and delayed stop settlement are handled by bounded
  polling with the last observed status retained;
- only the intended task can be stopped, and the operation ID, private resource
  ID and provider start and stop times survive teardown and a coordinator
  restart;
- the transport surface is exactly the four ECS task calls and no credential is
  read.
"""

from __future__ import annotations

import itertools
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "aws"))

import driver  # noqa: E402  (imported from the deploy tree, not the package)

CLUSTER = "aw-cluster"
TASK_DEFINITION = "taskdef-aw:3"
# A deliberately wrong local clock: provider times must never come from here.
LOCAL_NOW = "2026-12-18T00:00:00Z"
PROVIDER_DAY = "2026-12-10T"

FORBIDDEN_SOURCE_TOKENS = (
    "boto3",
    "botocore",
    "AWS_ACCESS_KEY",
    "AWS_SECRET",
    "AWS_SESSION_TOKEN",
    "os.environ",
    "getenv",
    "CostExplorer",
    "GetCostAndUsage",
    "GetCostForecast",
    "ListBudgets",
    "PriceList",
)


# The AW-3 modules: the injected-transport driver, its simulator, ledger and
# values. They make no AWS call and read no credential or environment of their
# own, so every forbidden token binds these files.
AW3_MODULES = frozenset({
    "__init__.py", "client.py", "errors.py", "ledger.py", "model.py", "transport.py",
})
# The published launcher beside them (``ec2_fleet_transport.py``, ``ec2_cli.py``)
# reads its endpoint from the environment by design — a documented, value-free
# configuration surface with its own zero-secret proof in
# ``tests/aws/test_ec2_fleet_transport.py`` — so only these two tokens are
# allowed there; it still reaches no SDK or billing API.
LAUNCHER_ALLOWED_TOKENS = frozenset({"os.environ", "getenv"})

# Calls a driver must never make or expose: launch and verified shutdown work
# with no billing permission at all.
BILLING_CALLS = (
    "get_cost_and_usage",
    "get_cost_forecast",
    "describe_account_attributes",
    "list_budgets",
    "create_budget",
)


def provider_clock():
    """A provider clock that advances one minute per call."""

    ticks = itertools.count(1)

    def clock() -> str:
        return f"{PROVIDER_DAY}09:{next(ticks):02d}:00Z"

    return clock


def intent(operation_id: str = "op-a1", **changes) -> driver.LaunchIntent:
    """A valid launch intent for one bounded standalone task."""

    fields = dict(
        operation_id=operation_id,
        attempt_id=f"res-{operation_id}",
        generation=1,
        workspace="workspace:fixture",
        task="task:alpha/A-3",
        run="fixture-run",
        task_definition=TASK_DEFINITION,
    )
    fields.update(changes)
    return driver.LaunchIntent(**fields)


class DriverCase(unittest.TestCase):
    """A driver over a disposable ledger and the offline ECS simulator."""

    visibility_delay_polls = 0
    transition_polls = 1
    stop_settles_after_polls = 0
    page_size = 2

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger_path = Path(self.tmp.name) / "operations.json"
        self.transport = driver.SimulatedEcsTransport(
            page_size=self.page_size,
            visibility_delay_polls=self.visibility_delay_polls,
            transition_polls=self.transition_polls,
            stop_settles_after_polls=self.stop_settles_after_polls,
            clock=provider_clock(),
        )
        self.driver = self.make_driver()

    def make_driver(self, **changes) -> driver.TaskDriver:
        options = dict(cluster=CLUSTER, sleep=lambda _seconds: None, now=lambda: LOCAL_NOW)
        options.update(changes)
        return driver.TaskDriver(self.transport,
                                 driver.OperationLedger(self.ledger_path), **options)

    def start(self, operation_id: str = "op-a1") -> dict:
        """Launch one operation and wait until the provider reports it running."""

        self.driver.launch(intent(operation_id))
        return self.driver.wait_for_status(operation_id, driver.Status.RUNNING)


class OfflineGuarantee(DriverCase):
    """The driver is mocked, offline and needs no billing permission."""

    def test_declares_offline_mode(self):
        self.assertEqual(driver.MODE, "offline")

    def test_driver_sources_import_no_aws_sdk_and_read_no_credentials(self):
        sources = {
            path.name: path.read_text(encoding="utf-8")
            for path in sorted((ROOT / "deploy" / "aws" / "driver").glob("*.py"))
        }
        self.assertTrue(sources)
        for name, source in sources.items():
            tokens = FORBIDDEN_SOURCE_TOKENS if name in AW3_MODULES else tuple(
                token for token in FORBIDDEN_SOURCE_TOKENS
                if token not in LAUNCHER_ALLOWED_TOKENS)
            for token in tokens:
                with self.subTest(module=name, token=token):
                    self.assertNotIn(token, source)
        self.assertNotIn("boto3", sys.modules)
        self.assertNotIn("botocore", sys.modules)

    def test_transport_surface_is_only_the_four_task_calls(self):
        self.assertEqual(
            driver.ALLOWED_CALLS,
            {"RunTask", "DescribeTasks", "ListTasks", "StopTask"},
        )
        self.assertIsInstance(self.transport, driver.EcsTransport)
        for name in BILLING_CALLS:
            with self.subTest(call=name):
                self.assertFalse(hasattr(self.transport, name))
                self.assertFalse(hasattr(self.driver, name))

    def test_full_lifecycle_needs_no_billing_call_and_no_network(self):
        real_socket = socket.socket

        def explode(*_args, **_kwargs):  # pragma: no cover - must never run
            raise AssertionError("the driver attempted a network connection")

        socket.socket = explode  # type: ignore[assignment]
        try:
            self.start()
            self.driver.stop("op-a1", reason="drain complete")
            record = self.driver.teardown("op-a1")
        finally:
            socket.socket = real_socket  # type: ignore[assignment]

        self.assertEqual(record["state"], driver.State.STOPPED)
        self.assertLessEqual(set(self.transport.calls), set(driver.ALLOWED_CALLS))
        for name in BILLING_CALLS:
            self.assertNotIn(name, self.transport.calls)

    def test_full_lifecycle_needs_no_credentials_in_the_environment(self):
        with patch.dict(os.environ, {}, clear=True):
            self.start()
            record = self.driver.stop("op-a1", reason="drain complete")
        self.assertEqual(record["state"], driver.State.STOPPED)
        self.assertTrue(record["resource_id"].startswith("arn:aws:ecs:"))


class IntentIdentity(DriverCase):
    """The token and fingerprint bind one immutable attempt."""

    def test_identical_inputs_reuse_one_token_and_one_fingerprint(self):
        first, second = intent(), intent()
        self.assertEqual(first.client_token(), second.client_token())
        self.assertEqual(first.fingerprint(), second.fingerprint())
        self.assertEqual(len(first.client_token()), 43)
        self.assertEqual(set(first.client_token()) - set("ot-0123456789abcdef"), set())

    def test_changed_parameters_change_the_fingerprint_not_the_attempt_token(self):
        base = intent()
        changed = intent(task_definition="taskdef-other:9")
        self.assertEqual(base.client_token(), changed.client_token())
        self.assertNotEqual(base.fingerprint(), changed.fingerprint())

    def test_identity_tags_are_pinned_on_every_launch(self):
        tags = intent().tag_map()
        self.assertEqual(tags["otto:operation-id"], "op-a1")
        self.assertEqual(tags["otto:attempt"], "res-op-a1")
        self.assertEqual(tags["otto:generation"], "1")
        self.assertEqual(intent().started_by, "otto/workspace:fixture/op-a1")

    def test_unbounded_or_unidentified_intents_are_refused(self):
        cases = (
            {"count": 2},
            {"operation_id": ""},
            {"operation_id": "op a1"},
            {"attempt_id": ""},
            {"generation": 0},
            {"generation": True},
            {"workspace": ""},
            {"task": ""},
            {"run": ""},
            {"task_definition": ""},
            {"started_by": " "},
        )
        for changes in cases:
            with self.subTest(changes=changes):
                with self.assertRaises(driver.InvalidIntent):
                    intent(**changes)


class DuplicateStart(DriverCase):
    """One operation identity yields exactly one provider task."""

    def test_repeat_launch_returns_the_same_task_without_calling_the_provider(self):
        first = self.driver.launch(intent())
        self.transport.calls.clear()
        second = self.driver.launch(intent())
        self.assertEqual(first["resource_id"], second["resource_id"])
        self.assertEqual(self.transport.calls, [])

    def test_lost_reply_is_recovered_by_readback_with_the_original_token(self):
        self.transport.lose_next_run_task_reply = True
        record = self.driver.launch(intent())
        expected = self.transport.resource_for_token(intent().client_token())
        self.assertEqual(record["resource_id"], expected)
        self.assertEqual(record["failure_reason"], "")
        self.assertEqual(self.transport.tokens_seen, [intent().client_token()])
        # The same intent cannot start a second task afterwards either.
        self.assertEqual(self.driver.launch(intent())["resource_id"], expected)
        self.assertEqual(self.transport.calls.count("RunTask"), 1)
        self.assertEqual(len(self.transport.running_tasks()), 1)

    def test_unreadable_lost_reply_stays_unknown_and_a_retry_reuses_the_token(self):
        # The task exists but is not visible long enough for the first readback.
        self.transport.visibility_delay_polls = 12
        self.transport.lose_next_run_task_reply = True
        with self.assertRaises(driver.OutcomeUnknown) as ctx:
            self.driver.launch(intent())
        self.assertIn("lost RunTask reply", str(ctx.exception))
        unknown = self.driver.inspect("op-a1")
        self.assertEqual(unknown["state"], driver.State.UNKNOWN)
        self.assertTrue(unknown["unresolved"])
        self.assertEqual(unknown["resource_id"], "")

        # A retry re-sends the original token; the provider returns the task it
        # already created instead of starting a second one.
        recovered = self.make_driver(max_polls=40).launch(intent())
        self.assertEqual(recovered["resource_id"],
                         self.transport.resource_for_token(intent().client_token()))
        self.assertEqual(self.transport.calls.count("RunTask"), 2)
        self.assertEqual(self.transport.tokens_seen,
                         [intent().client_token(), intent().client_token()])
        self.assertEqual(len(self.transport.running_tasks()), 1)

    def test_conflicting_retry_is_rejected_before_the_provider_is_called(self):
        launched = self.driver.launch(intent())
        self.transport.calls.clear()
        with self.assertRaises(driver.ConflictingRetry):
            self.driver.launch(intent(task_definition="taskdef-other:9"))
        with self.assertRaises(driver.ConflictingRetry):
            self.driver.launch(intent(generation=2))
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(self.driver.inspect("op-a1")["resource_id"], launched["resource_id"])
        self.assertEqual(len(self.transport.running_tasks()), 1)

    def test_conflicting_retry_across_clusters_is_rejected(self):
        self.driver.launch(intent())
        other = self.make_driver(cluster="other-cluster")
        with self.assertRaises(driver.ConflictingRetry):
            other.launch(intent())

    def test_two_provider_resources_for_one_operation_are_refused(self):
        original = intent()
        duplicate = self.transport.inject_foreign_task(
            cluster=CLUSTER, started_by=original.started_by,
            task_definition=TASK_DEFINITION, tags=original.tag_map())
        self.transport.lose_next_run_task_reply = True
        with self.assertRaises(driver.AmbiguousResource) as ctx:
            self.driver.launch(original)
        self.assertEqual(len(ctx.exception.context["resources"]), 2)
        self.assertIn(duplicate, ctx.exception.context["resources"])
        self.assertEqual(self.driver.inspect("op-a1")["resource_id"], "")


class ProviderFailures(DriverCase):
    """Partial failure is visible, creates nothing and stays retryable."""

    def test_partial_failure_records_no_resource_and_can_be_retried(self):
        self.transport.run_task_failures = [
            {"arn": "", "reason": "RESOURCE:CPU", "detail": "no Fargate capacity"}
        ]
        with self.assertRaises(driver.LaunchFailed) as ctx:
            self.driver.launch(intent())
        self.assertIn("no Fargate capacity", str(ctx.exception))

        refused = self.driver.inspect("op-a1")
        self.assertEqual(refused["state"], driver.State.REFUSED)
        self.assertEqual(refused["resource_id"], "")
        self.assertEqual(refused["failures"], [
            {"arn": "", "reason": "RESOURCE:CPU", "detail": "no Fargate capacity"}
        ])
        self.assertFalse(refused["unresolved"])

        # The identical intent is a retry, not a conflicting one.
        recovered = self.driver.launch(intent())
        self.assertTrue(recovered["resource_id"])
        self.assertEqual(self.transport.calls.count("RunTask"), 2)
        self.assertEqual(len(self.transport.running_tasks()), 1)

    def test_provider_refuses_token_reuse_with_different_parameters(self):
        self.transport.run_task(
            cluster=CLUSTER, task_definition=TASK_DEFINITION, client_token="ot-shared",
            count=1, launch_type="FARGATE", started_by="otto/x", tags={}, overrides={})
        with self.assertRaises(driver.ProviderError) as ctx:
            self.transport.run_task(
                cluster=CLUSTER, task_definition="taskdef-other:9", client_token="ot-shared",
                count=1, launch_type="FARGATE", started_by="otto/x", tags={}, overrides={})
        self.assertEqual(ctx.exception.provider_code, "ClientException")


class PagedReads(DriverCase):
    """Listings are paged, described in batches and never silently truncated."""

    def test_listing_walks_every_page_and_describes_it(self):
        for index in range(5):
            self.driver.launch(intent(f"op-{index}"))
        listing = self.driver.list_tasks()
        self.assertEqual(len(listing["tasks"]), 5)
        self.assertEqual(listing["pages"], 3)
        self.assertTrue(listing["complete"])
        self.assertEqual(listing["next_token"], "")
        self.assertEqual(listing["missing"], [])
        self.assertEqual(self.transport.calls.count("ListTasks"), 3)
        self.assertEqual(self.transport.calls.count("DescribeTasks"), 3)

    def test_listing_filtered_by_launch_marker_finds_one_operation(self):
        self.driver.launch(intent("op-a1"))
        self.driver.launch(intent("op-b1"))
        listing = self.driver.list_tasks(started_by=intent("op-b1").started_by)
        self.assertEqual([task.resource_id for task in listing["tasks"]],
                         [self.driver.inspect("op-b1")["resource_id"]])

    def test_bounded_walk_reports_incomplete_coverage(self):
        for index in range(5):
            self.driver.launch(intent(f"op-{index}"))
        listing = self.driver.list_tasks(max_pages=1)
        self.assertFalse(listing["complete"])
        self.assertEqual(len(listing["tasks"]), self.page_size)
        self.assertEqual(listing["next_token"], str(self.page_size))

    def test_identity_the_listing_cannot_describe_is_surfaced(self):
        self.driver.launch(intent())
        stale = f"arn:aws:ecs:eu-central-1:123456789012:task/{CLUSTER}/reaped"
        self.transport.stale_listing_arns = [stale]
        listing = self.driver.list_tasks()
        self.assertEqual(listing["missing"], [stale])
        self.assertEqual(len(listing["tasks"]), 1)

    def test_readback_failure_is_raised_not_swallowed(self):
        self.start()
        self.transport.describe_failures_remaining = 1
        with self.assertRaises(driver.TransportError):
            self.driver.wait_for_status("op-a1", driver.Status.RUNNING, max_polls=1)


class DelayedTransitions(DriverCase):
    """Eventual consistency is polled, bounded and visible."""

    visibility_delay_polls = 2
    transition_polls = 2

    def test_task_reaches_running_after_delayed_visibility(self):
        launched = self.driver.launch(intent())
        self.assertEqual(launched["last_status"], driver.Status.PROVISIONING)
        self.assertEqual(launched["started_at"], "")
        running = self.driver.wait_for_status("op-a1", driver.Status.RUNNING, max_polls=12)
        self.assertEqual(running["last_status"], driver.Status.RUNNING)
        self.assertEqual(running["state"], driver.State.RUNNING)
        self.assertTrue(running["started_at"].startswith(PROVIDER_DAY))

    def test_status_wait_is_bounded_and_keeps_the_last_observation(self):
        self.driver.launch(intent())
        with self.assertRaises(driver.TimeoutWaiting) as ctx:
            self.driver.wait_for_status("op-a1", driver.Status.RUNNING, max_polls=1)
        self.assertIn("never reached", str(ctx.exception))
        # The last readback is retained; a bounded wait never blanks the record.
        self.assertEqual(ctx.exception.context["last_status"], driver.Status.PROVISIONING)
        self.assertEqual(self.driver.inspect("op-a1")["last_status"], driver.Status.PROVISIONING)


class StopSettlement(DriverCase):
    """StopTask can be accepted before the task reads back as stopped."""

    stop_settles_after_polls = 3

    def test_stop_then_readback_settlement_preserves_both_times(self):
        self.start()
        stopping = self.driver.stop("op-a1", reason="drain complete")
        self.assertEqual(stopping["state"], driver.State.STOPPING)
        self.assertEqual(stopping["stopped_at"], "")
        self.assertTrue(stopping["unresolved"])

        stopped = self.driver.wait_for_status("op-a1", driver.Status.STOPPED, max_polls=6)
        self.assertEqual(stopped["state"], driver.State.STOPPED)
        self.assertTrue(stopped["stopped_at"].startswith(PROVIDER_DAY))
        self.assertLess(stopped["started_at"], stopped["stopped_at"])
        self.assertFalse(stopped["unresolved"])

    def test_lost_stop_reply_stays_unresolved_then_reconciles(self):
        self.start()
        before = self.driver.inspect("op-a1")
        self.transport.stop_failures_remaining = 1
        with self.assertRaises(driver.TransportError):
            self.driver.stop("op-a1", reason="drain complete")
        unresolved = self.driver.inspect("op-a1")
        self.assertEqual(unresolved["state"], driver.State.STOPPING)
        self.assertTrue(unresolved["unresolved"])
        self.assertIn("lost StopTask reply", unresolved["failure_reason"])
        self.assertEqual(unresolved["started_at"], before["started_at"])

        # Readback wins over the unacknowledged request: the provider still runs
        # the task, so the operation stays unresolved rather than claiming a stop.
        reconciled = self.driver.reconcile("op-a1")
        self.assertEqual(reconciled["state"], driver.State.STOPPING)
        self.assertEqual(reconciled["last_status"], driver.Status.RUNNING)
        self.assertTrue(reconciled["unresolved"])

        # Re-issuing the stop is idempotent once the reply arrives.
        self.driver.stop("op-a1", reason="drain complete")
        stopped = self.driver.wait_for_status("op-a1", driver.Status.STOPPED, max_polls=6)
        self.assertEqual(stopped["state"], driver.State.STOPPED)
        self.assertTrue(stopped["stopped_at"].startswith(PROVIDER_DAY))
        self.assertEqual(stopped["failure_reason"], "")


class StopScope(DriverCase):
    """Only the private resource this operation owns can be stopped."""

    def test_stop_refuses_a_foreign_resource(self):
        foreign = self.transport.inject_foreign_task(
            cluster=CLUSTER, started_by="otto/someone-else",
            task_definition="taskdef-other:1")
        self.start()
        self.transport.calls.clear()
        with self.assertRaises(driver.NotOwner) as ctx:
            self.driver.stop("op-a1", reason="drain complete", expected_resource_id=foreign)
        self.assertEqual(ctx.exception.context["owner"],
                         self.driver.inspect("op-a1")["resource_id"])
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(self.transport.task_status(foreign), driver.Status.RUNNING)
        self.assertEqual(self.driver.inspect("op-a1")["state"], driver.State.RUNNING)

    def test_stop_refuses_an_unknown_operation(self):
        self.start()
        with self.assertRaises(driver.UnknownOperation):
            self.driver.stop("op-missing", reason="drain complete")
        with self.assertRaises(driver.UnknownOperation):
            self.driver.drain("op-missing", checkpoint_ref="checkpoint-1")
        with self.assertRaises(driver.UnknownOperation):
            self.driver.wait_for_status("op-missing", driver.Status.RUNNING)

    def test_operation_without_a_resource_cannot_be_stopped(self):
        self.transport.run_task_failures = [{"arn": "", "reason": "RESOURCE:CPU", "detail": ""}]
        with self.assertRaises(driver.LaunchFailed):
            self.driver.launch(intent())
        with self.assertRaises(driver.UnknownOperation):
            self.driver.stop("op-a1", reason="drain complete")
        with self.assertRaises(driver.UnknownOperation):
            self.driver.drain("op-a1", checkpoint_ref="checkpoint-1")

    def test_stop_is_idempotent_and_keeps_the_first_stop_time(self):
        self.start()
        first = self.driver.stop("op-a1", reason="drain complete")
        calls = list(self.transport.calls)
        second = self.driver.stop("op-a1", reason="drain complete")
        self.assertEqual(second["stopped_at"], first["stopped_at"])
        self.assertEqual(self.transport.calls, calls)

    def test_stopping_one_operation_leaves_the_other_running(self):
        self.start("op-a1")
        self.start("op-b1")
        self.driver.stop("op-a1", reason="drain complete")
        self.assertEqual(self.transport.calls.count("StopTask"), 1)
        survivor = self.driver.inspect("op-b1")
        self.assertEqual(survivor["state"], driver.State.RUNNING)
        self.assertEqual(survivor["stopped_at"], "")
        self.assertEqual(self.transport.task_status(survivor["resource_id"]),
                         driver.Status.RUNNING)
        self.assertEqual(self.driver.list_tasks()["missing"], [])


class IdentityThroughTeardown(DriverCase):
    """Operation ID, private resource ID and provider times survive teardown."""

    def test_teardown_preserves_identity_and_times(self):
        self.start()
        self.driver.drain("op-a1", checkpoint_ref="checkpoint-7")
        stopped = self.driver.stop("op-a1", reason="drain complete")
        record = self.driver.teardown("op-a1")
        self.assertEqual(record, stopped)
        self.assertEqual(record["operation_id"], "op-a1")
        self.assertEqual(record["attempt_id"], "res-op-a1")
        self.assertEqual(record["generation"], 1)
        self.assertEqual(record["resource_id"],
                         self.transport.resource_for_token(intent().client_token()))
        self.assertEqual(record["checkpoint_ref"], "checkpoint-7")
        self.assertEqual(record["stop_reason"], "drain complete")
        self.assertTrue(record["started_at"].startswith(PROVIDER_DAY))
        self.assertTrue(record["stopped_at"].startswith(PROVIDER_DAY))
        self.assertEqual(record["state"], driver.State.STOPPED)
        self.assertFalse(record["unresolved"])

    def test_times_come_from_the_provider_not_the_local_clock(self):
        record = self.driver.teardown(self.start()["operation_id"])
        for field in ("created_at", "started_at"):
            with self.subTest(field=field):
                self.assertNotIn("2026-12-18", record[field])
        self.assertNotEqual(record["started_at"], LOCAL_NOW)
        self.assertLess(record["created_at"], record["started_at"])
        # The driver's own writes are stamped with its clock, not the provider's.
        self.assertEqual(record["updated_at"], LOCAL_NOW)

    def test_teardown_survives_a_coordinator_restart(self):
        self.start()
        latest = self.driver.stop("op-a1", reason="drain complete")
        calls = list(self.transport.calls)

        restarted = self.make_driver()
        record = restarted.teardown("op-a1")
        self.assertEqual(record["resource_id"], latest["resource_id"])
        self.assertEqual(record["client_token"], latest["client_token"])
        self.assertEqual(record["started_at"], latest["started_at"])
        self.assertEqual(record["stopped_at"], latest["stopped_at"])
        self.assertEqual(self.transport.calls, calls)
        self.assertEqual(record, restarted.inspect("op-a1"))
        self.assertEqual([row["operation_id"] for row in restarted.list_operations()], ["op-a1"])

    def test_unresolved_operation_is_retained_rather_than_reported_stopped(self):
        self.start()
        record = self.driver.teardown("op-a1")
        self.assertEqual(record["state"], driver.State.RUNNING)
        self.assertEqual(record["stopped_at"], "")
        self.assertTrue(record["unresolved"])
        self.assertEqual(self.transport.task_status(record["resource_id"]),
                         driver.Status.RUNNING)


if __name__ == "__main__":
    unittest.main()
