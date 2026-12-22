"""Focused proof for the EC2 fleet adapter behind the AW-3 task-driver seam.

``deploy/aws/driver/ec2_task_driver.py`` presents the deployed OMP EC2 fleet
through the same four-call surface ``deploy/aws/driver/transport.py`` defines
for ECS, so one ``TaskDriver`` drives either provider with no second interface
and no second ledger. This proof drives the **real** ``TaskDriver`` and the real
``Ec2FleetTransport`` — with an injected ``invoker``, so no ``aws`` process, no
account, no credential and no socket is involved — across the arc the seam has
to hold:

- ``run`` starts one job under the job id hashed from the driver's client token,
  and the ledger row carries this adapter's handle, never a committed ARN;
- ``result`` and ``status`` read the job and the host back by that handle;
- ``stop`` stops the host the fleet recognises, and the provider's own terminal
  word is kept as the stop reason instead of being flattened away;
- a repeat start, and a repeat stop, are idempotent replays that reach the
  provider exactly once;
- a refusal the fleet reports, a refusal it never answers, and a read it cannot
  complete are each mapped to the driver's own refusal vocabulary — with a stop
  the provider has not read back left visible instead of reported as clean.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "aws"))

import driver  # noqa: E402  (imported from the deploy tree, not the package)
from driver import ec2_fleet_transport as fleet  # noqa: E402
from driver import ec2_task_driver as adapter  # noqa: E402

INSTANCE_ID = "i-" + "0123456789abcdef0"
OTHER_INSTANCE_ID = "i-" + "fedcba98765432101"
JOB_ID = "0f" * 16
COMMAND_ID = "1a2b3c4d" + "-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
HOST_NAME = "otto-worker-a"
PROMPT = "summarise the failing scenario log"
TASK_DEFINITION = "fleet:omp-job"
# A deliberately wrong local clock: the fleet sends no timestamps at all, so no
# operation time may be invented from here either.
LOCAL_NOW = "2026-12-18T00:00:00Z"

#: The launch overrides a fleet job cannot be submitted without.
BASE_OVERRIDES = {"model": "vendor/model-a", "prompt": PROMPT, "minutes": 30}

#: The only fleet actions the adapter may ever perform: one per shared call.
ADAPTER_ACTIONS = frozenset({"run", "result", "status", "list", "stop"})


def intent(operation_id: str = "op-ec2", **changes) -> driver.LaunchIntent:
    """A valid launch intent for one bounded fleet job."""

    fields = dict(
        operation_id=operation_id,
        attempt_id=f"res-{operation_id}",
        generation=1,
        workspace="workspace:fixture",
        task="task:alpha/A-3",
        run="fixture-run",
        task_definition=TASK_DEFINITION,
        overrides=dict(BASE_OVERRIDES),
    )
    fields.update(changes)
    return driver.LaunchIntent(**fields)


def config(**overrides) -> fleet.Ec2FleetConfig:
    """A fleet endpoint configuration with no value that is not a fixture."""

    values = {"function_arn": "fleet-function", "region": "eu-west-1"}
    values.update(overrides)
    return fleet.Ec2FleetConfig(**values)


class ScriptedFleet:
    """An injected ``invoker`` that answers like the deployed fleet function.

    It is stateful in exactly the ways the fleet is — one host pool and one job
    per ``run`` — so a start, a readback and a stop observe a coherent provider
    rather than a canned reply. ``refusals`` scripts the fleet's own ``error``
    answer for an action and ``failures`` scripts a lost reply.
    """

    def __init__(self, *, host_state: str = "running", job_status: str = "Pending",
                 stop_job_status: str = "Success", command_id: str = COMMAND_ID) -> None:
        self.host = {"name": HOST_NAME, "instance_id": INSTANCE_ID, "state": host_state}
        #: The status ``result`` reports while the host has not been stopped;
        #: ``stop`` moves the job to ``stop_job_status``, as the fleet does.
        self.job_status = job_status
        self.stop_job_status = stop_job_status
        self.stopped = False
        self.command_id = command_id
        self.jobs: dict[str, str] = {}
        #: Every action the adapter performed, in order, by fleet action name.
        self.actions: list[str] = []
        #: Every decoded request body, in order.
        self.payloads: list[dict] = []
        self.refusals: dict[str, dict] = {}
        self.failures: dict[str, Exception] = {}

    def __call__(self, invocation: fleet.Invocation):
        payload = json.loads(invocation.payload)
        action = payload["action"]
        self.actions.append(action)
        self.payloads.append(payload)
        failure = self.failures.get(action) or self.failures.get("*")
        if failure is not None:
            raise failure
        refusal = self.refusals.get(action) or self.refusals.get("*")
        if refusal is not None:
            return {"error": refusal}
        return self._answer(action, payload)

    def _answer(self, action: str, payload: dict):
        if action == "run":
            self.jobs[payload["job_id"]] = self.command_id
            return self._job(payload["job_id"])
        if action == "result":
            return self._job(payload["job_id"])
        if action == "status":
            return {"ok": True, "instance": dict(self.host)}
        if action == "list":
            return {"ok": True, "instances": [dict(self.host)]}
        if action == "stop":
            self.stopped = True
            self.host["state"] = "stopped"
            return {"ok": True, "instance": dict(self.host)}
        raise AssertionError(f"the adapter performed an unexpected fleet action: {action}")

    def _job(self, job_id: str) -> dict:
        """Render one job the way ``run`` and ``result`` report it."""

        return {"ok": True, "job_id": job_id, "command_id": self.jobs[job_id],
                "status": self.stop_job_status if self.stopped else self.job_status}

    def jobs_started(self) -> list[str]:
        """Return the job id of every ``run`` the adapter sent, in order."""

        return [payload["job_id"] for payload in self.payloads if payload["action"] == "run"]


class AdapterCase(unittest.TestCase):
    """The real driver over the real fleet transport and a scripted invoker."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger_path = Path(self.tmp.name) / "operations.json"
        self.fleet = ScriptedFleet()
        # Transient ``Fleet busy`` retries are the transport's own concern (see
        # test_ec2_fleet_transport); here a refusal must reach the driver at once.
        self.transport = fleet.Ec2FleetTransport(
            config(), invoker=self.fleet, retry=fleet.RetryPolicy(max_attempts=1))
        self.adapter = adapter.Ec2TaskDriverTransport(self.transport)
        self.driver = self.make_driver()

    def make_driver(self, **changes) -> driver.TaskDriver:
        options = dict(cluster=INSTANCE_ID, sleep=lambda _seconds: None, now=lambda: LOCAL_NOW)
        options.update(changes)
        return driver.TaskDriver(self.adapter, driver.OperationLedger(self.ledger_path), **options)


