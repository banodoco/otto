"""Deterministic broker for the ``otto-host-ops`` stack.

A caller (the thin ``otto-host`` CLI, or any IAM principal allowed to invoke
this function) may name **only** ``{action, host_id?}``. Every volume size,
shell command, threshold and force flag is fixed in this module and can never
be supplied by the caller, so a prompt-injected request body cannot widen the
broker's authority. Unknown or extra fields are rejected in full, before any
AWS call, and the broker fails closed.

``host-repin`` is the Chairman's own host path and the narrowest action here:
it moves **one authorised host** onto **one approved immutable pin**. The pin
is read from the trusted ``/otto/fleet/approved-pin`` parameter and must be a
full 40-hex commit SHA, so a caller can never name a ref, a branch, a tag, a
short SHA or a command — there is no field for one, and an unknown field is
refused in full. Only the one host a *fresh* owners document marks ``chairman``
is authorised, and the host must read back the pin live on every request: the
checkout head, a clean checkout and the commit the Chairman's runtime resolves
to are all the approved pin, never a cached record of an earlier repin.

Every mutating action (``expand``, ``stop-orphan``, ``host-repin``) refuses
while the ``/otto/fleet/paused`` SSM kill switch exists, and again if its
freshness or cap checks cannot be satisfied. Read actions (``status``,
``receipts``, ``inventory``) never mutate anything.

The module imports nothing beyond the standard library; the boto3 clients are
injected through :class:`Clients` (or any object exposing ``ec2``, ``ssm``,
``table`` and ``ssm_param``), so the entire state machine is exercised offline
with fakes and no network or credentials.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from types import SimpleNamespace

# --------------------------------------------------------------------------- #
# Fixed policy. No caller may supply any of these values.
# --------------------------------------------------------------------------- #

PAUSE_PARAMETER = "/otto/fleet/paused"

RECEIPTS_TABLE = os.environ.get("RECEIPTS_TABLE", "OttoHostReceipts")
OWNERS_BUCKET = os.environ.get("OWNERS_BUCKET", "")
# Kept in lockstep with the OwnersKey CFN default in template.yaml, so a deploy
# that omits OwnersKey reads the same live owners document the fleet writes.
OWNERS_KEY = os.environ.get("OWNERS_KEY", "workspace/otto-controller/fleet-owners.json")

# The fleet's EC2 tag. `status`/`inventory` enumerate instances (and their root
# volumes) by this tag; it is the fleet's source of truth, not the receipts
# table (which only records the broker's own growth reservations).
FLEET_TAG_KEY = "OmpFleet"
FLEET_TAG_VALUE = "astrid"

# Growth is fixed to these exact steps, in order. Nothing else is offered.
GROW_STEPS_GIB = (50, 100, 150)
EXPAND_HIGH_PCT = 90          # >= 90%  -> expand immediately
EXPAND_LOW_PCT = 80           # 80..89% -> require two probes >= 3h apart
PROBE_GAP_SECONDS = 3 * 3600

# Caps.
MAX_STEPS_PER_HOST_WEEK = 1
STEP_WINDOW_SECONDS = 7 * 24 * 3600
MAX_HOSTS_PER_DAY = 3
MAX_GIB_PER_MONTH = 500

# Orphan-stop invariants.
ORPHAN_MAX_PER_DAY = 1
OWNERS_MAX_AGE_SECONDS = 30 * 60
ORPHAN_DOUBLE_SWEEP_SECONDS = 24 * 3600
ORPHAN_MIN_AGE_SECONDS = 24 * 3600

# Pinned SSM documents. The broker may run these three and nothing else.
PROBE_DOCUMENT = "OttoHostProbe"
GROW_DOCUMENT = "OttoHostGrowRoot"
REPIN_DOCUMENT = "OttoHostRepin"

# The one approved pin a repin may move a host onto. The value lives in the
# trusted parameter and never in the request, so a caller names a host and
# nothing else; an absent, unreadable or non-SHA value refuses the action
# rather than guessing a target. Kept in lockstep with the ReadApprovedPin
# ARN in template.yaml.
APPROVED_PIN_PARAMETER = os.environ.get("APPROVED_PIN_PARAMETER", "/otto/fleet/approved-pin")

HOST_ID_RE = re.compile(r"i-[0-9a-f]{17}")
OWNER_ID_RE = re.compile(r"[a-z][a-z0-9-]{0,39}")
# An immutable pin is a full 40-hex commit SHA. A ref, tag, branch, short SHA
# or revision expression is not a pin, and is refused.
PIN_RE = re.compile(r"[0-9a-f]{40}")

# The owners-document flag that authorises exactly one host for host-repin.
AUTHORIZED_HOST_FIELD = "chairman"

# Process names a live host must not be running to count as an orphan.
PROCESS_KEYS = ("ssm", "omp", "codex")

# The caller-supplied surface, per action: (required, optional). Anything else
# is rejected. Mutating actions are also listed in MUTATING_ACTIONS.
ACTION_SPEC = {
    "status": (frozenset(), frozenset()),
    "receipts": (frozenset(), frozenset({"host_id"})),
    "inventory": (frozenset(), frozenset()),
    "expand": (frozenset({"host_id"}), frozenset()),
    "stop-orphan": (frozenset({"host_id"}), frozenset()),
    "host-repin": (frozenset({"host_id"}), frozenset()),
}
MUTATING_ACTIONS = frozenset({"expand", "stop-orphan", "host-repin"})

# Fields a hostile body is most likely to smuggle; named only so the refusal
# message is explicit. Validation rejects *any* unknown field regardless.
FORBIDDEN_FIELDS = frozenset(
    {"size", "gib", "command", "volume_id", "threshold", "force", "grow",
     "params", "arguments", "args", "pin", "sha", "commit", "ref", "branch",
     "tag", "revision"}
)

# --------------------------------------------------------------------------- #
# Registry stewardship schema.
#
# Stewardship is deliberately separate from the lease `owner` field the fleet
# controller writes: a lease refresh must never overwrite who is accountable
# for the host. These constants are the single home for the field names.
# --------------------------------------------------------------------------- #

REGISTRY_STEWARD_FIELD = "steward"
REGISTRY_RETIRE_FIELD = "retire_after"
LEASE_OWNER_FIELD = "owner"

# Classification outcomes (enums only; nothing raw ever leaves `inventory`).
CLASS_SCHEDULED = "scheduled"
CLASS_VACANCY = "vacancy"
CLASS_OVERDUE = "overdue"
CLASS_LEASED = "leased"
CLASS_ORPHAN = "orphan"


class Refused(Exception):
    """A policy refusal. The broker returns ``ok: False`` with this message."""


def _utc_day(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def _utc_month(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m")


def _is_parameter_missing(err):
    """True when ``err`` is SSM's ParameterNotFound (or its fake equivalent)."""
    try:
        from botocore.exceptions import ParameterNotFound
    except Exception:
        ParameterNotFound = ()  # type: ignore[assignment]
    if ParameterNotFound and isinstance(err, ParameterNotFound):
        return True
    return type(err).__name__ in ("ParameterNotFound", "_Missing")


