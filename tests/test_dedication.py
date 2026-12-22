"""C8-3 focused proof: one lane's logical dedication over disposable cattle.

The module is ``otto/dedication.py``. It binds the logical triple
``(workspace_id, project_id, lane_id)`` to exactly one fenced lease and resolves
that lease to exactly one host through AW-3's own four-call transport
(``deploy/aws/driver/``). What is asserted here, in the order the contract names
it:

* a lane's identity is the logical triple and never a host id — a record
  carrying a host id, a process identity or a filesystem identity is refused,
  not read;
* the lease is fenced by a monotonic generation and bounded by a TTL: a live
  holder is never dislodged, a lapsed one is taken over at the next generation,
  and a superseded holder never acts;
* the host is read back through AW-3's four calls, and nothing else: the *real*
  ``Ec2TaskDriverTransport`` passes :func:`assert_single_transport`, a transport
  offering a fifth call is refused as a second launcher, and a lane resolves to
  exactly one host — never zero, never a silent pick among several;
* the reconciler and the fuse are declared hooks owned by ``fleet-operations``
  (AW-4), not forked copies: asking for an unimplemented one refuses.

No AWS call is made and no credential is read: the transport is injected.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from otto.dedication import (
    AW3_CALLS,
    AW4_HOOKS,
    DEFAULT_TTL_SECONDS,
    DEDICATION_FIELDS,
    SCHEMA,
    Dedication,
    DedicationRefused,
    DedicationStore,
    DeclaredHooks,
    HookContext,
    LaneIdentity,
    assert_single_transport,
    resolve_dedicated_host,
)

ROOT = Path(__file__).resolve().parents[1]
INSTANCE_ID = "i-" + "0123456789abcdef0"
OTHER_INSTANCE_ID = "i-" + "fedcba98765432101"
LANE = LaneIdentity("workspace:otto", "live-improvement-loop", "lane:c8")
HOLDER = "session:holder-one"
OPERATION = "op-0001"


def store_for(tmp: str) -> DedicationStore:
    return DedicationStore(Path(tmp) / "dedication.json")


class IdentityTests(unittest.TestCase):
    """The identity is the logical triple, and nothing about a machine."""

    def test_key_is_the_workspace_qualified_triple(self):
        self.assertEqual(LANE.key, "workspace:otto/live-improvement-loop/lane:c8")
        self.assertEqual(LANE.to_dict(), {
            "workspace_id": "workspace:otto",
            "project_id": "live-improvement-loop",
            "lane_id": "lane:c8",
        })

    def test_a_blank_or_ambiguous_part_is_refused(self):
        for field_name in ("workspace_id", "project_id", "lane_id"):
            for bad in ("", "   ", "a/b", "a b"):
                fields = dict(workspace_id="w", project_id="p", lane_id="l")
                fields[field_name] = bad
                with self.subTest(field=field_name, value=bad):
                    with self.assertRaises(DedicationRefused):
                        LaneIdentity(**fields)


class FenceTests(unittest.TestCase):
    """The lease is fenced by generation and bounded by TTL."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = store_for(self.tmp.name)

    def test_a_first_join_is_generation_one_and_names_no_host(self):
        lease = self.store.acquire(LANE, holder=HOLDER, operation_id=OPERATION, now=1000.0)
        self.assertEqual(lease.generation, 1)
        self.assertEqual(lease.key, LANE.key)
        self.assertEqual(set(lease.to_dict()), set(DEDICATION_FIELDS))
        self.assertNotIn("instance_id", lease.to_dict())
        self.assertTrue(lease.live(1000.0 + DEFAULT_TTL_SECONDS - 1))

    def test_the_same_holder_renews_at_its_own_generation(self):
        first = self.store.acquire(LANE, holder=HOLDER, operation_id=OPERATION, now=1000.0)
        again = self.store.acquire(LANE, holder=HOLDER, operation_id=OPERATION, now=1200.0)
        self.assertEqual(again.generation, first.generation)
        self.assertEqual(self.store.authorise(again, now=1200.0).holder, HOLDER)

    def test_a_live_holder_is_never_dislodged(self):
        self.store.acquire(LANE, holder=HOLDER, operation_id=OPERATION, now=1000.0)
        with self.assertRaises(DedicationRefused) as caught:
            self.store.acquire(LANE, holder="session:holder-two", operation_id="op-0002",
                               now=1000.0 + 1)
        self.assertIn("live holder", str(caught.exception))

    def test_a_lapsed_holder_is_taken_over_at_the_next_generation(self):
        first = self.store.acquire(LANE, holder=HOLDER, operation_id=OPERATION, now=1000.0)
        second = self.store.acquire(LANE, holder="session:holder-two", operation_id="op-0002",
                                    now=first.expires_at + 1)
        self.assertEqual(second.generation, first.generation + 1)
        self.assertEqual(second.predecessor, HOLDER)

    def test_a_superseded_holder_never_acts(self):
        first = self.store.acquire(LANE, holder=HOLDER, operation_id=OPERATION, now=1000.0)
        self.store.acquire(LANE, holder="session:holder-two", operation_id="op-0002",
                           now=first.expires_at + 1)
        with self.assertRaises(DedicationRefused) as caught:
            self.store.authorise(first, now=first.expires_at + 2)
        self.assertIn("superseded", str(caught.exception))

    def test_an_expired_holder_never_acts(self):
        lease = self.store.acquire(LANE, holder=HOLDER, operation_id=OPERATION, now=1000.0)
        with self.assertRaises(DedicationRefused) as caught:
            self.store.authorise(lease, now=lease.expires_at + 1)
        self.assertIn("expired", str(caught.exception))

    def test_a_store_names_exactly_one_lane(self):
        self.store.acquire(LANE, holder=HOLDER, operation_id=OPERATION, now=1000.0)
        other = LaneIdentity("workspace:otto", "live-improvement-loop", "lane:c7")
        with self.assertRaises(DedicationRefused) as caught:
            self.store.acquire(other, holder="session:holder-two", operation_id="op-0002",
                               now=2000.0)
        self.assertIn("exactly one lane", str(caught.exception))

    def test_release_frees_the_lane_for_the_next_holder(self):
        lease = self.store.acquire(LANE, holder=HOLDER, operation_id=OPERATION, now=1000.0)
        self.store.release(lease, now=1001.0)
        next_holder = self.store.acquire(LANE, holder="session:holder-two", operation_id="op-0002",
                                         now=1002.0)
        self.assertEqual(next_holder.generation, lease.generation + 1)