class HandleTests(AdapterCase):
    """A client token names one job, and a handle names one job or one host."""

    def test_a_client_token_names_one_job_id_forever(self):
        once = adapter.job_id_for("ot-abc")
        self.assertEqual(once, adapter.job_id_for("ot-abc"))
        self.assertNotEqual(once, adapter.job_id_for("ot-abd"))
        self.assertRegex(once, fleet.JOB_ID_PATTERN)

    def test_a_handle_round_trips_and_refuses_anything_else(self):
        handle = adapter.build_handle(INSTANCE_ID, JOB_ID, COMMAND_ID)
        self.assertEqual(handle, f"otto-ec2/{INSTANCE_ID}/{JOB_ID}/{COMMAND_ID}")
        self.assertEqual(adapter.parse_handle(handle), (INSTANCE_ID, JOB_ID, COMMAND_ID))
        self.assertEqual(adapter.parse_handle(adapter.build_handle(INSTANCE_ID)),
                         (INSTANCE_ID, "", ""))
        for bad in ("", "otto-ec2", f"other/{INSTANCE_ID}//", "otto-ec2/i-1//",
                    f"otto-ec2/{INSTANCE_ID}//extra/more"):
            with self.subTest(bad=bad):
                with self.assertRaises(driver.InvalidIntent):
                    adapter.parse_handle(bad)

    def test_describe_reports_a_handle_it_cannot_read_in_failures(self):
        self.fleet.refusals["result"] = {"code": "gone", "message": "no such job"}
        handle = adapter.build_handle(INSTANCE_ID, JOB_ID, COMMAND_ID)
        reply = self.adapter.describe_tasks(cluster=INSTANCE_ID, tasks=[handle])
        self.assertEqual(reply["tasks"], [])
        self.assertEqual([dict(entry) for entry in reply["failures"]],
                         [{"arn": handle, "reason": "gone", "detail": "no such job"}])

    def test_describe_reports_a_handle_that_is_not_a_fleet_id(self):
        reply = self.adapter.describe_tasks(cluster=INSTANCE_ID, tasks=["not-a-handle"])
        self.assertEqual(reply["tasks"], [])
        self.assertEqual(reply["failures"][0]["reason"], "INVALID")

    def test_describe_reads_a_bare_handle_back_as_the_host(self):
        reply = self.adapter.describe_tasks(cluster=INSTANCE_ID,
                                           tasks=[adapter.build_handle(INSTANCE_ID)])
        self.assertEqual([task["lastStatus"] for task in reply["tasks"]], [driver.Status.RUNNING])
        self.assertEqual(reply["tasks"][0]["startedBy"], "")

    def test_list_tasks_reports_the_cluster_host_and_never_a_job(self):
        self.driver.launch(intent())
        listing = self.driver.list_tasks()
        self.assertEqual([task.resource_id for task in listing["tasks"]],
                         [adapter.build_handle(INSTANCE_ID)])
        self.assertEqual(listing["missing"], [])
        self.assertTrue(listing["complete"])
        # The listing is per cluster, and a job can never be named by one.
        self.assertEqual(self.adapter.list_tasks(cluster=OTHER_INSTANCE_ID)["taskArns"], [])

    def test_a_handle_for_another_host_is_refused_without_calling_the_fleet(self):
        with self.assertRaises(driver.InvalidIntent):
            self.adapter.stop_task(cluster=OTHER_INSTANCE_ID,
                                   task=adapter.build_handle(INSTANCE_ID, JOB_ID, COMMAND_ID),
                                   reason="drain complete")
        self.assertEqual(self.fleet.actions, [])


