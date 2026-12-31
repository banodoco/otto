"""Offline, deterministic proof of every otto-host-ops invariant.

Nothing here touches AWS, the network or credentials: the broker's whole state
machine runs against in-memory fakes injected through ``Clients``. Run it with::

    python3 -m unittest deploy.aws.host_ops.tests.test_host_ops
    # or, from deploy/aws/host-ops:
    python3 -m unittest tests.test_host_ops
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import handler  # noqa: E402  (deploy/aws/host-ops/handler.py)


# --------------------------------------------------------------------------- #
# Fakes for the injected client seam
# --------------------------------------------------------------------------- #

class ParameterNotFound(Exception):
    """Named to match botocore's ParameterNotFound via handler's fallback."""


class InvocationDoesNotExist(Exception):
    """Named to match SSM's InvocationDoesNotExist via handler's fallback."""


class _Body:
    def __init__(self, text):
        self._text = text

    def read(self):
        return self._text.encode()


class FakeTable:
    def __init__(self):
        self.items = {}

    def put_item(self, Item):
        self.items[Item["pk"]] = copy.deepcopy(Item)

    def get_item(self, Key):
        item = self.items.get(Key["pk"])
        return {"Item": copy.deepcopy(item)} if item is not None else {}

    def scan(self):
        return {"Items": [copy.deepcopy(v) for v in self.items.values()]}


class FakeEc2:
    def __init__(self):
        self.volumes = {}      # host_id -> {VolumeId, Size, Device}
        self.instances = {}    # host_id -> {LaunchTime, State}
        self.untagged = set()  # host ids missing the OmpFleet=astrid tag
        self.modify_calls = []
        self.stop_calls = []
        self.on_modify = None
        self.page_size = None  # set to force NextToken pagination

    @staticmethod
    def _filter_value(Filters, name):
        for filt in Filters or []:
            if filt.get("Name") == name:
                return filt["Values"][0]
        return None

    def _instance(self, iid):
        inst = self.instances[iid]
        return {"InstanceId": iid, "LaunchTime": inst["LaunchTime"],
                "State": {"Name": inst.get("State", "running")}}

    def describe_volumes(self, Filters=None):
        host = self._filter_value(Filters, "attachment.instance-id")
        if host is not None:
            vol = self.volumes.get(host)
            if not vol:
                return {"Volumes": []}
            return {"Volumes": [{"VolumeId": vol["VolumeId"], "Size": vol["Size"],
                                 "Attachments": [{"Device": vol["Device"],
                                                  "InstanceId": host}]}]}
        # tag:OmpFleet filter — every fleet-tagged root volume.
        vols = [{"VolumeId": self.volumes[h]["VolumeId"],
                 "Size": self.volumes[h]["Size"],
                 "Attachments": [{"Device": self.volumes[h]["Device"], "InstanceId": h}]}
                for h in sorted(self.volumes) if h not in self.untagged]
        return {"Volumes": vols}

    def describe_instances(self, InstanceIds=None, Filters=None, NextToken=None):
        if InstanceIds is not None:
            iid = InstanceIds[0]
            if iid not in self.instances:
                return {"Reservations": []}
            return {"Reservations": [{"Instances": [self._instance(iid)]}]}
        hosts = sorted(h for h in self.instances if h not in self.untagged)
        start = int(NextToken) if NextToken else 0
        page = hosts[start:start + self.page_size] if self.page_size else hosts[start:]
        resp = {"Reservations": [{"Instances": [self._instance(h) for h in page]}]}
        nxt = start + len(page)
        if self.page_size and nxt < len(hosts):
            resp["NextToken"] = str(nxt)
        return resp

    def modify_volume(self, VolumeId, Size):
        if self.on_modify:
            self.on_modify()
        self.modify_calls.append((VolumeId, Size))
        for vol in self.volumes.values():
            if vol["VolumeId"] == VolumeId:
                vol["Size"] = Size
        return {"VolumeModification": {"VolumeId": VolumeId, "TargetSize": Size}}

    def stop_instances(self, InstanceIds):
        self.stop_calls.append(list(InstanceIds))
        return {"StoppingInstances": [{"InstanceId": InstanceIds[0],
                                       "CurrentState": {"Name": "stopping"}}]}


class FakeSsm:
    def __init__(self):
        self.probe = {"disk_used_pct": 95, "dirty_worktrees": 0, "unpushed_worktrees": 0,
                      "processes": {"ssm": False, "omp": False, "codex": False},
                      "active_lease": False}
        self.grow = {"df_gib": 100}
        # The repin document echoes the pin it was given and reports, live, the
        # head it landed on, the head it started from, whether the checkout is
        # clean and the commit the host's otto runtime resolves to. The three
        # overrides model a host that did not land, a dirty checkout and a
        # runtime installed from somewhere other than the pin.
        self.repin_head = None
        self.repin_runtime = None
        self.repin_clean = True
        self.heads = {}  # host_id -> the head the host's checkout is at
        self.status = "Success"
        self.race_polls = 1  # polls (per command) that raise InvocationDoesNotExist
        self.sent = []
        self._seq = 0
        self._pending = {}
        self._races = {}  # command_id -> polls left that raise InvocationDoesNotExist

    def send_command(self, DocumentName, InstanceIds, TimeoutSeconds=90, Parameters=None):
        self._seq += 1
        cid = "cmd-%d" % self._seq
        self.sent.append({"DocumentName": DocumentName, "InstanceIds": list(InstanceIds),
                          "Parameters": {k: list(v) for k, v in (Parameters or {}).items()}})
        payload = None
        if DocumentName == handler.REPIN_DOCUMENT:
            pin = ((Parameters or {}).get("pin") or [None])[0]
            host = InstanceIds[0]
            head = self.repin_head or pin
            payload = {"pin": pin, "head": head,
                       "previous_head": self.heads.get(host, "e" * 40),
                       "clean": self.repin_clean,
                       "runtime_pin": self.repin_runtime or head,
                       "runtime_source": "checkout"}
            self.heads[host] = head
        self._pending[cid] = (DocumentName, payload)
        # SSM returns before the invocation is visible; the first poll races.
        self._races[cid] = self.race_polls
        return {"Command": {"CommandId": cid}}

    def get_command_invocation(self, CommandId, InstanceId):
        if self._races.get(CommandId):
            self._races[CommandId] -= 1
            raise InvocationDoesNotExist(CommandId)
        doc, payload = self._pending[CommandId]
        if doc == handler.PROBE_DOCUMENT:
            payload = self.probe
        elif doc == handler.GROW_DOCUMENT:
            payload = self.grow
        return {"Status": self.status, "StandardOutputContent": json.dumps(payload)}


class FakeSsmParam:
    """SSM parameters, read by name.

    ``value`` is the kill switch's shorthand; ``parameters`` holds every other
    parameter the broker may read (the approved pin). ``reads`` records the exact
    names read, in order, so a test can prove *which* trusted source was used.
    """

    def __init__(self):
        self.value = None
        self.parameters = {}
        self.reads = []

    def get_parameter(self, Name):
        self.reads.append(Name)
        if Name == handler.PAUSE_PARAMETER:
            value = self.value
        else:
            value = self.parameters.get(Name)
        if value is None:
            raise ParameterNotFound(Name)
        return {"Parameter": {"Name": Name, "Value": value}}


class FakeS3:
    def __init__(self):
        self.doc = {"updated": 0, "hosts": {}}

    def get_object(self, Bucket=None, Key=None):
        return {"Body": _Body(json.dumps(self.doc))}


class Harness:
    def __init__(self, now=1_000_000):
        self.table = FakeTable()
        self.ec2 = FakeEc2()
        self.ssm = FakeSsm()
        self.param = FakeSsmParam()
        self.s3 = FakeS3()
        self.clients = SimpleNamespace(ec2=self.ec2, ssm=self.ssm, s3=self.s3,
                                       ssm_param=self.param, table=self.table)
        self.t = now
        self.broker = handler.Broker(self.clients, now=lambda: self.t,
                                     owners_bucket="owners", owners_key="fleet-owners.json",
                                     probe_poll_seconds=0)

    def call(self, event):
        return handler.handler(event, clients=self.clients, broker=self.broker)

    def add_host(self, host_id, size=50, launch=None, pct=95, state="running"):
        self.ec2.volumes[host_id] = {"VolumeId": "vol-" + host_id[2:], "Size": size,
                                     "Device": "/dev/sda1"}
        self.ec2.instances[host_id] = {
            "LaunchTime": self.t if launch is None else launch, "State": state}
        self.ssm.probe["disk_used_pct"] = pct
        return host_id

    def owners(self, hosts, updated=None):
        self.s3.doc = {"updated": self.t if updated is None else updated, "hosts": hosts}


H1 = "i-" + "1" * 17
H2 = "i-" + "2" * 17
H3 = "i-" + "3" * 17
H4 = "i-" + "4" * 17

#: A well-formed immutable pin, and a value that is not one.
PIN = "0123456789abcdef0123456789abcdef01234567"
NOT_A_PIN = "main"


# --------------------------------------------------------------------------- #
# Prompt-injection boundary
# --------------------------------------------------------------------------- #

class PromptInjectionTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()

    def test_unknown_action_rejected(self):
        result = self.h.call({"action": "delete-everything"})
        self.assertFalse(result["ok"])
        self.assertIn("Unknown action", result["error"])

    def test_non_object_rejected(self):
        self.assertFalse(self.h.call("expand")["ok"])
        self.assertFalse(self.h.call({"action": 1})["ok"])

    def test_every_forbidden_field_is_rejected(self):
        for field in handler.FORBIDDEN_FIELDS:
            with self.subTest(field=field):
                result = self.h.call({"action": "expand", "host_id": H1, field: "150"})
                self.assertFalse(result["ok"])
                self.assertIn("Unexpected fields", result["error"])

    def test_arbitrary_extra_field_rejected(self):
        result = self.h.call({"action": "status", "replenish": "yes"})
        self.assertFalse(result["ok"])
        self.assertIn("Unexpected fields", result["error"])

    def test_non_string_value_rejected(self):
        result = self.h.call({"action": "status", "n": 1})
        self.assertFalse(result["ok"])

    def test_missing_host_id_rejected(self):
        result = self.h.call({"action": "expand"})
        self.assertFalse(result["ok"])
        self.assertIn("Missing required fields", result["error"])

    def test_bad_host_id_rejected(self):
        self.assertFalse(self.h.call({"action": "expand", "host_id": "i-deadbeef"})["ok"])
        self.assertFalse(self.h.call({"action": "stop-orphan", "host_id": "x"})["ok"])

    def test_valid_shapes_accepted(self):
        self.assertEqual(handler.validate({"action": "status"}), "status")
        self.assertEqual(handler.validate({"action": "expand", "host_id": H1}), "expand")
        self.assertEqual(handler.validate({"action": "receipts", "host_id": H1}), "receipts")


# --------------------------------------------------------------------------- #
# Kill switch
# --------------------------------------------------------------------------- #

class KillSwitchTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()
        self.h.add_host(H1)

    def test_paused_blocks_expand(self):
        self.h.param.value = "true"
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertIn("paused", result["error"])
        self.assertEqual(self.h.ec2.modify_calls, [])

    def test_paused_blocks_stop_orphan(self):
        self.h.param.value = "true"
        result = self.h.call({"action": "stop-orphan", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertEqual(self.h.ec2.stop_calls, [])

    def test_false_value_is_off(self):
        self.h.param.value = "false"
        self.assertTrue(self.h.call({"action": "expand", "host_id": H1})["ok"])

    def test_read_actions_ignored_by_switch(self):
        self.h.param.value = "true"
        self.assertTrue(self.h.call({"action": "status"})["ok"])

    def test_read_error_fails_closed(self):
        def boom(Name):
            raise RuntimeError("ssm is down")
        self.h.param.get_parameter = boom
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertEqual(self.h.ec2.modify_calls, [])

    def test_parameter_absent_is_off(self):
        self.assertIsNone(self.h.param.value)
        self.assertTrue(self.h.call({"action": "expand", "host_id": H1})["ok"])


# --------------------------------------------------------------------------- #
# Expansion
# --------------------------------------------------------------------------- #

class ExpansionTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()

    def test_50_to_100_immediate(self):
        self.h.add_host(H1, size=50, pct=93)
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertTrue(result["ok"])
        self.assertTrue(result["expanded"])
        self.assertEqual(result["disk_gib"], 100)
        self.assertEqual(result["state"], "FS_GROWN")
        self.assertEqual(self.h.ec2.modify_calls, [("vol-" + H1[2:], 100)])

    def test_steps_to_150(self):
        self.h.add_host(H1, size=100, pct=95)
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertTrue(result["expanded"])
        self.assertEqual(result["disk_gib"], 150)

    def test_refused_at_150(self):
        self.h.add_host(H1, size=150, pct=99)
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertTrue(result["ok"])
        self.assertFalse(result["expanded"])
        self.assertEqual(result["state"], "MAX")
        self.assertEqual(self.h.ec2.modify_calls, [])

    def test_unexpected_size_fails_closed(self):
        self.h.add_host(H1, size=70, pct=95)
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertEqual(self.h.ec2.modify_calls, [])

    def test_below_80_refused(self):
        self.h.add_host(H1, size=50, pct=42)
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertIn("below", result["error"])

    def test_80_89_requires_two_probes(self):
        self.h.add_host(H1, size=50, pct=85)
        first = self.h.call({"action": "expand", "host_id": H1})
        self.assertTrue(first["ok"])
        self.assertFalse(first["expanded"])
        self.assertEqual(first["state"], "AWAITING_PROBE")
        self.assertEqual(self.h.ec2.modify_calls, [])

        self.h.t += handler.PROBE_GAP_SECONDS + 1
        second = self.h.call({"action": "expand", "host_id": H1})
        self.assertTrue(second["expanded"])
        self.assertEqual(self.h.ec2.modify_calls, [("vol-" + H1[2:], 100)])

    def test_80_89_second_probe_too_close_refused(self):
        self.h.add_host(H1, size=50, pct=85)
        self.h.call({"action": "expand", "host_id": H1})
        self.h.t += 60  # one minute later
        second = self.h.call({"action": "expand", "host_id": H1})
        self.assertFalse(second["expanded"])
        self.assertEqual(second["state"], "AWAITING_PROBE")

    def test_immediate_at_90_boundary(self):
        self.h.add_host(H1, size=50, pct=90)
        self.assertTrue(self.h.call({"action": "expand", "host_id": H1})["expanded"])

    def test_cap_one_step_per_host_week(self):
        self.h.add_host(H1, size=50, pct=95)
        self.assertTrue(self.h.call({"action": "expand", "host_id": H1})["expanded"])
        self.assertEqual(self.h.ec2.volumes[H1]["Size"], 100)
        second = self.h.call({"action": "expand", "host_id": H1})
        self.assertFalse(second["ok"])
        self.assertIn("7 days", second["error"])
        self.assertEqual(self.h.ec2.modify_calls, [("vol-" + H1[2:], 100)])

    def test_cap_after_week_passes(self):
        self.h.add_host(H1, size=50, pct=95)
        self.assertTrue(self.h.call({"action": "expand", "host_id": H1})["expanded"])
        self.h.t += handler.STEP_WINDOW_SECONDS + 1
        self.assertTrue(self.h.call({"action": "expand", "host_id": H1})["expanded"])
        self.assertEqual(self.h.ec2.volumes[H1]["Size"], 150)

    def test_cap_three_hosts_per_day(self):
        for host in (H1, H2, H3, H4):
            self.h.add_host(host, size=50, pct=95)
        for host in (H1, H2, H3):
            self.assertTrue(self.h.call({"action": "expand", "host_id": host})["expanded"])
        fourth = self.h.call({"action": "expand", "host_id": H4})
        self.assertFalse(fourth["ok"])
        self.assertIn("Three hosts per day", fourth["error"])

    def test_cap_monthly_gib(self):
        self.h.add_host(H1, size=50, pct=95)
        self.h.table.put_item({"pk": "gib_month#" + handler._utc_month(self.h.t), "gib": 500})
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertIn("500 GiB", result["error"])

    def test_reservation_written_before_modify(self):
        self.h.add_host(H1, size=50, pct=95)
        snapshots = []
        self.h.ec2.on_modify = lambda: snapshots.append(copy.deepcopy(self.h.table.items))
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertTrue(result["ok"])
        self.assertEqual(len(snapshots), 1)
        reservation = snapshots[0]["host#" + H1]
        self.assertEqual(reservation["state"], "REQUESTED")
        self.assertEqual(reservation["target_gib"], 100)

    def test_resume_volume_grown_skips_modify(self):
        self.h.add_host(H1, size=100, pct=95)  # volume already grew
        self.h.table.put_item({"pk": "host#" + H1, "gib": 50, "target_gib": 100,
                               "state": "VOLUME_GROWN", "state_ts": self.h.t})
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertTrue(result["expanded"])
        self.assertEqual(result["state"], "FS_GROWN")
        self.assertEqual(self.h.ec2.modify_calls, [])  # no double-buy
        self.assertEqual(self.h.ssm.sent[-1]["DocumentName"], handler.GROW_DOCUMENT)

    def test_resume_requested_reissues_modify_only_once(self):
        self.h.add_host(H1, size=50, pct=95)  # modify never landed
        self.h.table.put_item({"pk": "host#" + H1, "gib": 50, "target_gib": 100,
                               "state": "REQUESTED", "state_ts": self.h.t,
                               "last_step_ts": self.h.t})
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertTrue(result["expanded"])
        self.assertEqual(self.h.ec2.modify_calls, [("vol-" + H1[2:], 100)])

    def test_no_volume_refused(self):
        result = self.h.call({"action": "expand", "host_id": H1})  # never added
        self.assertFalse(result["ok"])
        self.assertIn("No attached volume", result["error"])

    def test_probe_polls_through_ssm_lag(self):
        # send_command returns before the invocation is visible; expand must
        # keep polling rather than report a spurious "not complete".
        self.h.add_host(H1, size=50, pct=95)
        self.h.ssm.race_polls = 3
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertTrue(result["ok"])
        self.assertTrue(result["expanded"])

    def test_probe_failure_fails_closed(self):
        self.h.add_host(H1, size=50, pct=95)
        self.h.ssm.status = "Failed"
        result = self.h.call({"action": "expand", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertIn("did not succeed", result["error"])
        self.assertEqual(self.h.ec2.modify_calls, [])

    def test_invocation_missing_recognised_both_shapes(self):
        self.assertTrue(handler._is_invocation_missing(InvocationDoesNotExist("x")))
        self.assertFalse(handler._is_invocation_missing(RuntimeError("x")))

        class ClientError(Exception):
            response = {"Error": {"Code": "InvocationDoesNotExist"}}

        self.assertTrue(handler._is_invocation_missing(ClientError()))


# --------------------------------------------------------------------------- #
# Orphan stop
# --------------------------------------------------------------------------- #

class OrphanStopTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()
        self.old = self.h.t - (handler.ORPHAN_MIN_AGE_SECONDS + 3600)

    def _default_host(self, host=H1, entry=None):
        self.h.add_host(host, launch=self.old)
        self.h.owners({host: entry or {}})

    def test_owners_stale_refused(self):
        self.h.add_host(H1, launch=self.old)
        self.h.owners({H1: {}}, updated=self.h.t - (handler.OWNERS_MAX_AGE_SECONDS + 1))
        result = self.h.call({"action": "stop-orphan", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertIn("30m", result["error"])

    def test_vacancy_never_stopped(self):
        self._default_host(entry={"scheduled": True, "owner_silent": True})
        result = self.h.call({"action": "stop-orphan", "host_id": H1})
        self.assertTrue(result["ok"])
        self.assertFalse(result["stopped"])
        self.assertEqual(result["classification"], "vacancy")
        self.assertEqual(self.h.ec2.stop_calls, [])

    def test_chairman_refused(self):
        self._default_host(entry={"chairman": True})
        result = self.h.call({"action": "stop-orphan", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertEqual(self.h.ec2.stop_calls, [])

    def test_protected_refused(self):
        self._default_host(entry={"protected": True})
        self.assertFalse(self.h.call({"action": "stop-orphan", "host_id": H1})["ok"])

    def test_young_host_refused(self):
        self.h.add_host(H1, launch=self.h.t - 60)
        self.h.owners({H1: {}})
        result = self.h.call({"action": "stop-orphan", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertIn("younger than 24h", result["error"])

    def test_active_lease_refused(self):
        self._default_host()
        self.h.ssm.probe["active_lease"] = True
        self.assertFalse(self.h.call({"action": "stop-orphan", "host_id": H1})["ok"])

    def test_active_process_refused(self):
        self._default_host()
        self.h.ssm.probe["processes"]["codex"] = True
        result = self.h.call({"action": "stop-orphan", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertIn("running", result["error"])

    def test_dirty_tree_refused(self):
        self._default_host()
        self.h.ssm.probe["dirty_worktrees"] = 1
        self.assertFalse(self.h.call({"action": "stop-orphan", "host_id": H1})["ok"])

    def test_unpushed_tree_refused(self):
        self._default_host()
        self.h.ssm.probe["unpushed_worktrees"] = 2
        self.assertFalse(self.h.call({"action": "stop-orphan", "host_id": H1})["ok"])

    def test_requires_double_sweep_24h(self):
        self._default_host()
        first = self.h.call({"action": "stop-orphan", "host_id": H1})
        self.assertTrue(first["ok"])
        self.assertFalse(first["stopped"])
        self.assertEqual(first["classification"], "orphan")

        # A sweep one hour later is still only the first.
        self.h.t += 3600
        self.h.owners({H1: {}})
        still = self.h.call({"action": "stop-orphan", "host_id": H1})
        self.assertFalse(still["stopped"])
        self.assertEqual(self.h.ec2.stop_calls, [])

        # A full day later, with all checks passing again, it stops exactly once.
        self.h.t += handler.ORPHAN_DOUBLE_SWEEP_SECONDS
        self.h.owners({H1: {}})
        final = self.h.call({"action": "stop-orphan", "host_id": H1})
        self.assertTrue(final["stopped"])
        self.assertEqual(self.h.ec2.stop_calls, [[H1]])

    def test_max_one_stop_per_day(self):
        self._default_host()
        self.h.table.put_item({"pk": "stop_day#" + handler._utc_day(self.h.t), "count": 1})
        result = self.h.call({"action": "stop-orphan", "host_id": H1})
        self.assertFalse(result["ok"])
        self.assertIn("One orphan stop per day", result["error"])


# --------------------------------------------------------------------------- #
# host-repin: one approved immutable pin, one authorized host
# --------------------------------------------------------------------------- #

class HostRepinTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()
        self.h.add_host(H1)
        self.h.owners({H1: {"chairman": True}})
        self.h.param.parameters[handler.APPROVED_PIN_PARAMETER] = PIN

    def _repin(self, host_id=H1, **extra):
        event = {"action": "host-repin", "host_id": host_id}
        event.update(extra)
        return self.h.call(event)

    def _documents(self):
        return [sent["DocumentName"] for sent in self.h.ssm.sent]

    def _receipt_states(self):
        return {r["state"] for r in self.h.call(
            {"action": "receipts", "host_id": H1})["receipts"]}

    def test_approved_pin_repins_the_authorized_host(self):
        result = self._repin()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["action"], "host-repin")
        self.assertEqual(result["host_id"], H1)
        self.assertEqual(result["pin"], PIN)
        self.assertTrue(result["repinned"])
        self.assertEqual(result["state"], "REPINNED")
        # Exactly one pinned document, whose only parameter is the approved pin.
        self.assertEqual(self._documents(), [handler.REPIN_DOCUMENT])
        self.assertEqual(self.h.ssm.sent[0]["InstanceIds"], [H1])
        self.assertEqual(self.h.ssm.sent[0]["Parameters"], {"pin": [PIN]})
        # The host item and the receipt both record where it landed.
        item = self.h.table.get_item(Key={"pk": "host#" + H1})["Item"]
        self.assertEqual(item["pin"], PIN)
        self.assertIn("REPINNED", self._receipt_states())

    def test_a_host_already_at_the_pin_is_read_back_live_not_assumed(self):
        self.assertTrue(self._repin()["repinned"])
        second = self._repin()
        self.assertTrue(second["ok"], second)
        self.assertFalse(second["repinned"])
        self.assertEqual(second["state"], "PINNED")
        # The no-change path ran the pinned document again: PINNED is what the
        # host just reported, never what an earlier call recorded.
        self.assertEqual(self._documents(), [handler.REPIN_DOCUMENT] * 2)
        self.assertEqual(self.h.ssm.sent[1]["Parameters"], {"pin": [PIN]})
        self.assertIn("PINNED", self._receipt_states())

    def test_a_cached_pinned_record_never_stands_in_for_the_live_readback(self):
        # A host item that already records the approved pin (an old repin, or a
        # forged cache) must not short-circuit the live read.
        self.h.table.put_item({"pk": "host#" + H1, "pin": PIN, "state": "PINNED"})
        result = self._repin()
        self.assertTrue(result["ok"], result)
        self.assertEqual(self._documents(), [handler.REPIN_DOCUMENT])
        # ...and when the live read disagrees, the cached record cannot save it.
        self.h.ssm.repin_runtime = "f" * 40
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertEqual(self._documents(), [handler.REPIN_DOCUMENT] * 2)
        self.assertIn("DRIFTED", self._receipt_states())
        # The refusal wrote no state: the host item is what the good read left.
        item = self.h.table.get_item(Key={"pk": "host#" + H1})["Item"]
        self.assertEqual(item["state"], "REPINNED")

    def test_a_stale_ownership_mark_is_refused_without_touching_the_host(self):
        for age in (handler.OWNERS_MAX_AGE_SECONDS + 1, 24 * 3600):
            with self.subTest(age=age):
                self.h.owners({H1: {"chairman": True}}, updated=self.h.t - age)
                result = self._repin()
                self.assertFalse(result["ok"])
                self.assertIn("refusing to repin", result["error"])
                self.assertEqual(self.h.ssm.sent, [])
        # Exactly on the limit is still fresh, as for an orphan sweep.
        self.h.owners({H1: {"chairman": True}},
                      updated=self.h.t - handler.OWNERS_MAX_AGE_SECONDS)
        self.assertTrue(self._repin()["ok"])

    def test_a_stale_mark_after_a_successful_repin_is_still_refused(self):
        self.assertTrue(self._repin()["ok"])
        self.h.t += handler.OWNERS_MAX_AGE_SECONDS + 60
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertEqual(self._documents(), [handler.REPIN_DOCUMENT])

    def test_an_unstamped_or_future_dated_owners_document_is_refused(self):
        self.h.s3.doc = {"hosts": {H1: {"chairman": True}}}
        self.assertFalse(self._repin()["ok"])
        self.h.owners({H1: {"chairman": True}},
                      updated=self.h.t + 10 * handler.OWNERS_MAX_AGE_SECONDS)
        self.assertFalse(self._repin()["ok"])
        self.assertEqual(self.h.ssm.sent, [])

    def test_an_ambiguous_chairman_mark_is_refused(self):
        self.h.owners({H1: {"chairman": True}, H2: {"chairman": True}})
        for host in (H1, H2):
            result = self._repin(host)
            self.assertFalse(result["ok"])
            self.assertIn("ambiguous", result["error"])
        self.assertEqual(self.h.ssm.sent, [])

    def test_a_dirty_checkout_is_refused_and_never_reported_pinned(self):
        self.h.ssm.repin_clean = False
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertIn("not clean", result["error"])
        self.assertEqual(self._receipt_states(), {"DRIFTED"})
        self.assertNotIn("host#" + H1, self.h.table.items)

    def test_a_runtime_that_resolves_elsewhere_is_refused(self):
        # HEAD is the pin, the checkout is clean, but the Chairman's own otto
        # runtime resolves to another commit.
        self.h.ssm.repin_runtime = "f" * 40
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertIn("runtime does not resolve", result["error"])
        self.assertEqual(self._receipt_states(), {"DRIFTED"})
        self.assertNotIn("host#" + H1, self.h.table.items)

    def test_a_readback_that_omits_the_runtime_or_start_is_refused(self):
        for field in ("runtime_pin", "clean", "previous_head"):
            with self.subTest(field=field):
                original = self.h.ssm.get_command_invocation

                def read(CommandId, InstanceId, _field=field, _original=original):
                    resp = _original(CommandId, InstanceId)
                    data = json.loads(resp["StandardOutputContent"])
                    data.pop(_field, None)
                    return {**resp, "StandardOutputContent": json.dumps(data)}

                self.h.ssm.get_command_invocation = read
                try:
                    result = self._repin()
                finally:
                    self.h.ssm.get_command_invocation = original
                self.assertFalse(result["ok"], field)
                self.assertNotIn("host#" + H1, self.h.table.items)

    def test_the_pin_comes_only_from_the_trusted_parameter(self):
        self.assertEqual(self.h.broker.pin_parameter, handler.APPROVED_PIN_PARAMETER)
        self.h.param.parameters = {"/otto/fleet/somewhere-else": PIN}
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertEqual(self.h.param.reads,
                         [handler.PAUSE_PARAMETER, handler.APPROVED_PIN_PARAMETER])
        self.assertEqual(self.h.ssm.sent, [])

    def test_unauthorized_host_is_refused(self):
        for entry in ({}, {"steward": "otto-a"}, {"protected": True}, {"scheduled": True},
                      {"canary": True}, {"chairman": False}):
            with self.subTest(entry=entry):
                self.h.owners({H1: entry})
                result = self._repin()
                self.assertFalse(result["ok"])
                self.assertIn("not an authorized host", result["error"])
                self.assertEqual(self.h.ssm.sent, [])

    def test_unknown_host_is_refused(self):
        self.h.owners({H2: {"chairman": True}})
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertEqual(self.h.ssm.sent, [])

    def test_unreadable_owners_document_refuses(self):
        self.h.s3.get_object = lambda **kwargs: (_ for _ in ()).throw(RuntimeError("s3"))
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertEqual(self.h.ssm.sent, [])

    def test_unapproved_or_mutable_pin_is_refused(self):
        for value in ("", NOT_A_PIN, "main", "HEAD", "v1.2.3", "0123456",
                      PIN.upper(), PIN + "-dirty", "0" * 39, "0" * 41,
                      PIN + "\n" + "refs/heads/main"):
            with self.subTest(value=value):
                self.h.param.parameters[handler.APPROVED_PIN_PARAMETER] = value
                result = self._repin()
                self.assertFalse(result["ok"], value)
                self.assertIn("immutable 40-hex commit SHA", result["error"])
                self.assertEqual(self.h.ssm.sent, [])

    def test_an_absent_pin_is_refused_rather_than_guessed(self):
        self.h.param.parameters.pop(handler.APPROVED_PIN_PARAMETER)
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertIn("No approved pin", result["error"])
        self.assertEqual(self.h.ssm.sent, [])

    def test_an_unreadable_pin_read_fails_closed(self):
        original = self.h.param.get_parameter

        def read(Name):
            if Name == handler.APPROVED_PIN_PARAMETER:
                raise RuntimeError("ssm is down")
            return original(Name)

        self.h.param.get_parameter = read
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertIn("unreadable", result["error"])
        self.assertEqual(self.h.ssm.sent, [])

    def test_a_caller_supplied_pin_ref_or_command_is_refused_in_full(self):
        for field in sorted(handler.FORBIDDEN_FIELDS):
            with self.subTest(field=field):
                result = self._repin(**{field: PIN})
                self.assertFalse(result["ok"])
                self.assertIn("Unexpected fields", result["error"])
                self.assertEqual(self.h.ssm.sent, [])

    def test_a_caller_can_never_name_a_pin(self):
        for field in ("pin", "sha", "commit", "ref", "branch", "tag", "revision"):
            self.assertIn(field, handler.FORBIDDEN_FIELDS)
        for field in ("pin", "sha", "ref", "force", "dry_run", "approve"):
            with self.subTest(field=field):
                result = self._repin(**{field: PIN})
                self.assertFalse(result["ok"])
                self.assertEqual(self.h.ssm.sent, [])

    def test_the_caller_surface_is_exactly_action_and_host_id(self):
        required, optional = handler.ACTION_SPEC["host-repin"]
        self.assertEqual(required, frozenset({"host_id"}))
        self.assertEqual(optional, frozenset())
        self.assertIn("host-repin", handler.MUTATING_ACTIONS)
        self.assertEqual(handler.validate({"action": "host-repin", "host_id": H1}),
                         "host-repin")

    def test_missing_or_malformed_host_id_is_refused(self):
        self.assertFalse(self.h.call({"action": "host-repin"})["ok"])
        for bad in ("i-deadbeef", "x", "i-" + "1" * 16, "I-" + "1" * 17, H1 + " "):
            with self.subTest(bad=bad):
                self.assertFalse(self.h.call({"action": "host-repin", "host_id": bad})["ok"])
        self.assertEqual(self.h.ssm.sent, [])

    def test_the_kill_switch_blocks_a_repin(self):
        self.h.param.value = "true"
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertIn("paused", result["error"])
        self.assertEqual(self.h.ssm.sent, [])
        self.assertNotIn("pin", self.h.table.items.get("host#" + H1, {}))

    def test_a_host_that_did_not_land_on_the_pin_is_refused(self):
        self.h.ssm.repin_head = "f" * 40
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertIn("did not land on the approved pin", result["error"])
        self.assertEqual(self._receipt_states(), {"UNCHANGED"})
        self.assertNotIn("pin", self.h.table.items.get("host#" + H1, {}))

    def test_a_failed_document_is_a_refusal(self):
        self.h.ssm.status = "Failed"
        result = self._repin()
        self.assertFalse(result["ok"])
        self.assertIn("did not succeed", result["error"])
        self.assertNotIn("REPINNED", self._receipt_states())


# --------------------------------------------------------------------------- #
# Steward / retire_after classification
# --------------------------------------------------------------------------- #

class ClassificationTests(unittest.TestCase):
    def test_vacancy_beats_everything(self):
        entry = {"scheduled": True, "owner_silent": True, "retire_after": 0}
        self.assertEqual(handler.classify(entry, 1000), handler.CLASS_VACANCY)

    def test_scheduled_live(self):
        self.assertEqual(handler.classify({"scheduled": True}, 1000),
                         handler.CLASS_SCHEDULED)
        self.assertEqual(handler.classify({"canary": True}, 1000),
                         handler.CLASS_SCHEDULED)

    def test_overdue(self):
        self.assertEqual(handler.classify({"retire_after": 500}, 1000),
                         handler.CLASS_OVERDUE)

    def test_orphan(self):
        self.assertEqual(handler.classify({}, 1000), handler.CLASS_ORPHAN)

    def test_leased(self):
        self.assertEqual(handler.classify({"active_lease": True}, 1000),
                         handler.CLASS_LEASED)


class RegistryStewardshipTests(unittest.TestCase):
    def test_patch_touches_stewardship_only(self):
        host_id, patch = handler.registry_patch(H1, steward="otto-a", retire_after=123)
        self.assertEqual(host_id, H1)
        self.assertEqual(patch, {"steward": "otto-a", "retire_after": 123})
        self.assertNotIn("owner", patch)  # never clobbers the lease owner

    def test_patch_rejects_bad_steward(self):
        with self.assertRaises(handler.Refused):
            handler.registry_patch(H1, steward="Bad Name!")

    def test_patch_empty_is_refused(self):
        with self.assertRaises(handler.Refused):
            handler.registry_patch(H1)

    def test_lease_owner_field_is_distinct(self):
        self.assertNotEqual(handler.REGISTRY_STEWARD_FIELD, handler.LEASE_OWNER_FIELD)


# --------------------------------------------------------------------------- #
# Inventory / status / receipts
# --------------------------------------------------------------------------- #

class ReadActionTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()

    def test_inventory_numbers_and_enums_only(self):
        self.h.add_host(H1, size=100, state="running")
        self.h.table.put_item({"pk": "host#" + H1, "gib": 100, "state": "FS_GROWN"})
        self.h.owners({H1: {"steward": "otto-a", "retire_after": self.h.t + 10,
                            "branch": "otto/secret-branch", "path": "/home/ec2-user/x"}})
        result = self.h.call({"action": "inventory"})
        self.assertTrue(result["ok"])
        row = result["hosts"][0]
        self.assertEqual(set(row), {"host_id", "state", "volume_gib",
                                    "classification", "scheduled", "canary",
                                    "chairman", "protected", "steward",
                                    "retire_after"})
        self.assertNotIn("branch", row)
        self.assertNotIn("path", row)
        self.assertEqual(row["steward"], "otto-a")
        self.assertEqual(row["state"], "running")
        self.assertEqual(row["volume_gib"], 100)

    def test_inventory_reads_the_live_ec2_fleet(self):
        # The exact regression: a running fleet must not read as empty just
        # because the receipts table (the broker's own registry) is unwritten.
        self.h.add_host(H1, size=100, state="running")
        self.h.add_host(H2, size=50, state="stopped")
        self.h.owners({H1: {"steward": "otto-a", "scheduled": True},
                       H2: {"steward": "otto-b", "protected": True}})
        result = self.h.call({"action": "inventory"})
        self.assertTrue(result["ok"])
        by_id = {row["host_id"]: row for row in result["hosts"]}
        self.assertEqual(set(by_id), {H1, H2})
        self.assertEqual(by_id[H1]["state"], "running")
        self.assertEqual(by_id[H1]["volume_gib"], 100)
        self.assertEqual(by_id[H1]["classification"], handler.CLASS_SCHEDULED)
        self.assertTrue(by_id[H1]["scheduled"])
        self.assertEqual(by_id[H2]["state"], "stopped")
        self.assertEqual(by_id[H2]["volume_gib"], 50)
        self.assertTrue(by_id[H2]["protected"])

    def test_inventory_includes_owner_only_hosts_as_untracked(self):
        self.h.owners({H1: {"protected": True, "branch": "secret", "path": "/raw"}})
        by_id = {r["host_id"]: r for r in self.h.call({"action": "inventory"})["hosts"]}
        self.assertEqual(by_id[H1]["state"], "UNTRACKED")
        self.assertIsNone(by_id[H1]["volume_gib"])
        self.assertTrue(by_id[H1]["protected"])
        self.assertNotIn("branch", by_id[H1])
        self.assertNotIn("path", by_id[H1])

    def test_inventory_ignores_non_instance_owner_keys(self):
        self.h.table.put_item({"pk": "host#" + H1, "gib": 100, "state": "FS_GROWN"})
        self.h.owners({"not-an-instance-id": {"steward": "ignored"}})
        by_id = {r["host_id"]: r for r in self.h.call({"action": "inventory"})["hosts"]}
        self.assertEqual(set(by_id), {H1})

    def test_inventory_excludes_instances_outside_the_fleet_tag(self):
        self.h.add_host(H1)
        self.h.ec2.untagged.add(H1)  # no OmpFleet=astrid tag on EC2
        self.h.owners({})
        self.assertEqual(self.h.call({"action": "inventory"})["hosts"], [])

    def test_inventory_paginates_a_large_fleet(self):
        hosts = ["i-" + ("%017x" % n) for n in range(25)]
        for i, host in enumerate(hosts):
            self.h.add_host(host, size=100 if i % 2 else 50,
                            state="running" if i < 20 else "stopped")
        self.h.ec2.page_size = 7  # force describe_instances NextToken pages
        self.h.owners({host: {"scheduled": i % 2 == 0}
                       for i, host in enumerate(hosts[:20])})
        result = self.h.call({"action": "inventory"})
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["hosts"]), 25)
        by_id = {r["host_id"]: r for r in result["hosts"]}
        self.assertEqual(by_id[hosts[0]]["volume_gib"], 50)
        self.assertEqual(by_id[hosts[1]]["volume_gib"], 100)
        self.assertEqual(by_id[hosts[24]]["state"], "stopped")

    def test_status_counts_the_live_fleet(self):
        for i, host in enumerate((H1, H2, H3)):
            self.h.add_host(host, state="running" if i < 2 else "stopped")
        self.h.owners({H1: {"chairman": True, "scheduled": True},
                       H2: {"protected": True}})
        result = self.h.call({"action": "status"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["hosts_tracked"], 3)
        self.assertEqual(result["states"], {"running": 2, "stopped": 1})
        self.assertEqual(result["breakdown"]["ec2_hosts"], 3)
        self.assertEqual(result["breakdown"]["chairman"], 1)
        self.assertEqual(result["breakdown"]["scheduled"], 1)
        self.assertEqual(result["breakdown"]["protected"], 1)
        # H2 (protected but unscheduled) and H3 (no entry) both classify as
        # orphan candidates; H1 is scheduled, so never a candidate.
        self.assertEqual(result["breakdown"]["orphan_candidates"], 2)
        self.assertIsInstance(result["owners_age_seconds"], int)

    def test_status_reports_caps_and_pause(self):
        result = self.h.call({"action": "status"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["grow_steps_gib"], [50, 100, 150])
        self.assertEqual(result["caps"]["gib_per_month"], 500)
        self.assertFalse(result["paused"])
        self.assertEqual(result["hosts_tracked"], 0)

    def test_status_reports_registry_grow_states(self):
        self.h.table.put_item({"pk": "host#" + H1, "gib": 100, "state": "FS_GROWN"})
        result = self.h.call({"action": "status"})
        self.assertEqual(result["grow_states"], {"FS_GROWN": 1})

    def test_reads_degrade_when_owners_unreachable(self):
        self.h.add_host(H1)
        self.h.s3.get_object = lambda **kwargs: (_ for _ in ()).throw(RuntimeError("s3"))
        inv = self.h.call({"action": "inventory"})
        self.assertTrue(inv["ok"])
        self.assertEqual([r["host_id"] for r in inv["hosts"]], [H1])
        self.assertIsNone(inv["owners_age_seconds"])
        self.assertEqual(inv["hosts"][0]["classification"], handler.CLASS_ORPHAN)

    def test_reads_degrade_when_ec2_unreachable(self):
        self.h.owners({H1: {"scheduled": True}})
        self.h.ec2.describe_instances = lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError("ec2"))
        by_id = {r["host_id"]: r for r in self.h.call({"action": "inventory"})["hosts"]}
        self.assertEqual(by_id[H1]["state"], "UNTRACKED")

    def test_receipts_recorded(self):
        self.h.add_host(H1)
        self.h.call({"action": "expand", "host_id": H1})
        result = self.h.call({"action": "receipts", "host_id": H1})
        states = {r["state"] for r in result["receipts"]}
        self.assertIn("FS_GROWN", states)
        self.assertIn("REQUESTED", states)


class CliWiringTests(unittest.TestCase):
    def test_cli_parser_accepts_all_actions(self):
        import cli
        for action in ("status", "receipts", "inventory"):
            self.assertEqual(cli.build_parser().parse_args([action]).action, action)
        for action in ("expand", "stop-orphan", "host-repin"):
            with self.subTest(action=action):
                args = cli.build_parser().parse_args([action, H1])
                self.assertEqual((args.action, args.host_id), (action, H1))
        self.assertEqual(cli.HOST_ACTIONS, ("expand", "stop-orphan", "host-repin"))

    def test_cli_supplies_nothing_but_action_and_host_id(self):
        import cli
        sent = {}

        class FakeLambda:
            def invoke(self, FunctionName=None, Payload=None):
                sent["function"] = FunctionName
                sent["payload"] = json.loads(Payload.decode())
                return {"Payload": _Body(json.dumps({"ok": True}))}

        original = cli.build_client
        cli.build_client = FakeLambda
        os.environ["OTTO_HOST_OPS_FUNCTION"] = "otto-host-ops"
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                code = cli.main(["host-repin", H1])
        finally:
            cli.build_client = original
            os.environ.pop("OTTO_HOST_OPS_FUNCTION", None)
        self.assertEqual(code, 0)
        self.assertEqual(sent["function"], "otto-host-ops")
        self.assertEqual(sent["payload"], {"action": "host-repin", "host_id": H1})


class CliSystemPythonFallbackTests(unittest.TestCase):
    """``tick-prelude.sh`` shadowing ``python3`` must not break ``otto-host``.

    The prelude prepends the Otto virtualenv's ``bin`` to ``PATH``, so the
    ``python3`` ``/usr/local/bin/otto-host`` resolves raises
    ``ModuleNotFoundError: No module named 'boto3'`` while ``/usr/bin/python3``
    can import it. The CLI re-execs the distro interpreter exactly once, and
    fails closed (exit 3) in every case where it must not.
    """

    VENV_PYTHON = "/opt/otto/venv/bin/python3"

    def setUp(self):
        import cli
        self.cli = cli
        self.calls = []
        self._saved = {
            "build_client": cli.build_client,
            "_execve": cli._execve,
            "SYSTEM_PYTHON": cli.SYSTEM_PYTHON,
            "function": os.environ.get("OTTO_HOST_OPS_FUNCTION"),
            "marker": os.environ.get(cli.REEXEC_MARKER),
        }
        cli._execve = lambda path, args, env: self.calls.append((path, args, env))
        os.environ["OTTO_HOST_OPS_FUNCTION"] = "otto-host-ops"
        os.environ.pop(cli.REEXEC_MARKER, None)

    def tearDown(self):
        self.cli.build_client = self._saved["build_client"]
        self.cli._execve = self._saved["_execve"]
        self.cli.SYSTEM_PYTHON = self._saved["SYSTEM_PYTHON"]
        for name, value in (("OTTO_HOST_OPS_FUNCTION", self._saved["function"]),
                            (self.cli.REEXEC_MARKER, self._saved["marker"])):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def _run(self, err, argv, executable=VENV_PYTHON):
        self.cli.build_client = lambda: (_ for _ in ()).throw(err)
        stderr = io.StringIO()
        with mock.patch.object(sys, "executable", executable), \
                contextlib.redirect_stderr(stderr):
            code = self.cli.main(list(argv))
        return code, stderr.getvalue()

    @staticmethod
    def _missing_boto3():
        return ModuleNotFoundError("No module named 'boto3'", name="boto3")

    def test_reexecs_the_distro_interpreter_when_a_venv_hides_boto3(self):
        code, _ = self._run(self._missing_boto3(), ["stop-orphan", H1])
        self.assertEqual([call[0] for call in self.calls], [self.cli.SYSTEM_PYTHON])
        path, args, env = self.calls[0]
        self.assertEqual(path, "/usr/bin/python3")
        self.assertEqual(args, ["/usr/bin/python3", os.path.abspath(self.cli.__file__),
                                "stop-orphan", H1])
        self.assertEqual(env[self.cli.REEXEC_MARKER], "1")
        self.assertEqual(env["OTTO_HOST_OPS_FUNCTION"], "otto-host-ops")
        # The re-exec carries a copy of the environment: the marker must not
        # leak into this process, which would silently disable a later re-exec.
        self.assertNotIn(self.cli.REEXEC_MARKER, os.environ)
        # ``_execve`` is stubbed here, so ``main`` reaches its fail-closed path;
        # a real exec never returns.
        self.assertEqual(code, 3)

    def test_reexecs_when_only_the_message_names_boto3(self):
        err = ModuleNotFoundError("No module named 'boto3'")
        err.name = None
        self._run(err, ["status"])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][1], ["/usr/bin/python3",
                                            os.path.abspath(self.cli.__file__), "status"])

    def test_reexec_happens_once_only(self):
        os.environ[self.cli.REEXEC_MARKER] = "1"
        code, stderr = self._run(self._missing_boto3(), ["status"])
        self.assertEqual(self.calls, [])
        self.assertEqual(code, 3)
        self.assertIn("transport error: ModuleNotFoundError", stderr)

    def test_no_reexec_when_already_the_distro_interpreter(self):
        code, stderr = self._run(self._missing_boto3(), ["inventory"],
                                 executable=self.cli.SYSTEM_PYTHON)
        self.assertEqual(self.calls, [])
        self.assertEqual(code, 3)
        self.assertIn("No module named 'boto3'", stderr)

    def test_no_reexec_when_the_distro_interpreter_is_absent(self):
        self.cli.SYSTEM_PYTHON = "/nonexistent/bin/python3"
        code, _ = self._run(self._missing_boto3(), ["status"])
        self.assertEqual(self.calls, [])
        self.assertEqual(code, 3)

    def test_no_reexec_for_a_different_missing_module(self):
        code, stderr = self._run(ModuleNotFoundError("No module named 'json'", name="json"),
                                 ["status"])
        self.assertEqual(self.calls, [])
        self.assertEqual(code, 3)
        self.assertIn("transport error: ModuleNotFoundError", stderr)

    def test_no_reexec_for_a_non_import_transport_error(self):
        code, stderr = self._run(RuntimeError("lambda unavailable"), ["status"])
        self.assertEqual(self.calls, [])
        self.assertEqual(code, 3)
        self.assertIn("transport error: RuntimeError: lambda unavailable", stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