class RecordFenceTests(unittest.TestCase):
    """A record is read only when it is exactly the fenced field set."""

    def test_a_record_naming_a_host_or_a_process_is_refused(self):
        for bad in ("instance_id", "host", "pid", "st_dev"):
            with self.subTest(field=bad):
                payload = {name: 1 for name in DEDICATION_FIELDS}
                payload[bad] = "i-0123456789abcdef0"
                with self.assertRaises(DedicationRefused) as caught:
                    Dedication.from_dict(payload)
                self.assertIn("does not", str(caught.exception))

    def test_a_record_missing_a_required_field_is_refused(self):
        payload = {name: 1 for name in DEDICATION_FIELDS if name != "holder"}
        with self.assertRaises(DedicationRefused) as caught:
            Dedication.from_dict(payload)
        self.assertIn("holder", str(caught.exception))

    def test_a_foreign_schema_is_refused(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "dedication.json"
        path.write_text(json.dumps({"schema": SCHEMA + 1, "dedication": {}}), encoding="utf-8")
        with self.assertRaises(DedicationRefused) as caught:
            DedicationStore(path).read()
        self.assertIn("schema", str(caught.exception))


def load_aw3():
    """Load AW-3's adapter from the deploy tree, exactly as its own tests do."""

    aws_root = ROOT / "deploy" / "aws"
    if str(aws_root) not in sys.path:
        sys.path.insert(0, str(aws_root))
    import driver  # noqa: F401  (imported from the deploy tree, not the package)
    from driver import ec2_fleet_transport as fleet
    from driver import ec2_task_driver as adapter
    return fleet, adapter


class ScriptedFleet:
    """An injected ``invoker`` that answers the fleet's ``list`` with hosts."""

    def __init__(self, instances):
        self.instances = list(instances)

    def __call__(self, invocation):
        if json.loads(invocation.payload)["action"] == "list":
            return {"ok": True, "instances": list(self.instances)}
        raise AssertionError("a dedication may only list the fleet")


class TransportTests(unittest.TestCase):
    """One host, through AW-3's four calls, and no second launcher."""

    def real_adapter(self, instances):
        fleet, adapter = load_aw3()
        config = fleet.Ec2FleetConfig(function_arn="fleet-function", region="eu-west-1")
        return adapter.Ec2TaskDriverTransport(fleet.Ec2FleetTransport(
            config, invoker=ScriptedFleet(instances)))

    def test_the_real_aw3_adapter_passes_the_single_transport_gate(self):
        adapter = self.real_adapter([{"name": "worker", "instance_id": INSTANCE_ID,
                                      "state": "running"}])
        assert_single_transport(adapter)
        self.assertEqual(AW3_CALLS, ("run_task", "describe_tasks", "list_tasks", "stop_task"))

    def test_the_real_aw3_adapter_resolves_to_its_one_host(self):
        adapter = self.real_adapter([{"name": "worker", "instance_id": INSTANCE_ID,
                                      "state": "running"}])
        self.assertEqual(resolve_dedicated_host(adapter, cluster=INSTANCE_ID), INSTANCE_ID)

    def test_a_second_launcher_path_is_refused(self):
        class SecondLauncher:
            def run_task(self, **kwargs): ...
            def describe_tasks(self, **kwargs): ...
            def list_tasks(self, **kwargs): ...
            def stop_task(self, **kwargs): ...
            def launch(self, **kwargs): ...

        with self.assertRaises(DedicationRefused) as caught:
            assert_single_transport(SecondLauncher())
        self.assertIn("second launcher", str(caught.exception))

    def test_a_transport_missing_a_call_is_refused(self):
        class Partial:
            def run_task(self, **kwargs): ...

        with self.assertRaises(DedicationRefused) as caught:
            assert_single_transport(Partial())
        self.assertIn("describe_tasks", str(caught.exception))

    def test_a_lane_with_no_host_is_refused(self):
        with self.assertRaises(DedicationRefused) as caught:
            resolve_dedicated_host(self.real_adapter([]), cluster=INSTANCE_ID)
        self.assertIn("no host", str(caught.exception))

    def test_a_lane_with_two_hosts_is_refused(self):
        # AW-3's own adapter scopes a listing to the cluster host, so this guard
        # is proved against a compliant transport that reports more than one.
        class TwoHosts:
            def run_task(self, **kwargs): ...

            def describe_tasks(self, **kwargs): ...

            def list_tasks(self, **kwargs):
                return {"taskArns": [f"otto-ec2/{INSTANCE_ID}//",
                                     f"otto-ec2/{OTHER_INSTANCE_ID}//"]}

            def stop_task(self, **kwargs): ...

        with self.assertRaises(DedicationRefused) as caught:
            resolve_dedicated_host(TwoHosts(), cluster=INSTANCE_ID)
        self.assertIn("exactly one", str(caught.exception))


class DeclaredHookTests(unittest.TestCase):
    """The reconciler and the fuse are declared for fleet-operations (AW-4)."""

    def context(self) -> HookContext:
        return HookContext(workspace_id="workspace:otto", project_id="live-improvement-loop",
                           lane_id="lane:c8", holder=HOLDER, operation_id=OPERATION, generation=1)

    def test_the_two_aw4_contracts_are_named_and_owned(self):
        self.assertEqual(set(AW4_HOOKS), {"reconciler", "fuse"})
        self.assertEqual(DeclaredHooks().names(), ("reconciler", "fuse"))
        self.assertIn("fleet-operations", DeclaredHooks().owner("fuse"))

    def test_an_unimplemented_hook_refuses_rather_than_succeeding_silently(self):
        with self.assertRaises(DedicationRefused) as caught:
            DeclaredHooks().call("reconciler", self.context())
        self.assertIn("never implements it", str(caught.exception))

    def test_only_the_declared_hooks_are_called(self):
        seen = {}

        def reconciler(context):
            seen["reconciler"] = context.to_dict()
            return {"reconciled": True}

        hooks = DeclaredHooks(reconciler=reconciler)
        self.assertEqual(hooks.declared(), ("reconciler",))
        self.assertEqual(hooks.call_declared(self.context()),
                         {"reconciler": {"reconciled": True}})
        self.assertEqual(seen["reconciler"]["holder"], HOLDER)

    def test_an_unknown_hook_is_refused(self):
        with self.assertRaises(DedicationRefused):
            DeclaredHooks().owner("scheduler")


class SourceTests(unittest.TestCase):
    """The module adds no launcher of its own, and imports no cloud SDK."""

    def test_the_module_carries_no_second_launcher(self):
        source = (ROOT / "otto" / "dedication.py").read_text(encoding="utf-8")
        for forbidden in ("boto3", "botocore", "import subprocess", "import os.system"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, source)

    def test_the_declared_transport_calls_are_aw3s_four_and_only_four(self):
        source = (ROOT / "deploy" / "aws" / "driver" / "transport.py").read_text(encoding="utf-8")
        self.assertIn("ALLOWED_CALLS", source)
        self.assertEqual(len(AW3_CALLS), 4)


if __name__ == "__main__":
    unittest.main()