class StartTests(AdapterCase):
    """Start records the handle, and the ledger row is the identity."""

    def test_start_records_the_handle_and_one_fleet_job(self):
        record = self.driver.launch(intent())
        job_id = adapter.job_id_for(intent().client_token())
        self.assertEqual(self.fleet.actions, ["run"])
        request = self.fleet.payloads[0]
        self.assertEqual(request["instance_id"], INSTANCE_ID)
        self.assertEqual(request["job_id"], job_id)
        self.assertEqual(request["model"], "vendor/model-a")
        self.assertEqual(request["prompt"], PROMPT)
        self.assertEqual(request["minutes"], "30")
        self.assertEqual(request["workspace"], adapter.DEFAULT_WORKSPACE)
        self.assertEqual(request["tools"], adapter.DEFAULT_TOOLS)
        self.assertEqual(record["resource_id"],
                         adapter.build_handle(INSTANCE_ID, job_id, COMMAND_ID))
        self.assertEqual(record["state"], driver.State.LAUNCHED)
        self.assertTrue(record["unresolved"])

    def test_the_recorded_identity_is_a_handle_and_not_an_arn(self):
        record = self.driver.launch(intent())
        self.assertTrue(record["resource_id"].startswith(adapter.HANDLE_PREFIX + "/"))
        self.assertNotIn("arn:", record["resource_id"])
        self.assertEqual(
            adapter.parse_handle(record["resource_id"]),
            (INSTANCE_ID, adapter.job_id_for(intent().client_token()), COMMAND_ID))

    def test_the_ledger_row_survives_a_restarted_driver(self):
        launched = self.driver.launch(intent())
        revived = self.make_driver()
        self.assertEqual(revived.inspect("op-ec2")["resource_id"], launched["resource_id"])
        self.assertEqual(revived.inspect("op-ec2")["client_token"], intent().client_token())

    def test_overrides_the_fleet_cannot_accept_are_refused_before_any_call(self):
        for missing in ("model", "prompt", "minutes"):
            overrides = dict(BASE_OVERRIDES)
            overrides.pop(missing)
            with self.subTest(missing=missing):
                with self.assertRaises(driver.InvalidIntent):
                    self.driver.launch(intent(operation_id=f"op-{missing}", overrides=overrides))
        self.assertEqual(self.fleet.actions, [])

    def test_values_outside_the_fleet_contract_are_refused_before_any_call(self):
        cases = ({"minutes": 5}, {"minutes": 121}, {"minutes": True},
                 {"workspace": "/work"}, {"tools": "git,python"})
        for index, changes in enumerate(cases):
            overrides = {**BASE_OVERRIDES, **changes}
            with self.subTest(changes=changes):
                with self.assertRaises(driver.InvalidIntent):
                    self.driver.launch(intent(operation_id=f"op-case-{index}", overrides=overrides))
        self.assertEqual(self.fleet.actions, [])
        refused = self.driver.inspect("op-case-0")
        self.assertEqual(refused["resource_id"], "")
        self.assertTrue(refused["unresolved"])