def _is_invocation_missing(err):
    """True when SSM has not yet registered the command invocation.

    ``send_command`` returns before the invocation is visible to
    ``get_command_invocation``; the first poll therefore often raises
    ``InvocationDoesNotExist``. That is expected, not a failure, so the poll
    below retries instead of surfacing it.
    """
    response = getattr(err, "response", None)
    code = (response.get("Error") or {}).get("Code") if isinstance(response, dict) else None
    return code == "InvocationDoesNotExist" or type(err).__name__ == "InvocationDoesNotExist"


def validate(event):
    """Return the action name, or raise :class:`Refused` (fail closed)."""
    if not isinstance(event, dict) or not all(isinstance(k, str) for k in event):
        raise Refused("Expected a JSON object with string keys")
    action = event.get("action")
    if not isinstance(action, str) or action not in ACTION_SPEC:
        raise Refused("Unknown action")
    required, optional = ACTION_SPEC[action]
    allowed = {"action"} | required | optional
    extra = set(event) - allowed
    if extra:
        raise Refused("Unexpected fields: " + ",".join(sorted(extra)))
    missing = required - set(event)
    if missing:
        raise Refused("Missing required fields: " + ",".join(sorted(missing)))
    for value in event.values():
        if not isinstance(value, str):
            raise Refused("Expected string field values")
    if "host_id" in event and not HOST_ID_RE.fullmatch(event["host_id"]):
        raise Refused("Invalid instance ID")
    return action


def classify(entry, now):
    """Classify a registry entry using steward/retire_after fields only.

    ``vacancy`` wins over everything: a scheduled or canary host whose steward
    has gone silent is never stopped, only reported.
    """
    entry = entry or {}
    scheduled = bool(entry.get("scheduled") or entry.get("canary"))
    if scheduled:
        return CLASS_VACANCY if entry.get("owner_silent") else CLASS_SCHEDULED
    retire_after = entry.get(REGISTRY_RETIRE_FIELD)
    if retire_after is not None and now >= int(retire_after):
        return CLASS_OVERDUE
    if entry.get("active_lease"):
        return CLASS_LEASED
    return CLASS_ORPHAN


