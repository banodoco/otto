"""MQ live cutover: the quota-aware fleet function, its transport and the EC2 provider adapter.

No test reaches AWS. The fleet function (``deploy/aws/controller/fleet_quota_index.py``) is run
as written against in-memory EC2, S3 and DynamoDB fakes. The transport is driven through the
function's own handler, and the adapter through the transport, so a mismatch between any two of
them fails here. The writer, guard and recovery coordinator are the real ones.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from deploy.aws.driver import ec2_fleet_transport as fleet  # noqa: E402
from otto.core.machine_quotas import (  # noqa: E402
    ControlledClock,
    CostBounds,
    DemandKey,
    InventoryReading,
    LaunchRejected,
    LostReply,
    MachineAsk,
    QuotaError,
    ScopePath,
)
from otto.hosts.ec2_quota_provider import Ec2MachineProvider  # noqa: E402
from otto.hosts.fleet_quota_writer import (  # noqa: E402
    FleetQuotaRefused,
    FleetQuotaStore,
    FleetQuotaWriter,
    FleetRequest,
    ProtectedFleetConfig,
    StorageReading,
    WriterIdentity,
)
from otto.hosts.quota_recovery import (  # noqa: E402
    HostMutationGuard,
    QuotaRecoveryCoordinator,
    RecoveryBook,
)
from otto.hosts.worker_checkpoint import CheckpointStore  # noqa: E402
from otto.hosts.worker_drain import DrainCoordinator, DrainStore  # noqa: E402
from otto.hosts.worker_limits import LimitRequest  # noqa: E402
from otto.hosts.worker_recovery import RecoveryLedger  # noqa: E402
from otto.hosts.worker_retirement import RetirementStore  # noqa: E402

LAMBDA_SOURCE = ROOT / "deploy" / "aws" / "controller" / "fleet_quota_index.py"
DEPLOYER = ROOT / "deploy" / "aws" / "controller" / "deploy_fleet_lambda.py"
BASELINE = ROOT / "deploy" / "aws" / "fleet-baseline" / "controller" / "index.py"

TOKEN = hashlib.sha256(b"one demand").hexdigest()
OTHER_TOKEN = hashlib.sha256(b"another demand").hexdigest()
NAME = "q-" + hashlib.sha256(TOKEN.encode()).hexdigest()[:32]


# --------------------------------------------------------------------------- #
# AWS fakes
# --------------------------------------------------------------------------- #

class ClientError(Exception):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.response = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status, "RetryAttempts": 0}}


class BotoCoreError(Exception):
    pass


class FakeConfig:
    def __init__(self, **options):
        self.options = options

    def merge(self, other):
        return self


class FakeEc2:
    """Just enough EC2: idempotent RunInstances on ClientToken, tag filters, volumes and a purge."""

    def __init__(self):
        self.instances, self.volumes, self.run_calls = {}, {}, []
        self.terminate_calls, self.stop_calls = [], []
        self.delete_on_termination = True
        self.volumes_denied = False
        self.initial_state = "running"
        self._serial = 0

    # ----- the calls the function makes
    def run_instances(self, **request):
        self.run_calls.append(request)
        for inst in self.instances.values():
            if inst["ClientToken"] == request["ClientToken"]:
                return {"Instances": [copy.deepcopy(inst)]}
        self._serial += 1
        iid, vid = f"i-{self._serial:017x}", f"vol-{self._serial:017x}"
        tags = {"aws:ec2launchtemplate:id": request["LaunchTemplate"]["LaunchTemplateId"],
                "aws:ec2launchtemplate:version": "1"}
        for spec in request.get("TagSpecifications", []):
            tags.update({t["Key"]: t["Value"] for t in spec["Tags"]})
        self.volumes[vid] = {"Size": 50}
        self.instances[iid] = {
            "InstanceId": iid, "InstanceType": request["InstanceType"], "ClientToken": request["ClientToken"],
            "State": {"Name": self.initial_state}, "Tags": [{"Key": k, "Value": v} for k, v in tags.items()],
            "BlockDeviceMappings": [{"DeviceName": "/dev/sda1", "Ebs": {
                "VolumeId": vid, "DeleteOnTermination": self.delete_on_termination}}]}
        return {"Instances": [copy.deepcopy(self.instances[iid])]}

    def get_paginator(self, name):
        assert name == "describe_instances"
        return self

    def paginate(self, Filters):
        found = [copy.deepcopy(i) for i in self.instances.values() if self._matches(i, Filters)]
        yield {"Reservations": [{"Instances": found}] if found else []}

    @staticmethod
    def _matches(inst, filters):
        tags = {t["Key"]: t["Value"] for t in inst["Tags"]}
        return all(tags.get(f["Name"].removeprefix("tag:")) in f["Values"] for f in filters)

    def describe_instances(self, InstanceIds):
        found = [copy.deepcopy(self.instances[i]) for i in InstanceIds if i in self.instances]
        if not found:
            raise ClientError("InvalidInstanceID.NotFound")
        return {"Reservations": [{"Instances": found}]}

    def describe_volumes(self, VolumeIds):
        if self.volumes_denied:
            raise ClientError("UnauthorizedOperation", 403)
        if VolumeIds[0] not in self.volumes:
            raise ClientError("InvalidVolume.NotFound")
        return {"Volumes": [dict(VolumeId=VolumeIds[0], **self.volumes[VolumeIds[0]])]}

    def stop_instances(self, InstanceIds):
        self.stop_calls.append(InstanceIds)
        self.instances[InstanceIds[0]]["State"]["Name"] = "stopped"
        return {"StoppingInstances": [{"CurrentState": {"Name": "stopping"}}]}

    def start_instances(self, InstanceIds):
        self.instances[InstanceIds[0]]["State"]["Name"] = "running"
        return {"StartingInstances": [{"CurrentState": {"Name": "pending"}}]}

    def terminate_instances(self, InstanceIds):
        self.terminate_calls.append(InstanceIds)
        self.instances[InstanceIds[0]]["State"]["Name"] = "shutting-down"
        return {"TerminatingInstances": [{"CurrentState": {"Name": "shutting-down"}}]}

    # ----- what happens on EC2's own clock
    def finish_termination(self, iid):
        inst = self.instances[iid]
        inst["State"]["Name"] = "terminated"
        for mapping in inst["BlockDeviceMappings"]:
            if mapping["Ebs"]["DeleteOnTermination"]:
                self.volumes.pop(mapping["Ebs"]["VolumeId"], None)
        inst["BlockDeviceMappings"] = []

    def purge(self, iid):
        del self.instances[iid]


class FakeS3:
    def __init__(self):
        self.objects, self.puts, self.deny_put = {}, [], False

    def get_object(self, Bucket, Key, **options):
        if Key not in self.objects:
            raise ClientError("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket, Key, Body, **options):
        if self.deny_put:
            raise ClientError("AccessDenied", 403)
        self.puts.append(Key)
        self.objects[Key] = Body

    def list_objects_v2(self, Bucket, Prefix, **options):
        return {"Contents": [{"Key": key, "Size": len(value)} for key, value in self.objects.items()
                             if key.startswith(Prefix)]}


class FakeTable:
    def __init__(self):
        self.items = {}

    def get_item(self, Key, ConsistentRead=False):
        item = self.items.get(Key["key"])
        return {"Item": copy.deepcopy(item)} if item is not None else {}

    def put_item(self, Item, **options):
        self.items[Item["key"]] = copy.deepcopy(Item)

    def delete_item(self, Key):
        self.items.pop(Key["key"], None)


class FleetFunction:
    """The fleet function loaded from source with the fakes behind it."""

    def __init__(self, source=LAMBDA_SOURCE):
        self.ec2, self.s3, self.table = FakeEc2(), FakeS3(), FakeTable()
        clients = {"ec2": self.ec2, "s3": self.s3, "ssm": mock.MagicMock()}
        boto3 = types.SimpleNamespace(
            client=lambda service, config=None: clients[service],
            resource=lambda service, config=None: types.SimpleNamespace(Table=lambda name: self.table))
        botocore = types.ModuleType("botocore")
        config = types.ModuleType("botocore.config")
        config.Config = FakeConfig
        exceptions = types.ModuleType("botocore.exceptions")
        exceptions.ClientError, exceptions.BotoCoreError = ClientError, BotoCoreError
        modules = {"boto3": boto3, "botocore": botocore, "botocore.config": config, "botocore.exceptions": exceptions}
        env = {"TEMPLATE": "lt-test", "DOCUMENT": "doc1", "DOCUMENT_V2": "doc2", "BUCKET": "bucket", "TABLE": "table"}
        spec = importlib.util.spec_from_file_location(f"fleet_function_{id(self)}", source)
        self.module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, modules), mock.patch.dict(os.environ, env):
            spec.loader.exec_module(self.module)

    def __call__(self, **event):
        return self.module.handler(event, None)

    def invoke(self, invocation):
        """The ``invoker`` of an :class:`Ec2FleetTransport`: the payload goes straight to the handler."""

        return self.module.handler(json.loads(invocation.payload), None)

    def transport(self):
        return fleet.Ec2FleetTransport(
            fleet.Ec2FleetConfig(function_arn="fleet-function", region="us-east-1"), invoker=self.invoke,
            retry=fleet.RetryPolicy(max_attempts=1, base_delay=0, max_delay=0, jitter=0))

    def history(self, key):
        return json.loads(self.s3.objects[key])

    def terminate_fully(self, iid):
        self.ec2.finish_termination(iid)
        self.ec2.purge(iid)


def history_key(kind, name):
    return f"quota-history/{kind}/{name}.json"


def token_key(token):
    return history_key("tokens", hashlib.sha256(token.encode()).hexdigest())


# --------------------------------------------------------------------------- #
# The fleet function
# --------------------------------------------------------------------------- #

class FleetFunctionTests(unittest.TestCase):
    def setUp(self):
        self.fn = FleetFunction()

    def launch(self, token=TOKEN, name=NAME, kind="t3.medium", **extra):
        return self.fn(action="launch", name=name, instance_type=kind, client_token=token, **extra)

    def test_a_launch_without_a_token_is_the_request_the_live_function_makes(self):
        reply = self.fn(action="launch", name="plain", instance_type="t3.small", owner="lead")
        (call,) = self.fn.ec2.run_calls
        self.assertEqual(call["TagSpecifications"], [{"ResourceType": "instance", "Tags": [
            {"Key": "Name", "Value": "plain"}, {"Key": "OmpFleet", "Value": "astrid"}]}])
        self.assertRegex(call["ClientToken"], r"\A[0-9a-f]{32}\Z")
        self.assertEqual(set(reply), {"ok", "instance"})
        self.assertEqual(set(reply["instance"]), {"name", "instance_id", "instance_type", "state", "owner", "lease_until"})
        self.assertEqual(self.fn.s3.puts, [])
        self.assertTrue(self.fn(action="launch", name="plain", instance_type="t3.small")["existing"])
        self.assertEqual(len(self.fn.ec2.run_calls), 1)
        self.assertEqual(self.fn(action="list")["instances"], [reply["instance"]])

    def test_a_token_buys_one_machine_however_often_the_launch_is_replayed(self):
        first = self.launch(allocation_id="alloc-1", writer_generation=3)
        self.assertTrue(first["ok"], first)
        instance = first["instance"]
        self.assertEqual((instance["client_token"], instance["allocation_id"], instance["writer_generation"],
                          instance["storage_gib"]), (TOKEN, "alloc-1", 3, 50))
        (call,) = self.fn.ec2.run_calls
        self.assertEqual(call["ClientToken"], TOKEN)
        tags = {t["Key"]: t["Value"] for t in call["TagSpecifications"][0]["Tags"]}
        self.assertEqual(tags, {"Name": NAME, "OmpFleet": "astrid", "OttoQuotaToken": TOKEN,
                                "OttoAllocationId": "alloc-1", "OttoWriterGeneration": "3"})

        replay = self.launch()
        self.assertEqual((replay["reused"], replay["instance"]), (True, {k: v for k, v in instance.items() if k != "lease_until"}))
        self.assertEqual(self.fn.ec2.run_calls[1:], [])
        # The function's own registry is lost: EC2 and the history still name the one machine.
        self.fn.table.items.clear()
        again = self.launch()
        self.assertEqual((again["reused"], again["instance"]["instance_id"]), (True, instance["instance_id"]))
        self.assertEqual(len(self.fn.ec2.run_calls), 1)

        iid = instance["instance_id"]
        record = self.fn.history(token_key(TOKEN))
        self.assertEqual(self.fn.history(history_key("hosts", iid)), record)
        for field in ("instance_id", "client_token", "name", "size", "allocation_id", "writer_generation", "state",
                      "storage_gib", "created_at", "updated_at"):
            self.assertIn(field, record)
        self.assertEqual((record["size"], record["storage_gib"], record["storage_verified"]), ("t3.medium", 50, True))

    def test_a_replay_with_a_different_request_is_refused_and_buys_nothing(self):
        self.launch()
        self.assertFalse(self.launch(kind="t3.large")["ok"])
        self.assertFalse(self.launch(name="another-name")["ok"])
        self.assertFalse(self.launch(token=OTHER_TOKEN)["ok"])      # the name belongs to the first token
        self.assertEqual(len(self.fn.ec2.run_calls), 1)

    def test_a_host_is_found_by_token_while_running_and_after_ec2_forgets_it(self):
        self.assertEqual(self.fn(action="describe_by_token", client_token=TOKEN), {"ok": True, "found": False})
        iid = self.launch(allocation_id="alloc-1")["instance"]["instance_id"]
        running = self.fn(action="describe_by_token", client_token=TOKEN)["instance"]
        self.assertEqual((running["instance_id"], running["state"], running["storage_gib"], running["allocation_id"]),
                         (iid, "running", 50, "alloc-1"))

        done = self.fn(action="terminate", instance_id=iid, confirm=iid)["instance"]
        self.assertEqual(done["state"], "shutting-down")
        shutting = self.fn(action="describe_by_token", client_token=TOKEN)["instance"]
        self.assertEqual(shutting["state"], "shutting-down")        # not terminated until EC2 says so
        self.fn.ec2.finish_termination(iid)
        self.fn.ec2.purge(iid)
        self.fn.table.items.clear()

        gone = self.fn(action="describe_by_token", client_token=TOKEN)["instance"]
        self.assertEqual((gone["instance_id"], gone["state"], gone["storage_gib"], gone["client_token"]),
                         (iid, "terminated", 0, TOKEN))
        # The token still answers a launch, and the machine is not bought again or terminated again.
        again = self.launch()
        self.assertEqual((again["reused"], again["instance"]["state"]), (True, "terminated"))
        replay = self.fn(action="terminate", instance_id=iid, confirm=iid)
        self.assertEqual((replay["ok"], replay["instance"]["state"]), (True, "terminated"))
        self.assertEqual((len(self.fn.ec2.run_calls), len(self.fn.ec2.terminate_calls)), (1, 1))

    def test_a_host_is_found_by_its_tag_when_the_history_is_missing(self):
        iid = self.launch()["instance"]["instance_id"]
        self.fn.s3.objects.clear()
        found = self.fn(action="describe_by_token", client_token=TOKEN)["instance"]
        self.assertEqual((found["instance_id"], found["name"]), (iid, NAME))
        self.assertEqual(self.launch()["reused"], True)             # and the launch mends the history
        self.assertIn(token_key(TOKEN), self.fn.s3.objects)

    def test_stop_start_and_terminate_keep_the_history_current(self):
        iid = self.launch()["instance"]["instance_id"]
        host_key = history_key("hosts", iid)
        self.fn(action="stop", instance_id=iid)
        self.assertEqual(self.fn.history(host_key)["state"], "stopping")
        self.fn.ec2.instances[iid]["State"]["Name"] = "stopped"
        self.fn(action="start", instance_id=iid)
        self.assertEqual(self.fn.history(host_key)["state"], "pending")
        self.fn(action="terminate", instance_id=iid, confirm=iid)
        record = self.fn.history(host_key)
        self.assertEqual((record["state"], record["retained_storage_gib"]), ("shutting-down", 0))
        self.assertIsInstance(record["terminated_at"], int)
        self.assertEqual(self.fn.history(token_key(TOKEN)), record)

    def test_a_host_the_history_cannot_record_is_never_terminated(self):
        iid = self.launch()["instance"]["instance_id"]
        self.fn.s3.deny_put = True
        reply = self.fn(action="terminate", instance_id=iid, confirm=iid)
        self.assertEqual(reply, {"ok": False, "error": "AccessDenied"})
        self.assertEqual(self.fn.ec2.terminate_calls, [])

    def test_no_history_store_means_no_machine(self):
        self.fn.s3.deny_put = True
        reply = self.launch()
        self.assertEqual(reply, {"ok": False, "error": "AccessDenied"})
        self.assertEqual(self.fn.ec2.run_calls, [])
        self.assertEqual(self.fn(action="list")["instances"], [])

    def test_a_launch_without_history_after_the_purchase_is_settled_by_replay(self):
        real_put = self.fn.s3.put_object
        calls = []

        def fail_after_purchase(**request):
            calls.append(request["Key"])
            if len(calls) > 1:      # the first write is the pre-purchase record
                raise ClientError("AccessDenied", 403)
            return real_put(**request)

        self.fn.s3.put_object = fail_after_purchase
        self.assertFalse(self.launch()["ok"])
        self.assertEqual(len(self.fn.ec2.run_calls), 1)
        self.fn.s3.put_object = real_put
        replay = self.launch()
        self.assertEqual((replay["ok"], replay["reused"]), (True, True))
        self.assertEqual(len(self.fn.ec2.run_calls), 1)
        self.assertEqual(self.fn.history(token_key(TOKEN))["instance_id"], replay["instance"]["instance_id"])

    def test_reconcile_storage_reports_what_is_attached_and_what_is_released(self):
        iid = self.launch()["instance"]["instance_id"]
        self.assertEqual(self.fn(action="reconcile_storage", instance_id=iid), {
            "ok": True, "instance_id": iid, "state": "running", "storage_gib": 50, "verified": True,
            "source": "describe_volumes"})
        self.fn(action="terminate", instance_id=iid, confirm=iid)
        pending = self.fn(action="reconcile_storage", instance_id=iid)
        self.assertEqual((pending["state"], pending["storage_gib"], pending["verified"]), ("shutting-down", 50, False))
        self.fn.ec2.finish_termination(iid)
        released = self.fn(action="reconcile_storage", instance_id=iid)
        self.assertEqual((released["state"], released["storage_gib"], released["verified"], released["source"]),
                         ("terminated", 0, True, "delete_on_termination"))
        self.fn.ec2.purge(iid)
        purged = self.fn(action="reconcile_storage", instance_id=iid)
        self.assertEqual((purged["state"], purged["storage_gib"], purged["verified"]), ("terminated", 0, True))

    def test_a_surviving_volume_is_still_reported_until_it_is_gone(self):
        self.fn.ec2.delete_on_termination = False
        iid = self.launch()["instance"]["instance_id"]
        self.fn(action="terminate", instance_id=iid, confirm=iid)
        self.assertEqual(self.fn.history(history_key("hosts", iid))["retained_storage_gib"], 50)
        self.fn.ec2.finish_termination(iid)
        self.fn.ec2.purge(iid)
        kept = self.fn(action="reconcile_storage", instance_id=iid)
        self.assertEqual((kept["state"], kept["storage_gib"], kept["verified"], kept["source"]),
                         ("terminated", 50, True, "describe_volumes"))
        self.fn.ec2.volumes.clear()
        gone = self.fn(action="reconcile_storage", instance_id=iid)
        self.assertEqual((gone["storage_gib"], gone["verified"]), (0, True))

    def test_unreadable_volumes_are_reported_unverified_and_never_as_zero(self):
        iid = self.launch()["instance"]["instance_id"]
        self.fn.ec2.volumes_denied = True
        live = self.fn(action="reconcile_storage", instance_id=iid)
        self.assertEqual((live["storage_gib"], live["verified"], live["source"]), (50, False, "history"))
        self.fn(action="terminate", instance_id=iid, confirm=iid)
        self.fn.terminate_fully(iid)
        done = self.fn(action="reconcile_storage", instance_id=iid)       # delete-on-termination needs no read
        self.assertEqual((done["storage_gib"], done["verified"]), (0, True))
        self.fn.ec2.delete_on_termination = False
        other = self.fn(action="launch", name="kept", instance_type="t3.small", client_token=OTHER_TOKEN)
        kept = other["instance"]["instance_id"]
        self.assertTrue(self.fn(action="terminate", instance_id=kept, confirm=kept)["ok"])
        self.fn.terminate_fully(kept)
        unknown = self.fn(action="reconcile_storage", instance_id=kept)
        self.assertEqual((unknown["storage_gib"], unknown["verified"]), (50, False))

    def test_an_instance_outside_the_fleet_is_unknown(self):
        self.fn.ec2.instances["i-" + "0" * 17] = {
            "InstanceId": "i-" + "0" * 17, "InstanceType": "t3.small", "ClientToken": "x", "State": {"Name": "running"},
            "Tags": [], "BlockDeviceMappings": []}
        reply = self.fn(action="reconcile_storage", instance_id="i-" + "0" * 17)
        self.assertEqual(reply, {"ok": False, "error": "Instance unknown to this fleet"})

    def test_the_new_fields_are_validated(self):
        for extra in ({"allocation_id": "alloc-1"}, {"writer_generation": 2}):
            reply = self.fn(action="launch", name="plain", instance_type="t3.small", **extra)
            self.assertFalse(reply["ok"], extra)
        for token in ("", "x" * 65, "a b", "tok/en"):
            self.assertFalse(self.launch(token=token)["ok"], token)
        self.assertFalse(self.launch(allocation_id="a b")["ok"])
        self.assertFalse(self.launch(writer_generation="-1")["ok"])
        self.assertFalse(self.fn(action="stop", instance_id="i-" + "0" * 17, client_token=TOKEN)["ok"])
        self.assertEqual(self.fn.ec2.run_calls, [])

    def test_the_result_lookup_patch_is_part_of_the_function(self):
        absent = self.fn(action="result", instance_id="i-" + "0" * 17, job_id="e" * 32)
        self.assertEqual((absent["ok"], absent["lookup"]), (True, "absent"))

    def test_the_source_is_the_live_baseline_plus_the_result_patch_and_the_quota_additions(self):
        source = LAMBDA_SOURCE.read_text()
        self.assertIn("lookup", source)
        for action in ("list", "launch", "status", "start", "stop", "terminate", "ready", "extend", "run",
                       "result", "messages", "outputs"):
            self.assertIn(f'"{action}"', source)
        # The captured baseline stays exactly what was deployed: the patch is applied on top of it, not into it.
        self.assertNotIn("lookup", BASELINE.read_text())


# --------------------------------------------------------------------------- #
# The transport
# --------------------------------------------------------------------------- #

class TransportTests(unittest.TestCase):
    def setUp(self):
        self.requests = []

        def invoker(invocation):
            self.requests.append(json.loads(invocation.payload))
            return {"ok": True}

        self.transport = fleet.Ec2FleetTransport(
            fleet.Ec2FleetConfig(function_arn="fleet-function"), invoker=invoker,
            retry=fleet.RetryPolicy(max_attempts=1, base_delay=0, max_delay=0, jitter=0))

    def test_existing_launch_requests_are_unchanged(self):
        self.transport.launch_host("worker", "t3.small")
        self.transport.launch_host("worker", "t3.small", owner="lead")
        self.assertEqual(self.requests, [
            {"action": "launch", "name": "worker", "instance_type": "t3.small"},
            {"action": "launch", "name": "worker", "instance_type": "t3.small", "owner": "lead"}])

    def test_a_token_launch_carries_its_allocation_and_generation(self):
        self.transport.launch_host("worker", "t3.small", client_token=TOKEN, allocation_id="alloc-1", writer_generation=0)
        self.transport.launch_host("worker", "t3.small", client_token=TOKEN)
        self.assertEqual(self.requests, [
            {"action": "launch", "name": "worker", "instance_type": "t3.small", "client_token": TOKEN,
             "allocation_id": "alloc-1", "writer_generation": "0"},
            {"action": "launch", "name": "worker", "instance_type": "t3.small", "client_token": TOKEN}])

    def test_lookups_and_reconciliation_are_one_action_each(self):
        self.transport.describe_by_token(TOKEN)
        self.transport.reconcile_storage("i-0123456789abcdef0")
        self.assertEqual(self.requests, [{"action": "describe_by_token", "client_token": TOKEN},
                                         {"action": "reconcile_storage", "instance_id": "i-0123456789abcdef0"}])

    def test_bad_values_are_refused_before_any_request_leaves(self):
        for call in (
                lambda: self.transport.launch_host("worker", "t3.small", allocation_id="alloc-1"),
                lambda: self.transport.launch_host("worker", "t3.small", writer_generation=1),
                lambda: self.transport.launch_host("worker", "t3.small", client_token="x" * 65),
                lambda: self.transport.launch_host("worker", "t3.small", client_token=TOKEN, writer_generation=True),
                lambda: self.transport.launch_host("worker", "t3.small", client_token=TOKEN, writer_generation=-1),
                lambda: self.transport.launch_host("worker", "t3.small", client_token=TOKEN, allocation_id="a b"),
                lambda: self.transport.describe_by_token("a b"),
                lambda: self.transport.reconcile_storage("not-an-instance")):
            with self.assertRaises(fleet.ValidationError):
                call()
        self.assertEqual(self.requests, [])


# --------------------------------------------------------------------------- #
# The adapter
# --------------------------------------------------------------------------- #

class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.fn = FleetFunction()
        self.provider = Ec2MachineProvider(self.fn.transport())
        self.meta = {"allocation_id": "alloc-0123456789abcdef", "writer_generation": "2", "storage_gib": "50"}

    def provision(self, token=TOKEN, host_class="medium", **meta):
        return self.provider.provision(token, host_class, 7200, {**self.meta, **meta})

    def test_a_launch_is_one_machine_for_one_token_and_reads_back_as_the_writer_expects(self):
        host = self.provision()
        self.assertEqual((host.token, host.host_class, host.state, host.storage_gib), (TOKEN, "medium", "running", 50))
        self.assertEqual(self.provision(), host)
        self.assertEqual(self.provider.describe_by_token(TOKEN), host)
        self.assertIsNone(self.provider.describe_by_token(OTHER_TOKEN))
        (call,) = self.fn.ec2.run_calls
        self.assertEqual(call["InstanceType"], "t3.medium")
        self.assertEqual(self.fn.history(token_key(TOKEN))["writer_generation"], 2)
        self.assertEqual(self.provider.list_inventory(), InventoryReading(True, (host,)))

    def test_a_stop_a_release_and_the_storage_behind_it(self):
        host = self.provision()
        self.provider.stop_host(host.host_id)
        self.assertEqual(self.provider.describe_by_token(TOKEN).state, "stopped")
        self.fn.ec2.instances[host.host_id]["State"]["Name"] = "stopped"
        self.assertEqual(self.provider.reconcile_storage(host.host_id), StorageReading(host.host_id, 50, True))
        self.provider.release_host(host.host_id)
        self.assertEqual(self.provider.describe_by_token(TOKEN).state, "shutting-down")
        self.fn.terminate_fully(host.host_id)
        self.fn.table.items.clear()
        gone = self.provider.describe_by_token(TOKEN)
        self.assertEqual((gone.host_id, gone.state, gone.storage_gib), (host.host_id, "terminated", 0))
        self.assertEqual(self.provider.reconcile_storage(host.host_id), StorageReading(host.host_id, 0, True))
        self.assertEqual(self.provider.list_inventory(), InventoryReading(True, ()))

    def test_an_unverified_reading_is_not_reported_as_verified(self):
        host = self.provision()
        self.fn.ec2.volumes_denied = True
        self.assertEqual(self.provider.reconcile_storage(host.host_id), StorageReading(host.host_id, 50, False))

    def test_a_launch_the_function_cannot_yet_see_makes_the_inventory_incomplete(self):
        self.provision()
        with mock.patch.object(self.fn.ec2, "paginate", lambda Filters: iter([{"Reservations": []}])):
            inventory = self.provider.list_inventory()
        self.assertFalse(inventory.complete)
        self.assertEqual(inventory.hosts, ())

    def test_foreign_hosts_are_listed_under_their_own_names(self):
        self.fn(action="launch", name="plain", instance_type="t3.large")
        (host,) = self.provider.list_inventory().hosts
        self.assertEqual((host.token, host.host_class, host.storage_gib), ("unmanaged:plain", "large", 50))

    def test_what_nothing_can_honour_is_rejected_before_the_function_hears_of_it(self):
        with self.assertRaises(LaunchRejected):
            self.provision(host_class="huge")
        with self.assertRaises(LaunchRejected):
            self.provision(storage_gib="100")
        self.assertEqual(self.fn.ec2.run_calls, [])

    def test_disk_growth_is_refused(self):
        with self.assertRaises(QuotaError) as caught:
            self.provider.grow_disk("i-0123456789abcdef0", 100)
        self.assertEqual(caught.exception.code, "disk-growth-unsupported-on-ec2-adapter")

    def test_only_a_refusal_that_proves_nothing_was_bought_is_a_rejection(self):
        class Failing:
            def __init__(self, error):
                self.error = error

            def launch_host(self, **request):
                raise self.error

        rejected = (fleet.FleetRefused("Fifty slots in use, including stopped and unconfirmed machines"),
                    fleet.FleetRefused("UnauthorizedOperation"), fleet.FleetRefused("InsufficientInstanceCapacity"),
                    fleet.FleetRefused("Invalid name or instance type"), fleet.ValidationError("bad"))
        uncertain = (fleet.FleetRefused("AccessDenied"), fleet.FleetRefused("fleet function errored: Unhandled"),
                     fleet.InvocationError("aws lambda invoke failed (255): timed out"), fleet.ConfigError("no file"),
                     fleet.FleetRefused("Unconfirmed submission. Check with administrator before retrying"))
        for error in rejected:
            with self.subTest(error=str(error)), self.assertRaises(LaunchRejected):
                Ec2MachineProvider(Failing(error)).provision(TOKEN, "medium", 60, self.meta)
        for error in uncertain:
            with self.subTest(error=str(error)), self.assertRaises(LostReply):
                Ec2MachineProvider(Failing(error)).provision(TOKEN, "medium", 60, self.meta)

    def test_an_unreadable_launch_reply_is_a_lost_reply(self):
        class Odd:
            def launch_host(self, **request):
                return {"ok": True}

        with self.assertRaises(LostReply):
            Ec2MachineProvider(Odd()).provision(TOKEN, "medium", 60, self.meta)


# --------------------------------------------------------------------------- #
# The real writer, guard and recovery coordinator over the adapter
# --------------------------------------------------------------------------- #

HOUR = 3600
START = 1_800_000_000.0
COST = CostBounds(host_class="medium", hourly_rate_usd=0.05, storage_gib_month_usd=0.08, max_machine_hours=400,
                  max_storage_gib=4000, max_lease_seconds=2 * HOUR, max_total_lifetime_seconds=8 * HOUR)
ASK = MachineAsk(host_class="medium", lease_seconds=2 * HOUR, lifetime_seconds=8 * HOUR, storage_gib=50)
LANE = ScopePath("acme", "studio", "r1", "A")
WRITER = WriterIdentity("fleet-quota-writer", 1)


def draft(**changes):
    settings = dict(
        policy_version=1, expires_at=START + 1000 * HOUR,
        ceilings={"portfolio:acme": 40, "workspace:studio": 8, "release:studio/r1": 8, "lane:studio/A": 2},
        cost_bounds=COST, allowed_host_classes=("medium",))
    return ProtectedFleetConfig(**{**settings, **changes})


class Authority:
    def authorizes(self, query):
        return query.authority_token == "good"

    def donor_custody_ended(self, allocation_id, donor_scope):
        return False


class Work:
    def claimed_work(self, allocation_id):
        return None


class LiveWriterTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.clock = ControlledClock(START)
        self.fn = FleetFunction()
        self.provider = Ec2MachineProvider(self.fn.transport())
        self.guard = HostMutationGuard(self.provider, RecoveryBook(self.root / "book.db"), clock=self.clock)

    def protected(self, config, digest=None):
        path = self.root / "fleet-quota.json"
        path.unlink(missing_ok=True)
        path.write_bytes(config.to_bytes())
        path.chmod(0o400)
        return ProtectedFleetConfig.load(
            path, digest or hashlib.sha256(config.to_bytes()).hexdigest(), agent_roots=[self.root / "workspace"],
            now=START)

    def open(self, config):
        self.config = self.protected(config)
        self.store = FleetQuotaStore.provision(self.root / "fleet.db", self.config, WRITER, START)
        self.writer = FleetQuotaWriter(
            config=self.config, store=FleetQuotaStore(self.store.path), provider=self.guard, authority=Authority(),
            writer=WRITER, clock=self.clock)
        self.coordinator = QuotaRecoveryCoordinator(
            writer=self.writer, store=FleetQuotaStore(self.store.path), guard=self.guard, authority=Authority(),
            checkpoints=CheckpointStore(self.root / "checkpoints"),
            drains=DrainCoordinator(DrainStore(self.root / "drain.json"), clock=self.clock),
            retirements=RetirementStore(self.root / "retirement"), recoveries=RecoveryLedger(self.root / "recoveries"),
            work=Work(), clock=self.clock)

    @staticmethod
    def request(run="p1"):
        return FleetRequest(
            demand=DemandKey("studio", run, "primary"), scope=LANE, identity=LimitRequest(f"op-{run}", "a1", 1),
            ask=ASK, requester="lead", holder="lead", cleanup_owner="lead", authority_token="good")

    def test_the_adapter_is_refused_unless_a_protected_file_enables_production(self):
        for config in (draft(), draft(production_enabled=False)):
            with self.assertRaises(FleetQuotaRefused) as caught:
                FleetQuotaWriter(config=self.protected(config), store=mock.MagicMock(), provider=self.provider,
                                 authority=Authority(), writer=WRITER, clock=self.clock)
            self.assertEqual(caught.exception.code, "production-disabled")
        unprotected = ProtectedFleetConfig.verify(
            draft(production_enabled=True).to_bytes(),
            hashlib.sha256(draft(production_enabled=True).to_bytes()).hexdigest(), now=START)
        with self.assertRaises(FleetQuotaRefused) as caught:
            FleetQuotaWriter(config=unprotected, store=mock.MagicMock(), provider=self.provider,
                             authority=Authority(), writer=WRITER, clock=self.clock)
        self.assertEqual(caught.exception.code, "config-unverified")
        self.assertEqual(self.fn.ec2.run_calls, [])

    def test_a_machine_is_bought_once_released_through_the_guard_and_never_forgotten(self):
        self.open(draft(production_enabled=True))
        decision = self.writer.reserve_and_launch(self.request())
        self.assertEqual((decision.outcome, decision.code), ("granted", None), decision)
        allocation = decision.allocation
        self.assertEqual((allocation.state, len(self.fn.ec2.run_calls)), ("active", 1))
        self.assertEqual(self.fn.ec2.run_calls[0]["ClientToken"], allocation.provider_token)
        self.assertEqual(self.writer.reserve_and_launch(self.request()).outcome, "existing")
        self.assertEqual(len(self.fn.ec2.run_calls), 1)

        closed = self.coordinator.settle_unclaimed(allocation.allocation_id, actor="lead", authority_token="good")
        # EC2 has not finished terminating, so the slot is held and nothing is claimed released.
        self.assertEqual((closed.status, closed.host_action), ("release-pending", "terminate"))
        self.assertEqual(self.store.allocation(allocation.allocation_id).state, "draining")
        self.assertEqual(len(self.fn.ec2.terminate_calls), 1)

        # EC2 finishes, purges the instance, and the function's own registry is lost.
        self.fn.terminate_fully(allocation.provider_host_id)
        self.fn.table.items.clear()
        released = self.writer.confirm_released(allocation.allocation_id, verified_by_provider=True)
        self.assertTrue(released.freed)
        final = self.store.allocation(allocation.allocation_id)
        self.assertEqual((final.state, final.disposition, final.retained_storage_gib), ("released", "terminated", 0))
        self.assertEqual(len(self.fn.ec2.terminate_calls), 1)

    def test_a_lost_launch_reply_is_settled_by_the_token_without_a_second_machine(self):
        self.open(draft(production_enabled=True))
        real = self.provider._transport.launch_host

        def lose_the_reply(**request):
            real(**request)
            raise fleet.InvocationError("aws lambda invoke failed (255): read timeout")

        with mock.patch.object(self.provider._transport, "launch_host", lose_the_reply):
            decision = self.writer.reserve_and_launch(self.request())
        self.assertEqual(decision.allocation.state, "uncertain")
        self.assertEqual(len(self.fn.ec2.run_calls), 1)
        recovered = self.writer.recover(decision.allocation.allocation_id)
        self.assertEqual((recovered.state, len(self.fn.ec2.run_calls)), ("active", 1))


# --------------------------------------------------------------------------- #
# The deploy helper
# --------------------------------------------------------------------------- #

def load_deployer():
    spec = importlib.util.spec_from_file_location("deploy_fleet_lambda", DEPLOYER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["deploy_fleet_lambda"] = module
    spec.loader.exec_module(module)
    return module


class DeployTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.deployer = load_deployer()
        self.live = self.zip_of(b"def handler(event, context):\n    return 'live'\n")
        self.calls, self.live_sha = [], self.deployer.code_sha256(self.live)
        self.config = {"CodeSha256": self.live_sha, "Handler": "index.handler", "Runtime": "python3.13"}
        self.readback = None

    @staticmethod
    def zip_of(source):
        return load_deployer().build_zip(source)

    def run_aws(self, argv):
        op = argv[2]
        self.calls.append(op)
        if op == "get-function":
            return json.dumps({"Configuration": self.config, "Code": {"Location": "https://example.invalid/code"}})
        if op == "get-function-configuration":
            return json.dumps({**self.config, "CodeSha256": self.readback or self.config["CodeSha256"]})
        return "{}"

    def deploy(self, **options):
        settings = dict(backup_dir=self.root / "backups", run=self.run_aws, download=lambda url: self.live,
                        expect_live_sha256=self.live_sha)
        return self.deployer.deploy(**{**settings, **options})

    def updates(self):
        return [call for call in self.calls if call == "update-function-code"]

    def test_the_zip_is_deterministic_and_holds_only_index_py(self):
        source = LAMBDA_SOURCE.read_bytes()
        first, second = self.deployer.build_zip(source), self.deployer.build_zip(source)
        self.assertEqual(first, second)
        with zipfile.ZipFile(io.BytesIO(first)) as archive:
            self.assertEqual(archive.namelist(), ["index.py"])
            self.assertEqual(archive.read("index.py"), source)
        self.assertRegex(self.deployer.code_sha256(first), r"\A[A-Za-z0-9+/]{43}=\Z")

    def test_a_dry_run_backs_up_the_live_code_and_changes_nothing(self):
        report = self.deploy()
        self.assertFalse(report["applied"])
        self.assertEqual(Path(report["backup"]).read_bytes(), self.live)
        self.assertEqual(json.loads(Path(report["backup"]).with_suffix(".json").read_text())["live_code_sha256"],
                         self.live_sha)
        self.assertEqual(self.updates(), [])
        self.assertNotEqual(report["local_code_sha256"], self.live_sha)

    def test_apply_replaces_the_code_only_after_the_backup_and_only_if_it_reads_back(self):
        built = self.deployer.code_sha256(self.deployer.build_zip(LAMBDA_SOURCE.read_bytes()))
        self.readback = built
        report = self.deploy(apply=True)
        self.assertEqual((report["applied"], report["verified_code_sha256"]), (True, built))
        self.assertEqual(self.calls,
                         ["get-function", "update-function-code", "wait", "get-function-configuration"])
        self.assertTrue(Path(report["backup"]).exists())

        self.calls.clear()
        self.readback = self.live_sha
        with self.assertRaises(self.deployer.DeployError):
            self.deploy(apply=True)
        self.assertEqual(len(self.updates()), 1)        # it updated, then refused to call the result verified

    def test_apply_refuses_code_it_does_not_expect_or_a_different_runtime(self):
        with self.assertRaises(self.deployer.DeployError):
            self.deploy(apply=True, expect_live_sha256="not-the-baseline")
        self.config["Runtime"] = "python3.9"
        with self.assertRaises(self.deployer.DeployError):
            self.deploy(apply=True)
        self.assertEqual(self.updates(), [])

    def test_a_backup_that_does_not_match_its_hash_stops_everything(self):
        with self.assertRaises(self.deployer.DeployError):
            self.deploy(apply=True, download=lambda url: b"truncated")
        self.assertEqual(self.updates(), [])
        self.assertFalse(list((self.root / "backups").glob("*.zip")))

    def test_already_deployed_code_is_left_alone(self):
        self.config["CodeSha256"] = self.deployer.code_sha256(self.deployer.build_zip(LAMBDA_SOURCE.read_bytes()))
        self.live = self.deployer.build_zip(LAMBDA_SOURCE.read_bytes())
        report = self.deploy(apply=True)
        self.assertEqual((report["unchanged"], report["applied"]), (True, False))
        self.assertEqual(self.updates(), [])


if __name__ == "__main__":
    unittest.main()