class LifecycleTests(AdapterCase):
    """Start, ledger record, describe, stop — over one coherent provider."""

    def test_describe_reads_the_job_back_by_its_own_coordinates(self):
        self.driver.launch(intent())
        self.fleet.job_status = "InProgress"
        record = self.driver.wait_for_status("op-ec2", driver.Status.RUNNING)
        self.assertEqual(record["last_status"], driver.Status.RUNNING)
        self.assertEqual(record["state"], driver.State.RUNNING)
        self.assertEqual(self.fleet.actions, ["run", "result"])
        self.assertEqual(self.fleet.payloads[1]["instance_id"], INSTANCE_ID)
        self.assertEqual(self.fleet.payloads[1]["job_id"],
                         adapter.job_id_for(intent().client_token()))
        self.assertEqual(self.fleet.payloads[1]["command_id"], COMMAND_ID)

    def test_reconcile_adopts_a_terminal_status_the_fleet_sends_without_times(self):
        self.driver.launch(intent())
        self.fleet.job_status = "Failed"
        record = self.driver.reconcile("op-ec2")
        self.assertEqual(record["last_status"], driver.Status.STOPPED)
        self.assertEqual(record["state"], driver.State.STOPPED)
        self.assertEqual(record["stop_reason"], "Failed")
        self.assertEqual(record["stopped_at"], "")
        self.assertFalse(record["unresolved"])
        self.assertEqual(self.fleet.actions.count("run"), 1)

    def test_stop_stops_the_host_and_keeps_the_providers_terminal_word(self):
        self.driver.launch(intent())
        record = self.driver.stop("op-ec2", reason="drain complete")
        self.assertEqual(self.fleet.actions, ["run", "stop", "result"])
        self.assertEqual(self.fleet.payloads[1], {"action": "stop", "instance_id": INSTANCE_ID})
        self.assertEqual(self.fleet.host["state"], "stopped")
        self.assertEqual(record["state"], driver.State.STOPPED)
        self.assertEqual(record["last_status"], driver.Status.STOPPED)
        self.assertEqual(record["stop_reason"], "Success")
        self.assertEqual(record["stopped_at"], "")
        self.assertFalse(record["unresolved"])
        self.assertEqual(record["checkpoint_ref"], "")

    def test_a_full_lifecycle_uses_only_the_documented_fleet_actions(self):
        self.driver.launch(intent())
        self.driver.reconcile("op-ec2")
        self.driver.drain("op-ec2", checkpoint_ref="ckpt-1")
        self.driver.stop("op-ec2", reason="drain complete")
        record = self.driver.teardown("op-ec2")
        self.assertEqual(record["checkpoint_ref"], "ckpt-1")
        self.assertLessEqual(set(self.fleet.actions), ADAPTER_ACTIONS)
        # One call per shared operation: the launch, the two readbacks and the
        # host stop. ``drain`` and ``teardown`` are ledger writes, not calls.
        self.assertEqual(self.fleet.actions, ["run", "result", "stop", "result"])
        for action in ("launch", "terminate", "messages", "outputs", "ready"):
            self.assertNotIn(action, self.fleet.actions)

    def test_the_adapter_is_the_four_call_transport_seam(self):
        self.assertIsInstance(self.adapter, driver.EcsTransport)
        self.assertTrue(issubclass(adapter.Ec2TaskDriverTransport, object))
        for name in ("run_task", "describe_tasks", "list_tasks", "stop_task"):
            self.assertTrue(callable(getattr(self.adapter, name)))
        for name in driver.ALLOWED_CALLS:
            self.assertFalse(hasattr(self.transport, name))