def registry_patch(host_id, *, steward=None, retire_after=None, owner_silent=None):
    """Build an update for the Registry item that touches stewardship only.

    Never writes :data:`LEASE_OWNER_FIELD`, so a concurrent lease refresh by
    the fleet controller cannot clobber ``steward`` / ``retire_after``.
    Returns ``(host_id, patch_dict)`` where ``patch_dict`` holds only the
    stewardship fields that were provided.
    """
    if not HOST_ID_RE.fullmatch(host_id):
        raise Refused("Invalid instance ID")
    patch = {}
    if steward is not None:
        if not OWNER_ID_RE.fullmatch(steward):
            raise Refused("Invalid steward")
        patch[REGISTRY_STEWARD_FIELD] = steward
    if retire_after is not None:
        patch[REGISTRY_RETIRE_FIELD] = int(retire_after)
    if owner_silent is not None:
        patch["owner_silent"] = bool(owner_silent)
    if not patch:
        raise Refused("No stewardship fields to write")
    return host_id, patch


class Clients(SimpleNamespace):
    """The injectable client seam.

    Production builds real boto3 clients; tests pass fakes exposing the same
    small surface. ``table`` is a boto3 DynamoDB ``Table`` resource; ``ssm``
    and ``ec2`` are low-level boto3 clients; ``ssm_param`` reads the kill
    switch; ``s3`` (optional) reads the owners document.
    """

    @classmethod
    def build(cls, region=None):
        import boto3  # imported lazily so tests need no boto3/creds

        region = region or os.environ.get("AWS_REGION", "us-east-1")
        session = boto3.session.Session()
        table = session.resource("dynamodb", region_name=region).Table(RECEIPTS_TABLE)
        return cls(
            ec2=session.client("ec2", region_name=region),
            ssm=session.client("ssm", region_name=region),
            s3=session.client("s3", region_name=region),
            ssm_param=session.client("ssm", region_name=region),
            table=table,
        )


class Store:
    """Thin wrapper over the receipts/reservations DynamoDB table."""

    def __init__(self, table):
        self.table = table

    def get(self, pk):
        return self.table.get_item(Key={"pk": pk}).get("Item")

    def put(self, item):
        self.table.put_item(Item=item)

    def prefix(self, prefix):
        items = list(self.table.scan().get("Items", []))
        return [i for i in items if str(i.get("pk", "")).startswith(prefix)]