class ReplayTests(AdapterCase):
    """One operation identity reaches the provider once."""

    def test_a_repeat_start_replays_one_job_without_a_second_call(self):
        first = self.driver.launch(intent())
        replay = self.driver.launch(intent())
        self.assertEqual(replay["resource_id"], first["resource_id"])
        self.assertEqual(self.fleet.actions, ["run"])
        self.assertEqual(len(self.fleet.jobs), 1)

    def test_a_restarted_driver_replays_the_recorded_job_without_a_second_call(self):
        launched = self.driver.launch(intent())
        replay = self.make_driver().launch(intent())
        self.assertEqual(replay["resource_id"], launched["resource_id"])
        self.assertEqual(replay["client_token"], intent().client_token())
        self.assertEqual(self.fleet.actions, ["run"])

    def test_a_repeat_stop_reads_the_provider_once(self):
        self.driver.launch(intent())
        first = self.driver.stop("op-ec2", reason="drain complete")
        replay = self.driver.stop("op-ec2", reason="drain complete")
        self.assertEqual(first["state"], driver.State.STOPPED)
        self.assertEqual(replay["state"], driver.State.STOPPED)
        self.assertEqual(self.fleet.actions.count("stop"), 1)

    def test_a_stop_the_provider_has_not_read_back_is_not_reported_as_clean(self):
        self.fleet.stop_job_status = "Cancelling"
        self.driver.launch(intent())
        record = self.driver.stop("op-ec2", reason="drain complete")
        self.assertEqual(record["state"], driver.State.STOPPING)
        self.assertEqual(record["last_status"], driver.Status.STOPPING)
        self.assertTrue(record["unresolved"])


class FailureMappingTests(AdapterCase):
    """Every fleet refusal lands in the driver's own refusal vocabulary."""

    def test_a_definite_refusal_becomes_a_launch_failure_the_operation_can_retry(self):
        self.fleet.refusals["run"] = {"code": "busy", "message": "no free host"}
        with self.assertRaises(driver.LaunchFailed) as caught:
            self.driver.launch(intent())
        self.assertIn("busy: no free host", str(caught.exception))
        refused = self.driver.inspect("op-ec2")
        self.assertEqual(refused["state"], driver.State.REFUSED)
        self.assertEqual([dict(entry) for entry in refused["failures"]],
                         [{"reason": "busy", "detail": "no free host"}])
        self.assertEqual(refused["resource_id"], "")
        # A refusal created nothing, so the same operation may still be launched.
        self.fleet.refusals.clear()
        self.assertEqual(self.driver.launch(intent())["state"], driver.State.LAUNCHED)

    def test_a_lost_run_reply_stays_unresolved_and_replays_the_same_job_id(self):
        self.fleet.failures["run"] = fleet.InvocationError("the aws process died")
        with self.assertRaises(driver.OutcomeUnknown) as caught:
            self.driver.launch(intent())
        self.assertIn("lost RunTask reply", str(caught.exception))
        unknown = self.driver.inspect("op-ec2")
        self.assertEqual(unknown["state"], driver.State.UNKNOWN)
        self.assertEqual(unknown["resource_id"], "")
        self.assertTrue(unknown["unresolved"])
        # The listing reports a host, which can never name the job: the driver
        # stops nothing it cannot name.
        self.assertIn("list", self.fleet.actions)
        self.assertNotIn("stop", self.fleet.actions)
        # The retry re-sends the identical job id instead of starting a second.
        self.fleet.failures.clear()
        recovered = self.driver.launch(intent())
        self.assertEqual(recovered["state"], driver.State.LAUNCHED)
        self.assertEqual(self.fleet.jobs_started(),
                         [adapter.job_id_for(intent().client_token())] * 2)
        self.assertEqual(len(self.fleet.jobs), 1)

    def test_a_lost_stop_reply_leaves_the_outcome_visible(self):
        self.driver.launch(intent())
        self.fleet.failures["stop"] = fleet.InvocationError("reply lost")
        with self.assertRaises(driver.TransportError):
            self.driver.stop("op-ec2", reason="drain complete")
        record = self.driver.inspect("op-ec2")
        self.assertEqual(record["state"], driver.State.STOPPING)
        self.assertIn("lost StopTask reply", record["failure_reason"])
        self.assertTrue(record["unresolved"])

    def test_a_refused_stop_is_a_provider_error_and_never_a_recorded_stop(self):
        self.driver.launch(intent())
        self.fleet.refusals["stop"] = {"code": "busy", "message": "no free host"}
        with self.assertRaises(driver.ProviderError) as caught:
            self.driver.stop("op-ec2", reason="drain complete")
        self.assertEqual(caught.exception.provider_code, "busy")
        record = self.driver.inspect("op-ec2")
        self.assertEqual(record["state"], driver.State.STOPPING)
        self.assertTrue(record["unresolved"])
        self.assertEqual(self.fleet.host["state"], "running")


if __name__ == "__main__":
    unittest.main()