class Broker:
    """The whole policy state machine, deterministic under injected clients."""

    def __init__(self, clients, *, now=None, owners_bucket=None, owners_key=None,
                 pin_parameter=None, probe_attempts=15, probe_poll_seconds=2.0):
        self.clients = clients
        self.ec2 = clients.ec2
        self.ssm = clients.ssm
        self.store = Store(clients.table)
        self.owners_bucket = owners_bucket if owners_bucket is not None else OWNERS_BUCKET
        self.owners_key = owners_key or OWNERS_KEY
        self.pin_parameter = pin_parameter or APPROVED_PIN_PARAMETER
        self._now = now or (lambda: int(time.time()))
        # Bounded polling for the pinned SSM documents: up to ~28s, well inside
        # the function's 60s timeout and the documents' 90s TimeoutSeconds.
        self.probe_attempts = probe_attempts
        self.probe_poll_seconds = probe_poll_seconds

    # ---- kill switch ----------------------------------------------------- #

    def _paused(self):
        """True when the kill switch is set to a truthy value.

        The parameter is created ``false`` by the stack; flipping it to
        ``true`` (or ``1``/``yes``/``on``) pauses every mutating action. An
        absent parameter is off, but a *failed read* is paused, so a broken
        switch can never authorise a mutation.
        """
        try:
            resp = self.clients.ssm_param.get_parameter(Name=PAUSE_PARAMETER)
        except Exception as err:
            return not _is_parameter_missing(err)
        value = str(resp.get("Parameter", {}).get("Value", "")).strip().lower()
        return value not in ("", "false", "0", "no", "off")

    # ---- store helpers --------------------------------------------------- #

    def _host_item(self, host_id):
        return self.store.get("host#" + host_id) or {"pk": "host#" + host_id}

    def _save_host(self, host_id, **attrs):
        item = self._host_item(host_id)
        item.update(attrs)
        self.store.put(item)
        return item

    def _receipt(self, host_id, action, state, **extra):
        ts = self._now()
        item = {"pk": "receipt#%s#%s#%s" % (host_id, action, state),
                "host_id": host_id, "action": action, "state": state, "ts": ts}
        item.update(extra)
        self.store.put(item)

    # ---- AWS helpers ----------------------------------------------------- #

    def _attached_volume(self, host_id):
        resp = self.ec2.describe_volumes(
            Filters=[{"Name": "attachment.instance-id", "Values": [host_id]}])
        volumes = resp.get("Volumes", [])
        if not volumes:
            return None
        vol = volumes[0]
        return {"volume_id": vol["VolumeId"], "size": int(vol["Size"]),
                "device": (vol.get("Attachments") or [{}])[0].get("Device")}

    def _launch_time(self, host_id):
        resp = self.ec2.describe_instances(InstanceIds=[host_id])
        for reservation in resp.get("Reservations", []):
            for inst in reservation.get("Instances", []):
                if inst["InstanceId"] == host_id:
                    lt = inst.get("LaunchTime")
                    if isinstance(lt, int):
                        return lt
                    return int(lt.timestamp())
        raise Refused("Instance not found in this fleet")

    def _run_document(self, name, host_id, parameters=None):
        call = {"DocumentName": name, "InstanceIds": [host_id], "TimeoutSeconds": 90}
        if parameters:
            # The document's own parameters are fixed in this module: a caller
            # can never supply one.
            call["Parameters"] = {k: list(v) for k, v in parameters.items()}
        sent = self.ssm.send_command(**call)
        command_id = sent["Command"]["CommandId"]
        attempts = max(1, self.probe_attempts)
        # Poll until the invocation is both visible and terminal. The first
        # poll routinely races SSM's eventual consistency, so we never treat a
        # missing invocation as a verdict.
        for attempt in range(attempts):
            try:
                last = self.ssm.get_command_invocation(CommandId=command_id,
                                                       InstanceId=host_id)
            except Exception as err:
                if not _is_invocation_missing(err):
                    raise
                last = None
            if last is not None:
                status = last.get("Status")
                if status in ("Success", "Failed", "TimedOut", "Cancelled"):
                    if status != "Success":
                        raise Refused("%s did not succeed: %s" % (name, status))
                    return json.loads(last.get("StandardOutputContent") or "{}")
            if attempt + 1 < attempts:
                time.sleep(self.probe_poll_seconds)
        raise Refused("%s not complete (retry)" % name)

    def _probe(self, host_id):
        """Return the pinned probe's compact JSON. Counts and enums only."""
        data = self._run_document(PROBE_DOCUMENT, host_id)
        procs = data.get("processes") or {}
        return {
            "disk_used_pct": int(data.get("disk_used_pct", 0)),
            "dirty_worktrees": int(data.get("dirty_worktrees", 0)),
            "unpushed_worktrees": int(data.get("unpushed_worktrees", 0)),
            "processes": {k: bool(procs.get(k)) for k in PROCESS_KEYS},
            "active_lease": bool(data.get("active_lease")),
        }

    # ---- live fleet ------------------------------------------------------ #

    @staticmethod
    def _launch_ts(value):
        if value is None:
            return None
        if isinstance(value, int):
            return value
        return int(value.timestamp())

    def _paginate(self, method, **kwargs):
        """Yield every page of a paginated ``describe_*`` call."""
        token = None
        while True:
            call = dict(kwargs)
            if token:
                call["NextToken"] = token
            resp = method(**call)
            yield resp
            token = resp.get("NextToken")
            if not token:
                return

    def _fleet_tag_filter(self):
        return [{"Name": "tag:" + FLEET_TAG_KEY, "Values": [FLEET_TAG_VALUE]}]

    def _fleet_instances(self):
        """Every live ``OmpFleet=astrid`` instance: state + root-volume GiB.

        EC2 is the source of truth for *which* hosts exist. Reading only the
        receipts table reported an empty fleet (``hosts: []``) because nothing
        populates it; enumerating EC2 by the fleet tag fixes that. Only the
        instance id, its state enum and the attached volume size are returned.
        """
        instances = {}
        for resp in self._paginate(self.ec2.describe_instances,
                                   Filters=self._fleet_tag_filter()):
            for reservation in resp.get("Reservations", []):
                for inst in reservation.get("Instances", []):
                    iid = inst.get("InstanceId")
                    if not iid:
                        continue
                    state = (inst.get("State") or {}).get("Name") or "unknown"
                    instances[iid] = {
                        "state": str(state).lower(),
                        "launch": self._launch_ts(inst.get("LaunchTime")),
                    }
        sizes = self._fleet_volume_gib()
        for iid, inst in instances.items():
            inst["volume_gib"] = sizes.get(iid)
        return instances

    def _fleet_volume_gib(self):
        """Map instance id -> attached root-volume size (GiB) for the fleet."""
        sizes = {}
        for resp in self._paginate(self.ec2.describe_volumes,
                                   Filters=self._fleet_tag_filter()):
            for vol in resp.get("Volumes", []):
                size = vol.get("Size")
                if size is None:
                    continue
                for att in vol.get("Attachments") or []:
                    iid = att.get("InstanceId")
                    if iid and iid not in sizes:
                        sizes[iid] = int(size)
        return sizes

    def _fleet_safe(self):
        """Fleet enumeration for read actions; degrade instead of failing."""
        try:
            return self._fleet_instances()
        except Exception:
            return {}

    def _tracked_hosts(self):
        """The broker's own registry items, keyed by host id."""
        tracked = {}
        for host in self.store.prefix("host#"):
            tracked[str(host["pk"]).split("#", 1)[1]] = host
        return tracked

    def _owners_read(self):
        """Owners document plus age for read actions.

        Unlike the mutating actions, a read must still describe the fleet when
        the owners document is unreachable or unstamped, so this degrades to
        ``({}, None)`` rather than failing closed.
        """
        try:
            owners = self._owners()
        except Exception:
            return {}, None
        if not isinstance(owners, dict):
            return {}, None
        try:
            return owners, self._owners_age(owners)
        except Refused:
            return owners, None

    def _fleet_rows(self, owners, now, fleet, tracked):
        """One compact row per host: numbers, enums and steward flags only.

        The union of live EC2 instances, the broker's registry items and the
        owners document is the fleet; nothing raw (file, path or branch name)
        ever leaves here.
        """
        owner_hosts = owners.get("hosts")
        owner_hosts = owner_hosts if isinstance(owner_hosts, dict) else {}
        host_ids = set(fleet) | set(tracked)
        host_ids |= {hid for hid in owner_hosts
                     if isinstance(hid, str) and HOST_ID_RE.fullmatch(hid)}
        rows = []
        for host_id in sorted(host_ids):
            inst = fleet.get(host_id)
            raw_entry = owner_hosts.get(host_id)
            entry = raw_entry if isinstance(raw_entry, dict) else {}
            rows.append({
                "host_id": host_id,
                "state": inst["state"] if inst else "UNTRACKED",
                "volume_gib": inst.get("volume_gib") if inst else None,
                "classification": classify(entry, now),
                "scheduled": bool(entry.get("scheduled")),
                "canary": bool(entry.get("canary")),
                "chairman": bool(entry.get(AUTHORIZED_HOST_FIELD)),
                "protected": bool(entry.get("protected")),
                REGISTRY_STEWARD_FIELD: entry.get(REGISTRY_STEWARD_FIELD),
                REGISTRY_RETIRE_FIELD: entry.get(REGISTRY_RETIRE_FIELD),
            })
        return rows

    # ---- owners document ------------------------------------------------- #

    def _owners(self):
        obj = self.clients.s3.get_object(Bucket=self.owners_bucket, Key=self.owners_key)
        return json.loads(obj["Body"].read() if hasattr(obj["Body"], "read") else obj["Body"])

    def _owners_age(self, owners):
        updated = owners.get("updated")
        if updated is None:
            raise Refused("Owners document has no timestamp")
        return self._now() - int(updated)

    # ==================================================================== #
    # Actions
    # ==================================================================== #

    def status(self, _event):
        owners, age = self._owners_read()
        now = self._now()
        tracked = self._tracked_hosts()
        fleet = self._fleet_safe()
        rows = self._fleet_rows(owners, now, fleet, tracked)

        by_state = {}
        for row in rows:
            by_state[row["state"]] = by_state.get(row["state"], 0) + 1

        by_class = {}
        for row in rows:
            by_class[row["classification"]] = by_class.get(row["classification"], 0) + 1

        grow_states = {}
        for host in tracked.values():
            state = host.get("state", "UNKNOWN")
            grow_states[state] = grow_states.get(state, 0) + 1

        return {
            "paused": self._paused(),
            "hosts_tracked": len(rows),
            "owners_age_seconds": age,
            "states": by_state,
            "breakdown": {
                "ec2_hosts": len(fleet),
                "scheduled": sum(1 for r in rows if r["scheduled"]),
                "canary": sum(1 for r in rows if r["canary"]),
                "chairman": sum(1 for r in rows if r["chairman"]),
                "protected": sum(1 for r in rows if r["protected"]),
                "orphan_candidates": by_class.get(CLASS_ORPHAN, 0),
                "by_classification": by_class,
            },
            "grow_states": grow_states,
            "grow_steps_gib": list(GROW_STEPS_GIB),
            "caps": {
                "steps_per_host_week": MAX_STEPS_PER_HOST_WEEK,
                "hosts_per_day": MAX_HOSTS_PER_DAY,
                "gib_per_month": MAX_GIB_PER_MONTH,
                "orphan_stops_per_day": ORPHAN_MAX_PER_DAY,
            },
        }

    def receipts(self, event):
        host_id = event.get("host_id")
        prefix = "receipt#" + host_id + "#" if host_id else "receipt#"
        items = self.store.prefix(prefix)
        items.sort(key=lambda i: int(i.get("ts", 0)), reverse=True)
        return {"receipts": [
            {k: v for k, v in i.items() if k != "pk"} for i in items[:100]]}

    def inventory(self, _event):
        """Numbers and enums only — never a raw file, path or branch name."""
        owners, age = self._owners_read()
        now = self._now()
        tracked = self._tracked_hosts()
        fleet = self._fleet_safe()
        rows = self._fleet_rows(owners, now, fleet, tracked)
        return {"hosts": rows, "owners_age_seconds": age}

    # ---- expand ---------------------------------------------------------- #

    def expand(self, event):
        host_id = event["host_id"]
        volume = self._attached_volume(host_id)
        if volume is None:
            raise Refused("No attached volume for this host")
        gib = volume["size"]
        host = self._host_item(host_id)
        state = host.get("state")
        recorded_target = host.get("target_gib")

        # Already at the top step.
        if gib >= GROW_STEPS_GIB[-1]:
            if state == "VOLUME_GROWN":
                return self._grow_fs(host_id, GROW_STEPS_GIB[-1])
            return {"host_id": host_id, "disk_gib": gib, "expanded": False,
                    "state": "MAX", "reason": "already at 150 GiB"}

        # Resume an in-flight step. The reservation is written before
        # ModifyVolume, so this never buys a second step.
        if state in ("REQUESTED", "VOLUME_GROWN") and recorded_target is not None:
            recorded_target = int(recorded_target)
            if recorded_target > gib:
                return self._finish_volume(host_id, volume, recorded_target)
            if recorded_target == gib:
                if state == "REQUESTED":
                    self._save_host(host_id, state="VOLUME_GROWN", state_ts=self._now())
                    self._receipt(host_id, "expand", "VOLUME_GROWN",
                                  target_gib=recorded_target)
                return self._grow_fs(host_id, recorded_target)

        if gib not in GROW_STEPS_GIB:
            raise Refused("Unexpected volume size %d GiB; refusing to grow" % gib)
        target = GROW_STEPS_GIB[GROW_STEPS_GIB.index(gib) + 1]

        # A brand-new step. First, the usage gate.
        probe = self._probe(host_id)
        pct = probe["disk_used_pct"]
        gate = self._usage_gate(host, pct)
        if gate["outcome"] == "recorded":
            self._save_host(host_id, probes=gate["probes"])
            self._receipt(host_id, "expand", "AWAITING_PROBE", usage_pct=pct)
            return {"host_id": host_id, "expanded": False, "disk_gib": gib,
                    "state": "AWAITING_PROBE", "usage_pct": pct,
                    "next_eligible_after": gate["next_eligible_after"]}
        if gate["outcome"] == "below":
            raise Refused("Usage %d%% is below %d%%; no expansion" % (pct, EXPAND_LOW_PCT))

        self._check_caps(host, host_id)

        # Reservation is written BEFORE ModifyVolume, so a retry resumes the
        # same step rather than counting a new one.
        self._save_host(host_id, gib=gib, target_gib=target, state="REQUESTED",
                        state_ts=self._now(), last_step_ts=self._now())
        self._consume_caps(host_id, target - gib)
        self._receipt(host_id, "expand", "REQUESTED", target_gib=target, usage_pct=pct)
        return self._finish_volume(host_id, volume, target)

    def _usage_gate(self, host, pct):
        now = self._now()
        probes = list(host.get("probes") or [])
        if pct >= EXPAND_HIGH_PCT:
            return {"outcome": "immediate", "probes": probes}
        if EXPAND_LOW_PCT <= pct < EXPAND_HIGH_PCT:
            eligible = any(
                EXPAND_LOW_PCT <= int(p.get("pct", 0)) < EXPAND_HIGH_PCT
                and now - int(p.get("ts", 0)) >= PROBE_GAP_SECONDS
                for p in probes)
            probes = [p for p in probes
                      if now - int(p.get("ts", 0)) <= STEP_WINDOW_SECONDS]
            probes.append({"ts": now, "pct": pct})
            if eligible:
                return {"outcome": "immediate", "probes": probes}
            return {"outcome": "recorded", "probes": probes,
                    "next_eligible_after": now + PROBE_GAP_SECONDS}
        return {"outcome": "below", "probes": probes}

    def _check_caps(self, host, host_id):
        now = self._now()
        last = host.get("last_step_ts")
        if last is not None and now - int(last) < STEP_WINDOW_SECONDS:
            raise Refused("One growth step per host per 7 days already used")

        day = self.store.get("expand_day#" + _utc_day(now)) or {}
        hosts_today = set(day.get("hosts") or [])
        if host_id not in hosts_today and len(hosts_today) >= MAX_HOSTS_PER_DAY:
            raise Refused("Three hosts per day already expanded")

        month = self.store.get("gib_month#" + _utc_month(now)) or {}
        if int(month.get("gib", 0)) >= MAX_GIB_PER_MONTH:
            raise Refused("Monthly growth budget of 500 GiB already spent")

    def _consume_caps(self, host_id, delta_gib):
        now = self._now()
        day_key = "expand_day#" + _utc_day(now)
        day = self.store.get(day_key) or {"pk": day_key, "hosts": []}
        hosts = set(day.get("hosts") or [])
        hosts.add(host_id)
        day["hosts"] = sorted(hosts)
        self.store.put(day)

        month_key = "gib_month#" + _utc_month(now)
        month = self.store.get(month_key) or {"pk": month_key, "gib": 0}
        month["gib"] = int(month.get("gib", 0)) + int(delta_gib)
        self.store.put(month)

    def _finish_volume(self, host_id, volume, target):
        vol_id = volume["volume_id"]
        existing = self._attached_volume(host_id)
        if existing and existing["size"] >= target:
            self._save_host(host_id, gib=target, state="VOLUME_GROWN",
                            state_ts=self._now())
            self._receipt(host_id, "expand", "VOLUME_GROWN", target_gib=target)
            return self._grow_fs(host_id, target)
        self.ec2.modify_volume(VolumeId=vol_id, Size=target)
        self._save_host(host_id, gib=volume["size"], target_gib=target,
                        state="VOLUME_GROWN", state_ts=self._now())
        self._receipt(host_id, "expand", "VOLUME_GROWN", target_gib=target)
        return self._grow_fs(host_id, target)

    def _grow_fs(self, host_id, target):
        result = self._run_document(GROW_DOCUMENT, host_id)
        self._save_host(host_id, gib=target, target_gib=target, state="FS_GROWN",
                        state_ts=self._now())
        self._receipt(host_id, "expand", "FS_GROWN", target_gib=target)
        return {"host_id": host_id, "expanded": True, "disk_gib": target,
                "state": "FS_GROWN", "gd_gib": int(result.get("df_gib", target))}

    # ---- stop-orphan ----------------------------------------------------- #

    def stop_orphan(self, event):
        host_id = event["host_id"]
        now = self._now()

        owners = self._owners()
        age = self._owners_age(owners)
        if age > OWNERS_MAX_AGE_SECONDS:
            raise Refused("fleet-owners.json is %ds old (>30m); refusing to sweep" % age)

        stop_day = self.store.get("stop_day#" + _utc_day(now)) or {}
        if int(stop_day.get("count", 0)) >= ORPHAN_MAX_PER_DAY:
            raise Refused("One orphan stop per day already used")

        entry = (owners.get("hosts") or {}).get(host_id, {})

        # Protections that never stop, only classify.
        if entry.get("chairman"):
            raise Refused("Refusing: this is the Chairman's own host")
        if entry.get("protected"):
            raise Refused("Refusing: host is marked protected")
        if entry.get("scheduled") or entry.get("canary"):
            self._receipt(host_id, "stop-orphan", "VACANCY")
            return {"host_id": host_id, "stopped": False,
                    "classification": CLASS_VACANCY,
                    "reason": "scheduled host with silent owner is a vacancy"}

        launch = self._launch_time(host_id)
        if now - launch < ORPHAN_MIN_AGE_SECONDS:
            raise Refused("Host is younger than 24h; not an orphan")

        probe = self._probe(host_id)
        if probe["active_lease"]:
            raise Refused("Host holds an active lease")
        live = [name for name, on in probe["processes"].items() if on]
        if live:
            raise Refused("Host is running: " + ",".join(sorted(live)))
        if probe["dirty_worktrees"] or probe["unpushed_worktrees"]:
            raise Refused("Host has dirty or unpushed worktrees")

        # Every check passed. Require a second identical sweep >= 24h later.
        host = self._host_item(host_id)
        first = host.get("stop_first_ts")
        if first is None or now - int(first) < ORPHAN_DOUBLE_SWEEP_SECONDS:
            self._save_host(host_id, stop_first_ts=now, stop_first_ok=True)
            self._receipt(host_id, "stop-orphan", "AWAITING_SECOND_SWEEP")
            return {"host_id": host_id, "stopped": False,
                    "classification": CLASS_ORPHAN,
                    "reason": "all checks passed; awaiting second sweep >= 24h",
                    "next_eligible_after": int(first or now) + ORPHAN_DOUBLE_SWEEP_SECONDS}

        self.ec2.stop_instances(InstanceIds=[host_id])
        stop_day_key = "stop_day#" + _utc_day(now)
        stop_day.update({"pk": stop_day_key, "count": int(stop_day.get("count", 0)) + 1})
        self.store.put(stop_day)
        self._save_host(host_id, state="STOPPED", state_ts=now)
        self._receipt(host_id, "stop-orphan", "STOPPED")
        return {"host_id": host_id, "stopped": True,
                "classification": CLASS_ORPHAN, "state": "STOPPED"}

    # ---- host-repin ------------------------------------------------------ #

    def _approved_pin(self):
        """The one approved immutable pin, or raise (fail closed).

        The pin is read from the trusted parameter and nowhere else: an absent
        parameter, an unreadable one, or a value that is not a full 40-hex
        commit SHA refuses the action, so a repin can never follow a moving ref.
        """
        try:
            resp = self.clients.ssm_param.get_parameter(Name=self.pin_parameter)
        except Exception as err:
            if _is_parameter_missing(err):
                raise Refused("No approved pin at %s; refusing to repin"
                              % self.pin_parameter)
            raise Refused("Approved pin unreadable (%s); refusing to repin"
                          % type(err).__name__)
        value = str((resp or {}).get("Parameter", {}).get("Value", "")).strip()
        if not PIN_RE.fullmatch(value):
            raise Refused("Approved pin is not an immutable 40-hex commit SHA")
        return value

    def _authorized_host(self, host_id):
        """The host's owners entry from a fresh read, or raise.

        A repin is the Chairman's own host path, so exactly one host is
        authorised: the one host the owners document marks ``chairman``. The
        document is read now and must be as fresh as an orphan sweep demands
        (:data:`OWNERS_MAX_AGE_SECONDS`) — a stale or unstamped mark is never
        enough to move a host. Every other host — leased, scheduled, protected,
        untracked or simply unknown — is refused; so is an unreadable document,
        and so is an ambiguous one that marks more than one host ``chairman``.
        """
        owners = self._owners()
        age = self._owners_age(owners)
        if age > OWNERS_MAX_AGE_SECONDS or age < -OWNERS_MAX_AGE_SECONDS:
            raise Refused("fleet-owners.json is %ds old (not within 30m); refusing to repin" % age)
        hosts = owners.get("hosts")
        hosts = hosts if isinstance(hosts, dict) else {}
        marked = sorted(name for name, entry in hosts.items()
                        if isinstance(entry, dict)
                        and entry.get(AUTHORIZED_HOST_FIELD) is True)
        if len(marked) > 1:
            raise Refused("Refusing: fleet-owners.json marks %d hosts as the Chairman's; "
                          "ownership is ambiguous" % len(marked))
        if marked != [host_id]:
            raise Refused("Refusing: %s is not an authorized host for host-repin"
                          % host_id)
        return hosts[host_id]

    def host_repin(self, event):
        """Move one authorised host onto the one approved immutable pin.

        The caller names a host and nothing else: the pin, the pinned document
        and the command it runs all live in this module. Nothing is taken from
        a cache: the owners mark is read fresh, and the pinned document runs on
        every request — including when the host may already be at the pin — and
        reads back, live on the host, the checkout head, that the checkout is
        clean, and the commit the Chairman's own otto runtime resolves to. The
        action reports ``PINNED`` or ``REPINNED`` only when all three are the
        approved pin, so it can never claim a pin the host does not run.
        """
        host_id = event["host_id"]
        pin = self._approved_pin()
        self._authorized_host(host_id)

        result = self._run_document(REPIN_DOCUMENT, host_id, parameters={"pin": [pin]})
        head = str(result.get("head") or "")
        runtime = str(result.get("runtime_pin") or "")
        previous = str(result.get("previous_head") or "")
        if head != pin:
            self._receipt(host_id, "host-repin", "UNCHANGED", pin=pin, head=head)
            raise Refused("Host did not land on the approved pin")
        if result.get("clean") is not True or runtime != pin:
            self._receipt(host_id, "host-repin", "DRIFTED", pin=pin, head=head,
                          runtime_pin=runtime, clean=result.get("clean") is True)
            raise Refused("Host runtime does not resolve to the approved pin "
                          "or its checkout is not clean")
        if not PIN_RE.fullmatch(previous):
            raise Refused("Host did not report the head it started from")

        repinned = previous != pin
        state = "REPINNED" if repinned else "PINNED"
        self._save_host(host_id, pin=pin, state=state, state_ts=self._now())
        self._receipt(host_id, "host-repin", state, pin=pin)
        return {"host_id": host_id, "repinned": repinned, "pin": pin, "state": state,
                "reason": ("moved onto the approved pin" if repinned else
                           "read back live: already at the approved pin")}


# --------------------------------------------------------------------------- #
# Lambda entry point
# --------------------------------------------------------------------------- #

def handler(event, context=None, clients=None, broker=None):
    """Dispatch one request. Never raises: policy refusals come back as JSON."""
    try:
        action = validate(event)
        active = broker or Broker(clients or Clients.build())
        if action in MUTATING_ACTIONS and active._paused():
            return {"ok": False, "error": "Fleet paused by kill switch %s" % PAUSE_PARAMETER}
        result = getattr(active, action.replace("-", "_"))(event)
        return {"ok": True, "action": action, **result}
    except Refused as err:
        return {"ok": False, "error": str(err)}
    except Exception as err:  # never leak a stack trace or a credential
        return {"ok": False, "error": "%s: %s" % (type(err).__name__, err)}
