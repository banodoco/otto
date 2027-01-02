"""``python -m deploy.aws.controller.tick`` — one scheduled wake on one fleet host.

A thin adapter between the Otto controller and the existing AWS fleet driver. It
holds no scheduler, no second fleet client and no copy of any other system's
code: it resolves the route (:mod:`otto.runtime.routing`), renders the canonical
brief (:mod:`otto.runtime.brief`), drives the fleet through
:class:`deploy.aws.driver.ec2_fleet_transport.Ec2FleetTransport`, and records the
outcome in :mod:`otto.adherence`'s append-only store.

One invocation is one durable wake, in this order:

1. verify the shipped bundle on disk (the Step 0 prelude's pinned digest, the
   overlay's pin file, and the prelude's own ``G=`` line agreeing with it);
2. take the per-host lock and resolve any **earlier persisted intent** on that
   host — this wake's own (recovery) and everyone else's (a blocker);
3. check the host's status, start it **only if it is an allowed scheduled
   target**, and wait until it is ready;
4. persist the intent — including the job id and the exact request — **before**
   submitting, then submit with the fleet workspace ``home`` (an astrid wake
   enters its checkout through Step 0, never through the fleet workspace);
5. poll to a terminal state, read the host's own evidence, record adherence, and
   apply the stay-warm policy.

A restart re-attaches by job id, never by repeating a run request. A refusal
the fleet gives *before* it reserves the job id proves nothing was sent;
anything else (a timeout, a lost reply,
``Unconfirmed submission``) may have launched, keeps the intent and is reported
``unknown`` — never silently resubmitted as new work.

Contract with the controller
----------------------------

Environment (flags win where both exist): ``OTTO_SLOT_OB`` (the slot
obligation the wake answers), ``OTTO_CONTROLLER_INTENT_ID`` (the idempotency
key), ``OTTO_CONTROLLER_JOB_ID`` (the 32-hex fleet job id; derived from the
intent id when absent), ``OTTO_CONTROLLER_TIMEOUT_SECONDS`` (the total wall
budget), ``OTTO_CONTROLLER_ADOPT_ONLY=1`` (never submit; poll the named job to a
terminal state) and ``OTTO_CONTROLLER_COMMAND_ID`` (the fleet command to adopt
when no local intent knows it).

Exactly one redacted JSON receipt is printed on stdout; every log line goes to
stderr. ``status`` and the exit code:

==========  ====  ==========================================================
status      exit  meaning
==========  ====  ==========================================================
ok          0     the job reached a terminal state and passed (or a dry run)
failed      3     the job ran and did not pass (``outcome: red``)
failed      4     refused before sending, or confirmed absent during adoption
unknown     1     a submission may exist, or the poll gave up: re-run with the
                  same intent id, never as new work
deferred    75    PROVEN non-launch (host busy, another job in flight, fleet
                  refused before reserving the id, host not ready): retry later
==========  ====  ==========================================================

A usage error exits ``2`` with ``outcome: usage``.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import traceback
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from deploy.aws.driver.ec2_cli import DRAIN_MARGIN_SECONDS, TERMINAL_STATES
from deploy.aws.driver.ec2_fleet_transport import (
    INSTANCE_ID_PATTERN,
    JOB_ID_PATTERN,
    MAX_MINUTES,
    MIN_MINUTES,
    PROMPT_LIMIT_BYTES,
    TOOL_MODES,
    Ec2FleetConfig,
    Ec2FleetTransport,
    FleetError,
    FleetRefused,
    ValidationError,
)
from otto import adherence as adherence_mod
from otto.bootstrap.composition import compose
from otto.core.tool_readiness import RUN_ON_FIELDS, TOOL_READINESS_MAX_AGE, digest as tool_digest
from otto.packs.boards.checkin import CHECK_IN, parse_checkin
from otto.runtime import allocation as allocation_mod
from otto.runtime import brief as brief_mod
from otto.runtime import routing as routing_mod
from otto.runtime.launch import discover_reference_docs

VERSION = 1

# --------------------------------------------------------------------------- #
# the shipped bundle: Step 0's two files, pinned
# --------------------------------------------------------------------------- #
BUNDLE_DIR = Path(__file__).resolve().parent
PRELUDE_FILE = "tick-prelude.sh"
OVERLAY_FILE = "gh-overlay.sh"
OVERLAY_PIN_FILE = "gh-overlay.sh.sha256"

#: sha256 of ``tick-prelude.sh``: the exact bytes a wake is allowed to run.
#: ``tests/controller/test_aws_tick.py`` asserts it against the file on disk, and
#: :func:`verify_bundle` re-checks it before every launch, so the pin and the
#: script it names can never drift apart.
TICK_PRELUDE_SHA256 = "48a992d8534bcb33f21085778cecd2339bddb6df364d3e3f0dcaca29da1b73be"

#: A board-sender assignment name, as ``otto.engine.board_sender`` accepts one.
_ASSIGNMENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]*")

#: The immutable release prefix both Step 0 files are downloaded from:
#: ``s3://<bucket>/workspace/otto-controller/releases/<merged-sha>``. A floating
#: ``latest`` or ``main`` object can never match.
RELEASE_PREFIX_ENV = "OMP_RELEASE_PREFIX"
RELEASE_PREFIX = re.compile(
    r"\As3://[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]/workspace/otto-controller/releases/[0-9a-f]{40}\Z")

#: What Step 0 prints when the host could not obtain verified copies of both
#: files: the wake is not blocked, it reports machinery instead.
PRELUDE_FAULT_MARKER = "prelude-missing-or-drifted-report-a-TOOL-FAULT"

#: The two structured disk markers the gate prints (read back from job output).
DISK_HYGIENE_REQUIRED = "DISK_HYGIENE_REQUIRED"
DISK_HYGIENE_CRITICAL = "DISK_HYGIENE_CRITICAL"

#: The gate's one bounded ``tool_readiness`` line is only believed for
#: :data:`otto.core.tool_readiness.TOOL_READINESS_MAX_AGE` after ``checked_at`` —
#: the one window the controller, the service and Pulse all share, so no layer
#: accepts a proof another would call stale. An older line reads as ``unknown``.
TOOL_READINESS_BOUND = 200
TOOL_STATUSES = ("ready", "failed", "unknown")

PRELUDE_MODE_ASTRID = "astrid"
PRELUDE_MODE_REPO = "repo"
ASTRID_WORKSPACES = ("astrid", "astrid-dev")

#: Every wake launches under the fleet workspace ``home``. An EC2 ``omp-job``
#: launched with ``workspace=astrid`` blocks on a readiness marker the bootstrap
#: does not write; ``home`` starts at once and Step 0 enters the astrid checkout.
FLEET_WORKSPACE = "home"

# --------------------------------------------------------------------------- #
# limits and vocabulary
# --------------------------------------------------------------------------- #
DEFAULT_MINUTES = 60
DEFAULT_TOOLS = "on"
DEFAULT_READY_TIMEOUT = 900.0
DEFAULT_POLL_INTERVAL = 15.0
#: Slack past a job's own budget. A deadline alone never proves non-launch.
JOB_TIMEOUT_SLACK = 600.0
#: How long a terminal intent is kept so a restart that lost its receipt finds it.
INTENT_RETENTION = timedelta(hours=24)
#: Consecutive poll failures that end the poll (the job keeps running).
POLL_ERROR_LIMIT = 3
#: How much job output is read and hashed per wake.
EVIDENCE_LIMIT = 6000
#: Retries of a start/stop the host is still settling.
TRANSITION_RETRIES = 4
TRANSITION_SLEEP = 20.0
TRANSITION_MARKER = "Wait for the current state transition"

#: Fleet answers that prove *nothing was sent*: each is raised before the fleet
#: reserves the job id. Anything else may have launched.
DEFINITIVE_REFUSALS = (
    "Fleet busy", "SSM not online", "Instance must be running",
    "Instance not visible", TRANSITION_MARKER,
)

STATUS_OK, STATUS_FAILED, STATUS_UNKNOWN, STATUS_DEFERRED = "ok", "failed", "unknown", "deferred"
EXIT_OK, EXIT_UNKNOWN, EXIT_USAGE, EXIT_RED, EXIT_REFUSED, EXIT_DEFERRED = 0, 1, 2, 3, 4, 75

STOP_POLICY_WARM = "keep-warm"
STOP_POLICY_AFTER_TICK = "stop-after-tick"

_ROLE = re.compile(r"\A[a-z][a-z0-9-]{0,39}\Z")
_TARGET = re.compile(r"\A[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#[0-9]+\Z")
_NAME = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
_COMMAND_ID = re.compile(r"\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
_JOB_ID_IN_TEXT = re.compile(r"\b[0-9a-f]{32}\b")
_ACTIVE_WORKERS = re.compile(r"OTTO_ACTIVE_WORKERS\s*=\s*(\d+)")
_LOCAL_WORKER = re.compile(
    r"\b(?:deepseek|glm)-[0-9][0-9A-Za-z_.:-]*|\bdispatcher_pid\b|\"detached\"\s*:\s*true",
    re.IGNORECASE)
_SETUP_STATE = re.compile(
    r"tick-prelude: astrid-setup-state status=(\S+) stage=(\S*) exit=(\S*) rev=(\S*)")
_READBACK = re.compile(r"tick-prelude: readback (.+)")
_TOOL_READINESS = re.compile(r"tick-prelude: TOOL_READINESS_JSON (\{[^\n]*\})")
#: The gate also writes its readiness JSON to the job's artifact directory. The fleet
#: keeps only the last 6,000 bytes of stdout, so on a long job the stdout marker is
#: clipped off; the artifact is read back from the fleet's ``outputs`` instead.
TOOL_READINESS_ARTIFACT = "tool-readiness.json"
ARTIFACT_LIMIT = 4096
_ARTIFACT_URL = re.compile(r"\Ahttps://[A-Za-z0-9.-]+\.amazonaws\.com/")
_HEX40 = re.compile(r"\A[0-9a-f]{40}\Z")
_SECRET = re.compile(
    r"(?:AKIA|ASIA)[A-Z0-9]{16}|(?:gh[pousr]_|github_pat_|sk-)[A-Za-z0-9_./+=-]{12,}"
    r"|(?i:bearer\s+)[A-Za-z0-9_./+=-]{8,}|X-Amz-[A-Za-z-]+=[^&\s]+")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

EVENT_WAKE_PREFIX = "Event wake: read & answer"
EVENT_WAKE_MAX_IDS = 8
DEEP_DIVE_NOTE = "DEEP DIVE, not a pulse: hunt the window for REAL stalls; open one `LOOP:` each."
DISK_HYGIENE_RULE = (
    "**Disk.** `DISK_HYGIENE_REQUIRED`→clear finished/merged worktrees (live warm); "
    "`DISK_HYGIENE_CRITICAL`→emergency cleanup only, no new feature work: clean "
    "merged worktrees, re-measure `df -h /`, then 1 `TOOL-FAULT` if still full.")


class Refused(Exception):
    """Nothing was sent: a configuration, bundle or brief problem, not a retryable wait."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


class UsageError(Exception):
    """A malformed command line."""


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def utc_stamp(moment: datetime | None = None) -> str:
    return (moment or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(text: Any) -> datetime | None:
    try:
        return datetime.strptime(str(text), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def sha256_hex(data: str | bytes) -> str:
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def redact(value: Any, limit: int = 240) -> str:
    """One bounded, single-line, secret-free rendering of free text for a receipt."""
    text = _CONTROL.sub(" ", str(value))
    text = _SECRET.sub("[redacted]", " ".join(text.split()))
    return text[:limit]


def derive_job_id(intent_id: str) -> str:
    """The deterministic 32-hex fleet job id for one intent: known before any launch."""
    return sha256_hex(intent_id)[:32]


def prelude_mode(workspace: str | None) -> str:
    """The Step 0 argument list for a workspace: ``astrid`` or ``repo [name]``."""
    name = str(workspace or "").strip()
    if name.lower() in ASTRID_WORKSPACES:
        return PRELUDE_MODE_ASTRID
    if name and name != FLEET_WORKSPACE and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        return f"{PRELUDE_MODE_REPO} {name}"
    return PRELUDE_MODE_REPO


def event_wake_note(target: str, comment_ids: Sequence[int]) -> str:
    number = str(target).rsplit("#", 1)[-1]
    ids = sorted({int(item) for item in comment_ids if item})
    if not ids:
        return ""
    listed = ", ".join(str(item) for item in ids[:EVENT_WAKE_MAX_IDS])
    if len(ids) > EVENT_WAKE_MAX_IDS:
        listed = f"{listed} (+{len(ids) - EVENT_WAKE_MAX_IDS} more)"
    verb, reply = ("comment", "it") if len(ids) == 1 else ("comments", "each")
    return f"{EVENT_WAKE_PREFIX} #{number} {verb} {listed} first (reply_to {reply})."


# --------------------------------------------------------------------------- #
# the bundle on disk
# --------------------------------------------------------------------------- #
def verify_bundle(directory: Path | str = BUNDLE_DIR) -> dict[str, str]:
    """Prove the shipped Step 0 files are the pinned ones; raise :class:`Refused` if not.

    The prelude must hash to :data:`TICK_PRELUDE_SHA256`; the overlay must hash to
    the digest its pin file records; and the prelude's own bare ``G=`` line must
    name that same overlay digest, because that line is what a worker host checks
    before it runs the overlay. A missing file, a drifted file or a disagreement
    between the three is a refusal: nothing is launched against a bundle the
    controller does not recognise.
    """
    root = Path(directory)
    digests: dict[str, str] = {}
    for name in (PRELUDE_FILE, OVERLAY_FILE, OVERLAY_PIN_FILE):
        try:
            data = (root / name).read_bytes()
        except OSError as exc:
            raise Refused("bundle_missing", f"{name}: {type(exc).__name__}") from exc
        digests[name] = sha256_hex(data)
        if name == OVERLAY_PIN_FILE:
            fields = data.decode("utf-8", "replace").split()
            digests["pinned_overlay"] = fields[0] if fields else ""
        if name == PRELUDE_FILE:
            prelude_text = data.decode("utf-8", "replace")
    if digests[PRELUDE_FILE] != TICK_PRELUDE_SHA256:
        raise Refused("bundle_drift", f"{PRELUDE_FILE} does not match its pin")
    if digests[OVERLAY_FILE] != digests["pinned_overlay"]:
        raise Refused("bundle_drift", f"{OVERLAY_FILE} does not match {OVERLAY_PIN_FILE}")
    if f"\nG={digests[OVERLAY_FILE]}\n" not in prelude_text:
        raise Refused("bundle_drift", f"{PRELUDE_FILE} pins a different {OVERLAY_FILE}")
    return {"prelude_sha256": digests[PRELUDE_FILE], "overlay_sha256": digests[OVERLAY_FILE]}


def step0_lines(*, workspace: str | None, release_prefix: str, role: str | None = None) -> list[str]:
    """Step 0: download BOTH files from the one release prefix, verify, then run.

    ``tick-prelude.sh`` is checked against :data:`TICK_PRELUDE_SHA256` and
    ``gh-overlay.sh`` against the prelude's own ``G=`` line, in a private
    ``mktemp -d``; nothing is executed unless both digests verify, and a failed
    fetch or a mismatch prints :data:`PRELUDE_FAULT_MARKER` instead. The gate's
    stdout is captured first (so its exit status survives) and then ``eval``'d,
    because the pinned interpreter, the checkout's cwd and its credential all
    have to land in *this* shell. ``role`` is the wake's board assignment: the gate
    receives it as ``OTTO_LANE_ROLE`` so the sender preflight judges that exact
    assignment's profile at second zero, never some other assignment's.
    """
    if not RELEASE_PREFIX.fullmatch(release_prefix):
        raise Refused("bad_release_prefix", "expected s3://<bucket>/workspace/otto-controller/releases/<40-hex>")
    assignment = f"OTTO_LANE_ROLE={role} " if role and _ASSIGNMENT.fullmatch(role) else ""
    return [
        "**0. Pre-admission gate.**",
        (f"R={release_prefix};S={TICK_PRELUDE_SHA256};h()(sha256sum $1|cut -c-64);"
         "v(){ [[ $(h $P/tick-prelude.sh) = $S ]]&&grep -qx G=$(h $P/gh-overlay.sh) $P/tick-prelude.sh;};"
         "{ P=$(mktemp -d)&&chmod 700 $P&&aws s3 cp --quiet $R/tick-prelude.sh $P/"
         "&&aws s3 cp --quiet $R/gh-overlay.sh $P/;} >&2;"
         f'if v;then E=$({assignment}bash $P/tick-prelude.sh {prelude_mode(workspace)});r=$?;eval "$E";(exit $r);'
         f"else echo {PRELUDE_FAULT_MARKER};fi"),
    ]


# --------------------------------------------------------------------------- #
# the wake prompt
# --------------------------------------------------------------------------- #
def render_wake_prompt(*, role: str, target: str, host: str, workspace: str | None,
                       lane: str | None, slot: str, model: str, route: str | None,
                       brief_sha256: str, reference_docs: Sequence[str],
                       event_comment_ids: Sequence[int], deep: bool, minutes: int,
                       fault_board: str, release_prefix: str,
                       assignment: str | None = None,
                       limit: int = PROMPT_LIMIT_BYTES) -> str:
    """The pointer-first wake prompt, never truncated: it fits ``limit`` or refuses.

    The canonical four-layer brief is rendered separately
    (:func:`otto.runtime.brief.render_brief`) and its digest is named here; the
    prompt itself carries only the pointers — the role's documents, the envelope
    ids and the four post-launch actions — so it fits the fleet's byte cap with
    zero elision.

    It still renders one ``## <layer>`` heading for every layer in
    :data:`otto.adherence.REQUIRED_MARKERS`, so :func:`submitted_prompt_markers`
    can prove from the submitted bytes alone which layers were actually sent.
    """
    lane_text = lane or f"{workspace or 'home'}-default"
    docs = ", ".join(reference_docs) if reference_docs else "your role's own documents"
    notes = [note for note in (event_wake_note(target, event_comment_ids),
                               DEEP_DIVE_NOTE if deep else "") if note]
    sections = {
        "role_posture": "\n".join([
            f"# Wake: {role} on {target}",
            f"lane={lane_text} host={host} workspace={workspace or FLEET_WORKSPACE} slot={slot}",
            f"model={model} route={route or '--model'} brief={brief_sha256[:12]}",
        ]),
        "scope": f"Read first: {docs}",
        "contract": "\n".join([
            "## Post-launch actions",
            *step0_lines(workspace=workspace, release_prefix=release_prefix, role=assignment or role),
            "**1. Turn-1 CLAIM/STATUS.**",
            f'gh issue comment {target} -b "CLAIM {role}@{host} lane={lane_text};"',
            "**2. Check-in.** First line of the message body (after the run:… header block "
            f"and one blank line) of your final comment on {target}, exactly: "
            f"check-in: <ok|idle|blocked|failed> | slot={slot} | did=<n> | "
            "blocked=<n> | ack=<ids|none> | next=<UTC|none>",
            f"**3. Execution.** Read the documents above first, run your role's own wake "
            f"procedure for this target, stop within {minutes} minutes and push before you stop.",
            f"**4. Faults.** Machinery or tool failure: one `TOOL-FAULT` comment on {fault_board}; "
            "spend, scope or publication: ask the owner; never absorb a shared-tool bug.",
        ]),
    }

    def compose(envelope: str) -> str:
        rows = {**sections, "envelope": envelope}
        blocks = [*notes]
        for name in adherence_mod.REQUIRED_MARKERS:
            blocks += [f"## {name}", rows[name], ""]
        return "\n".join(blocks)

    refusal = ""
    for envelope in (DISK_HYGIENE_RULE, ""):
        prompt = compose(envelope)
        size = len(prompt.encode("utf-8"))
        if size <= limit:
            return prompt
        refusal = f"wake prompt is {size} bytes, over the {limit}-byte cap"
    raise Refused("prompt_too_large", refusal)


def submitted_prompt_markers(prompt: str) -> tuple[str, ...]:
    """The canonical wake layers the *submitted* prompt bytes actually carry.

    :func:`render_wake_prompt` renders one ``## <layer>`` heading for every layer
    in :data:`otto.adherence.REQUIRED_MARKERS`; this reads those headings back
    from the prompt text alone. A prompt that dropped a layer — or a record whose
    digest names different bytes — can therefore never be attested as carrying
    all four, and the markers are never copied from a separately rendered brief.
    """
    headings = {line.strip() for line in str(prompt or "").splitlines()}
    return tuple(name for name in adherence_mod.REQUIRED_MARKERS
                 if f"## {name}" in headings)


# --------------------------------------------------------------------------- #
# durable per-host state: intents and the host lock
# --------------------------------------------------------------------------- #
class IntentStore:
    """What a wake is about to launch, or has launched and not yet settled.

    One JSON document per host, rewritten atomically (tempfile, ``fsync``,
    ``os.replace``). A record is written **before** the fleet is asked for
    anything, carrying the job id and the exact request, so a killed tick never
    loses the identity of a job it may have started.
    """

    def __init__(self, state_dir: Path, host: str) -> None:
        self.path = Path(state_dir) / "intents" / f"host-{host}.json"

    def read(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            # An unreadable store may be hiding a job that is still running.
            raise Refused("intent_store_unreadable", type(exc).__name__) from exc
        records = data.get("intents") if isinstance(data, dict) else None
        if not isinstance(records, list):
            raise Refused("intent_store_unreadable", "unexpected document")
        return [dict(item) for item in records if isinstance(item, dict)]

    def _write(self, records: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        handle, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".intent-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump({"version": 1, "intents": records}, stream, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
        directory = os.open(self.path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def put(self, record: Mapping[str, Any]) -> None:
        kept = [item for item in self.read() if item.get("intent_id") != record["intent_id"]]
        self._write([*kept, dict(record)])

    def drop(self, intent_id: str) -> None:
        self._write([item for item in self.read() if item.get("intent_id") != intent_id])


class HostLock:
    """A non-blocking ``flock`` per host: a wake that cannot take it defers."""

    def __init__(self, state_dir: Path, host: str) -> None:
        self.path = Path(state_dir) / "locks" / f"host-{host}.lock"
        self._fd: int | None = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self._fd = fd
        return True

    def release(self) -> None:
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                os.close(self._fd)
                self._fd = None


# --------------------------------------------------------------------------- #
# the host's evidence and the verdict
# --------------------------------------------------------------------------- #
def collect_evidence(fleet, job_id: str, terminal: Mapping[str, Any]) -> tuple[str, str]:
    """``(evidence, worker_text)``: the job's own output, newest-last, bounded.

    Both come only from what the worker produced — the job's captured output and
    the fleet's ``assistant``/``status`` messages — never from the prompt the
    controller sent, so the wake's own instructions can never read as a receipt.
    """
    parts: list[str] = []
    for key in ("stdout", "output"):
        value = terminal.get(key)
        if isinstance(value, str) and value:
            parts.append(value)
    try:
        reply = fleet.messages(job_id)
    except Exception:  # noqa: BLE001 - a message-stream failure costs evidence, never the verdict
        reply = {}
    for message in (reply.get("messages") if isinstance(reply, Mapping) else None) or []:
        if isinstance(message, Mapping) and message.get("role") in ("assistant", "status") \
                and isinstance(message.get("text"), str):
            parts.append(message["text"])
    text = "\n".join(parts)
    return text[-EVIDENCE_LIMIT:], text


def fetch_artifact(url: str) -> str:
    """The first :data:`ARTIFACT_LIMIT` bytes behind a presigned artifact URL."""
    with urllib.request.urlopen(url, timeout=10) as reply:  # noqa: S310 - https amazonaws.com only
        return reply.read(ARTIFACT_LIMIT + 1).decode("utf-8", "replace")


def readiness_artifact(fleet, job_id: str) -> str:
    """The gate's readiness line as the job's artifact carries it, or ``""``.

    Read only when the stdout tail no longer holds the marker. Everything about the
    artifact is untrusted until :func:`parse_tool_readiness` bounds it, so a missing
    verb, listing, file, fetch or a multi-line body is simply no evidence.
    """
    try:
        listing = fleet.outputs(job_id)
        for item in (listing.get("files") if isinstance(listing, Mapping) else None) or []:
            url = item.get("url") if isinstance(item, Mapping) else None
            if (isinstance(item, Mapping) and item.get("name") == TOOL_READINESS_ARTIFACT
                    and isinstance(url, str) and _ARTIFACT_URL.match(url)
                    and isinstance(item.get("size"), int) and 0 < item["size"] <= ARTIFACT_LIMIT):
                body = fetch_artifact(url).strip()
                if body.startswith("{") and "\n" not in body and len(body) <= ARTIFACT_LIMIT:
                    return f"tick-prelude: TOOL_READINESS_JSON {body}"
    except Exception:  # noqa: BLE001 - a missing artifact costs evidence, never the verdict
        pass
    return ""


def find_checkin(text: str, slot: str | None) -> dict | None:
    """The last ``check-in:`` line in the worker's own text that answers ``slot``."""
    found = None
    for match in CHECK_IN.finditer(text or ""):
        parsed = parse_checkin(match.group(0))
        if parsed and (not slot or parsed["slot"] == slot):
            found = parsed
    return found


def host_evidence(evidence: str) -> dict[str, Any]:
    """What the gate told us about the host, from the job output, as bounded facts."""
    facts: dict[str, Any] = {}
    setup = _SETUP_STATE.findall(evidence)
    if setup:
        status, stage, exit_code, rev = setup[-1]
        facts["setup_state"] = {"status": status, "stage": stage, "exit": exit_code, "rev": rev}
    if DISK_HYGIENE_CRITICAL in evidence:
        facts["disk_hygiene"] = "critical"
    elif DISK_HYGIENE_REQUIRED in evidence:
        facts["disk_hygiene"] = "required"
    if PRELUDE_FAULT_MARKER in evidence:
        facts["prelude_fault"] = True
    readback = _READBACK.findall(evidence)
    if readback:
        facts["readback"] = {key: value for key, _, value in
                             (item.partition("=") for item in readback[-1].split()) if key}
    return facts


# --------------------------------------------------------------------------- #
# the tool readiness the gate proved, bound to this host and slot
# --------------------------------------------------------------------------- #
def unknown_tool_readiness(host: str, slot: str | None, now: datetime, fault: str) -> dict[str, Any]:
    """The shared ``tool_readiness`` of a wake nobody proved anything about."""
    return {"status": "unknown", "host": host, "slot": slot, "declared_pin": None,
            "observed_pin": None, "executable": None, "workspace_root": None,
            "sender_ready": None, "fault": fault, "checked_at": utc_stamp(now),
            "otto_skills_revision": None, "astrid_skills_revision": None, "omp_job_sha256": None}


def _bounded_text(value: Any) -> str | None | bool:
    """``value`` when it is ``None`` or a short control-free string; ``False`` otherwise."""
    if value is None:
        return None
    if isinstance(value, str) and len(value) <= TOOL_READINESS_BOUND and not _CONTROL.search(value):
        return value
    return False


def parse_tool_readiness(text: str, *, host: str, slot: str | None, now: datetime) -> dict[str, Any]:
    """The last ``TOOL_READINESS_JSON`` line of the gate's output, as the shared contract.

    ``host`` and ``slot`` are bound here (the evidence came from that job on that
    host), never taken from the line. A missing, malformed, oversized, contradictory
    or stale line is ``unknown``: reachability and a clean exit prove nothing, so
    neither can ever produce ``ready`` or recover a ``failed`` / ``sender_ready=False``
    proof.
    """
    found = _TOOL_READINESS.findall(text or "")
    if not found:
        return unknown_tool_readiness(host, slot, now, "TOOL_READINESS_ABSENT")
    try:
        raw = json.loads(found[-1])
    except ValueError:
        raw = None
    if not isinstance(raw, dict):
        return unknown_tool_readiness(host, slot, now, "TOOL_READINESS_INVALID")
    fields = {key: raw.get(key) for key in ("declared_pin", "observed_pin", "executable",
                                            "workspace_root", "fault")}
    checked = parse_stamp(raw.get("checked_at"))
    sender = raw.get("sender_ready")
    status = raw.get("status")
    valid = (status in TOOL_STATUSES and checked is not None
             and (sender is None or isinstance(sender, bool))
             and all(_bounded_text(value) is not False for value in fields.values())
             and all(fields[key] is None or _HEX40.match(fields[key])
                     for key in ("declared_pin", "observed_pin")))
    if not valid:
        return unknown_tool_readiness(host, slot, now, "TOOL_READINESS_INVALID")
    # Age only ever demotes a proof of health. An explicit failure from a 90-120 minute
    # job (or an adoption long after it) is as true as when it was written: it never
    # reads as unknown, exactly as :func:`otto.core.tool_readiness.classify` has it.
    explicit_failure = status == "failed" or sender is False
    if checked > now or (now - checked > TOOL_READINESS_MAX_AGE and not explicit_failure):
        return unknown_tool_readiness(host, slot, now, "TOOL_READINESS_STALE")
    # What the wake ran on is evidence, not a verdict: a malformed or absent value
    # (an older worker omits them) is dropped to ``None`` and never demotes the record.
    run_on = {key: tool_digest(raw.get(key)) for key in RUN_ON_FIELDS}
    result = {"status": status, "host": host, "slot": slot, **fields,
              "sender_ready": sender, "checked_at": raw["checked_at"], **run_on}
    if status == "ready":
        if sender is False:
            result.update(status="failed", fault=result["fault"] or "SENDER_NOT_READY")
        elif not result["declared_pin"] or result["declared_pin"] != result["observed_pin"] \
                or result["fault"]:
            return unknown_tool_readiness(host, slot, now, "TOOL_READINESS_INCONSISTENT")
    return result


def tool_ready(readiness: Mapping[str, Any]) -> bool:
    """True only for a proven ``ready``: a tooling fault or a sender that cannot write is never ready."""
    return readiness.get("status") == "ready" and readiness.get("sender_ready") is not False


def evaluate_adherence(*, terminal: Mapping[str, Any] | None, check_in: dict | None,
                       owes_check_in: bool, evidence: str, job_id: str,
                       require_dispatch: bool) -> dict[str, Any]:
    """GREEN only on machine evidence: the job reached terminal and passed.

    How the wake reported — its check-in line present, absent or ``blocked`` — and
    whether it left dispatch evidence are **recorded, never gating**: only a
    non-zero exit, a non-success terminal state or a timeout is RED.
    """
    passed = bool(terminal and terminal.get("passed"))
    ids = sorted({found for found in _JOB_ID_IN_TEXT.findall(evidence) if found != job_id})
    local = sorted({match.group(0) for match in _LOCAL_WORKER.finditer(evidence)})
    state = str((check_in or {}).get("state") or "").lower() or None
    blocked = state == "blocked" or bool((check_in or {}).get("blocked"))
    complete = state is not None
    exit_code = (terminal or {}).get("exit_code")
    verdict = "GREEN" if passed else "RED"
    red_reason = None
    if not passed:
        if terminal is None or exit_code == 124:
            red_reason = "timeout"
        elif not complete:
            red_reason = "no_terminal_receipt"
        elif state == "failed":
            red_reason = "checkin_failed"
        elif blocked:
            red_reason = "blocked"
        else:
            red_reason = "no_material_progress"
    active = _ACTIVE_WORKERS.findall(evidence)
    return {
        "verdict": verdict, "red_reason": red_reason,
        "dispatcher_invoked": terminal is not None, "material_progress": passed,
        "correlated_job_ids": ids, "local_worker_ids": local,
        "dispatched": bool(ids or local), "require_dispatch": bool(require_dispatch),
        "checkin_state": state, "reporting_complete": complete, "owes_check_in": bool(owes_check_in),
        "missing_receipt": bool(owes_check_in and not complete), "blocked": blocked,
        "active_workers": int(active[-1]) if active else 0,
    }


# --------------------------------------------------------------------------- #
# fleet calls
# --------------------------------------------------------------------------- #
def _definitive(error: BaseException) -> bool:
    text = str(getattr(error, "message", None) or error)
    return isinstance(error, FleetRefused) and any(mark in text for mark in DEFINITIVE_REFUSALS)


def _with_transition_retry(call: Callable[[], Any], sleep: Callable[[float], None]):
    """Retry a start/stop the host is still settling; any other error propagates."""
    for attempt in range(TRANSITION_RETRIES + 1):
        try:
            return call()
        except FleetRefused as exc:
            if TRANSITION_MARKER not in exc.message or attempt >= TRANSITION_RETRIES:
                raise
            sleep(TRANSITION_SLEEP)


# --------------------------------------------------------------------------- #
# the request
# --------------------------------------------------------------------------- #
class Request:
    """Everything one invocation was asked to do, validated."""

    def __init__(self, args: argparse.Namespace, env: Mapping[str, str]) -> None:
        self.env = env
        self.host = str(args.host or "").strip()
        self.role = str(args.role or "").strip().lower()
        raw_assignment = str(getattr(args, "assignment", None) or "").strip()
        self.explicit_assignment = raw_assignment or None
        env_owner = str(env.get("OTTO_OWNER") or "").strip()
        self.assignment = (raw_assignment
                           or (env_owner if _ASSIGNMENT.fullmatch(env_owner) else "")
                           or self.role)
        self.target = str(args.target or "").strip()
        self.workspace = str(args.workspace or "").strip() or None
        self.lane = str(args.lane or "").strip() or None
        self.route = args.route
        self.model = str(args.model or "").strip() or None
        self.deep = bool(args.deep)
        self.dry_run = bool(args.dry_run)
        self.stop_after_tick = bool(args.stop_after_tick)
        self.require_dispatch = not args.allow_no_dispatch
        self.tools = args.tools
        self.event_comment_ids = sorted({int(item) for item in args.event_comment_id})
        self.adopt_only = bool(args.adopt_only or env.get("OTTO_CONTROLLER_ADOPT_ONLY") == "1")
        self.slot = str(args.slot or env.get("OTTO_SLOT_OB") or "").strip() or None
        self.intent_id = str(env.get("OTTO_CONTROLLER_INTENT_ID") or "").strip()
        self.state_dir = Path(args.state_dir or env.get("OTTO_CONTROLLER_STATE_DIR")
                              or Path.home() / ".otto" / "controller" / "tick").expanduser()
        self.routing_file = args.routing_file
        self.workspace_root = Path(args.workspace_root).expanduser() if args.workspace_root else None
        self.release_prefix = str(args.release_prefix or env.get(RELEASE_PREFIX_ENV) or "").strip()
        self.fault_board = str(args.fault_board or env.get("OTTO_CONTROLLER_FAULT_BOARD")
                               or self.target).strip()
        self.allowed_hosts = frozenset(
            item.strip() for raw in [*args.allowed_host, env.get("OTTO_CONTROLLER_ALLOWED_HOSTS", "")]
            for item in raw.split(",") if item.strip())
        self.command_id = str(args.command_id or env.get("OTTO_CONTROLLER_COMMAND_ID") or "").strip() or None
        self.poll_interval = float(args.poll_interval)
        self.ready_timeout = float(args.ready_timeout)
        self.explicit_minutes = args.minutes
        timeout = args.timeout_seconds
        if timeout is None and env.get("OTTO_CONTROLLER_TIMEOUT_SECONDS"):
            try:
                timeout = float(env["OTTO_CONTROLLER_TIMEOUT_SECONDS"])
            except ValueError as exc:
                raise UsageError("OTTO_CONTROLLER_TIMEOUT_SECONDS must be a number") from exc
        self.timeout_seconds = timeout
        self.manual = not self.intent_id
        raw_job = str(env.get("OTTO_CONTROLLER_JOB_ID") or "").strip()
        if raw_job and not JOB_ID_PATTERN.fullmatch(raw_job):
            raise UsageError("OTTO_CONTROLLER_JOB_ID must be 32 lowercase hex characters")
        self.job_id_given = raw_job or None

    def validate(self) -> None:
        if not INSTANCE_ID_PATTERN.fullmatch(self.host):
            raise UsageError(f"--host must be an EC2 instance id (got {self.host!r})")
        if not _TARGET.fullmatch(self.target):
            raise UsageError("--target must look like owner/repo#N")
        if not self.adopt_only and not _ROLE.fullmatch(self.role):
            raise UsageError("--role must be a lowercase role name")
        if self.explicit_assignment and not _ASSIGNMENT.fullmatch(self.explicit_assignment):
            raise UsageError("--assignment must be a plain board-sender assignment name")
        if self.workspace and not _NAME.fullmatch(self.workspace):
            raise UsageError("--workspace must be a plain workspace name")
        if self.lane and not _NAME.fullmatch(self.lane):
            raise UsageError("--lane must be a plain lane name")
        if self.tools not in TOOL_MODES:
            raise UsageError("--tools must be 'on' or 'off'")
        if self.timeout_seconds is not None and self.timeout_seconds <= 0:
            raise UsageError("the timeout must be positive")
        if self.explicit_minutes is not None and not MIN_MINUTES <= self.explicit_minutes <= MAX_MINUTES:
            raise UsageError(f"--minutes must be {MIN_MINUTES}-{MAX_MINUTES}")
        if self.command_id and not _COMMAND_ID.fullmatch(self.command_id):
            raise UsageError("--command-id must be an SSM command id")
        if self.adopt_only and not (self.job_id_given or self.intent_id):
            raise UsageError("adopt-only needs OTTO_CONTROLLER_JOB_ID or OTTO_CONTROLLER_INTENT_ID")


def build_parser() -> argparse.ArgumentParser:
    class _Parser(argparse.ArgumentParser):
        def error(self, message: str):  # noqa: D401 - argparse hook
            raise UsageError(message)

    parser = _Parser(prog="python -m deploy.aws.controller.tick", description=(
        "Run one scheduled wake on one fleet host and print one JSON receipt."))
    parser.add_argument("--host", required=True, help="EC2 instance id of the target host")
    parser.add_argument("--role", default="", help="the role this wake runs as")
    parser.add_argument("--assignment",
                        help="board-sender assignment name for Step 0 (default: $OTTO_OWNER, else --role)")
    parser.add_argument("--target", required=True, help="board the wake answers: owner/repo#N")
    parser.add_argument("--workspace", help="wake workspace: astrid[-dev] enters its checkout; "
                        "any other name selects repo mode")
    parser.add_argument("--lane")
    parser.add_argument("--route", help="routing-document route name")
    parser.add_argument("--model", help="exact model id; wins over --route")
    parser.add_argument("--routing-file", help="model-routing.yaml to resolve against")
    parser.add_argument("--workspace-root", help="workspace root for reference documents")
    parser.add_argument("--slot", help="slot obligation (default: $OTTO_SLOT_OB)")
    parser.add_argument("--event-comment-id", type=int, action="append", default=[],
                        help="a triggering comment id to read and answer first (repeatable)")
    parser.add_argument("--deep", action="store_true", help="deep-dive clock")
    parser.add_argument("--allow-no-dispatch", action="store_true",
                        help="a read/ruling wake: dispatch evidence is not required")
    parser.add_argument("--minutes", type=int, help="fleet job window; default derived from the budget")
    parser.add_argument("--timeout-seconds", type=float,
                        help="total wall budget (default: $OTTO_CONTROLLER_TIMEOUT_SECONDS)")
    parser.add_argument("--ready-timeout", type=float, default=DEFAULT_READY_TIMEOUT)
    parser.add_argument("--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL)
    parser.add_argument("--tools", default=DEFAULT_TOOLS)
    parser.add_argument("--state-dir")
    parser.add_argument("--release-prefix", help=f"immutable release prefix (default: ${RELEASE_PREFIX_ENV})")
    parser.add_argument("--allowed-host", action="append", default=[],
                        help="host this controller may start/stop (repeatable; also "
                        "$OTTO_CONTROLLER_ALLOWED_HOSTS, comma separated)")
    parser.add_argument("--fault-board", help="where a TOOL-FAULT is posted (default: the target)")
    parser.add_argument("--stop-after-tick", action="store_true",
                        help="stop the host once the job is terminal with no detached worker")
    parser.add_argument("--dry-run", action="store_true", help="render and plan; make no AWS call")
    parser.add_argument("--adopt-only", action="store_true",
                        help="never submit: poll the named job to a terminal state")
    parser.add_argument("--command-id", help="fleet command id of the job to adopt")
    return parser


# --------------------------------------------------------------------------- #
# the tick
# --------------------------------------------------------------------------- #
class Tick:
    """One wake's execution. Collaborators are injected so no AWS or clock is needed to test it."""

    def __init__(self, request: Request, *, fleet=None, sleep=time.sleep,
                 monotonic=time.monotonic, now: Callable[[], datetime] | None = None,
                 log: Callable[[str], None] | None = None) -> None:
        self.q = request
        self.fleet = fleet
        self.sleep = sleep
        self.monotonic = monotonic
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.log = log or (lambda line: print(line, file=sys.stderr, flush=True))
        self.started = self.now()
        self.started_at = utc_stamp(self.started)
        self.t0 = monotonic()
        self.intent_id = request.intent_id or sha256_hex(
            f"manual:{request.host}:{request.role}:{request.target}:{self.started_at}:{os.getpid()}")
        self.job_id = request.job_id_given or derive_job_id(self.intent_id)
        self.receipt: dict[str, Any] = {
            "version": VERSION, "status": STATUS_FAILED, "outcome": "", "reason": "",
            "launched": False, "adopted": False, "dry_run": request.dry_run,
            "intent_id": self.intent_id, "slot_ob": request.slot, "job_id": self.job_id,
            "command_id": None, "host": request.host, "role": request.role,
            "target": request.target, "lane": request.lane, "workspace": request.workspace,
            "fleet_workspace": FLEET_WORKSPACE, "event_comment_ids": request.event_comment_ids,
            "deep": request.deep, "at": self.started_at, "reasons": [],
            "tool_readiness": unknown_tool_readiness(
                request.host, request.slot, self.started, "TOOL_READINESS_ABSENT"),
        }
        self.store = IntentStore(request.state_dir, request.host)

    # -- budgets ---------------------------------------------------------
    def elapsed(self) -> float:
        return self.monotonic() - self.t0

    def budget(self) -> float:
        q = self.q
        if q.timeout_seconds is not None:
            return float(q.timeout_seconds)
        minutes = q.explicit_minutes or DEFAULT_MINUTES
        return minutes * 60.0 + JOB_TIMEOUT_SLACK

    def job_minutes(self) -> int:
        """The fleet window: explicit, else what is left of the budget after setup."""
        if self.q.explicit_minutes:
            return int(self.q.explicit_minutes)
        if self.q.timeout_seconds is None:
            return DEFAULT_MINUTES
        remaining = self.budget() - self.elapsed() - DRAIN_MARGIN_SECONDS
        return max(MIN_MINUTES, min(MAX_MINUTES, int(remaining // 60)))

    # -- receipt helpers -------------------------------------------------
    def finish(self, status: str, outcome: str, reason: str = "", *, launched: bool | None = None) -> dict:
        r = self.receipt
        r.update(status=status, outcome=outcome, reason=reason or r["reason"])
        if launched is not None:
            r["launched"] = launched
        r["duration_s"] = round(self.elapsed(), 2)
        r["ok"] = status == STATUS_OK
        return r

    def note(self, reason: str, detail: str = "") -> None:
        self.receipt["reasons"].append(redact(f"{reason}: {detail}" if detail else reason))

    def deferred(self, reason: str, detail: str = "") -> dict:
        self.note(reason, detail)
        return self.finish(STATUS_DEFERRED, "deferred", reason, launched=False)

    def refused(self, reason: str, detail: str = "") -> dict:
        self.note(reason, detail)
        return self.finish(STATUS_FAILED, "refused", reason, launched=False)

    def unknown(self, reason: str, detail: str = "") -> dict:
        self.note(reason, detail)
        return self.finish(STATUS_UNKNOWN, "in-flight", reason)

    # -- entry -----------------------------------------------------------
    def run(self) -> dict:
        q = self.q
        try:
            if q.adopt_only or (not q.dry_run and self._intent_persisted()):
                return self._adopt_only()
            return self._run()
        except Refused as exc:
            return self.refused(exc.reason, exc.detail)
        except Exception as exc:  # noqa: BLE001 - the controller always gets a receipt
            detail = f"{type(exc).__name__}: {exc}"
            self.log("tick: internal error\n" + traceback.format_exc().rstrip())
            # A crash after the intent was persisted may have left a submission
            # behind, so it is unknown; before that, nothing could have been sent.
            if self.receipt["launched"] or self._intent_persisted():
                return self.unknown("internal_error", detail)
            return self.refused("internal_error", detail)

    def _intent_persisted(self) -> bool:
        try:
            return any(r.get("intent_id") == self.intent_id for r in self.store.read())
        except Exception:  # noqa: BLE001 - an unreadable store may be hiding one
            return True

    # -- planning --------------------------------------------------------
    def _plan(self) -> dict[str, Any]:
        q = self.q
        verify_bundle()
        if not q.release_prefix:
            raise Refused("no_release_prefix", f"set --release-prefix or ${RELEASE_PREFIX_ENV}")
        compose()
        routing = None
        try:
            routing = routing_mod.load_routing(path=q.routing_file, workspace=q.workspace_root)
        except FileNotFoundError as exc:
            if not q.model:
                raise Refused("no_routing_file", str(exc)) from exc
        try:
            if routing is None:
                # Only an explicit ``--model`` pin gets here: no routing file means
                # no overrides or rails to consult, so the pin is the concrete model.
                binding = routing_mod.resolve_route(
                    q.route, role=q.role, model=q.model, routing=None,
                    path=q.routing_file, workspace=q.workspace_root)
            else:
                # The shared allocator, so a workspace/project override or credit
                # window in ``$OTTO_ROUTING_STATE`` decides a scheduled launch exactly
                # as it decides an interactive one. ``--model`` is its hard pin.
                binding = allocation_mod.select_route(
                    q.route, role=q.role, model=q.model, routing=routing,
                    routing_path=q.routing_file, workspace=q.workspace_root, env=q.env,
                    target="ec2", now=self.started)["binding"]
        except allocation_mod.AllocationError as exc:
            raise Refused("allocation_refused", str(exc)) from exc
        except ValueError as exc:
            raise Refused("unknown_route", str(exc)) from exc
        model = binding["model"]
        docs: tuple[str, ...] = ()
        if q.workspace_root is not None:
            docs = discover_reference_docs(q.workspace_root, lane=q.lane)
        slot = q.slot or f"{q.role}@{self.started_at}"
        try:
            rendered = brief_mod.render_brief(
                role=q.role, model=model, lane=q.lane, board=q.target, run_id=slot,
                routing=routing, workspace=q.workspace_root, reference_docs=docs)
        except Exception as exc:  # noqa: BLE001 - a brief that cannot render is a refusal
            raise Refused("brief_failed", f"{type(exc).__name__}: {exc}") from exc
        if not rendered.get("ok"):
            raise Refused("brief_refused", "; ".join(rendered.get("reasons") or ["unknown"]))
        minutes = self.job_minutes()
        prompt = render_wake_prompt(
            role=q.role, target=q.target, host=q.host, workspace=q.workspace, lane=q.lane,
            slot=slot, model=model, route=None if q.model else binding.get("role"),
            brief_sha256=rendered["brief_sha256"], reference_docs=docs,
            event_comment_ids=q.event_comment_ids, deep=q.deep, minutes=minutes,
            fault_board=q.fault_board, release_prefix=q.release_prefix,
            assignment=q.assignment)
        meta = {
            "model": model, "route": None if q.model else binding.get("role"),
            "routing_sha256": (routing or {}).get("sha256"),
            "brief_sha256": rendered["brief_sha256"], "prompt_sha256": sha256_hex(prompt),
            "prompt_bytes": len(prompt.encode("utf-8")), "slot": slot,
            # Derived from the prompt that will be submitted, never from the brief
            # that will not: adherence attests what the fleet was handed.
            "markers": list(submitted_prompt_markers(prompt)),
            "brief_bytes": len(rendered["brief"].encode("utf-8")),
        }
        self.receipt.update({k: meta[k] for k in
                             ("model", "route", "routing_sha256", "brief_sha256",
                              "prompt_sha256", "prompt_bytes")})
        return {"prompt": prompt, "model": model, "minutes": minutes, "workspace": FLEET_WORKSPACE,
                "tools": q.tools, "_meta": meta}

    # -- the locked wake ---------------------------------------------------
    def _run(self) -> dict:
        q = self.q
        plan = self._plan()
        self.receipt["minutes"] = plan["minutes"]
        self.receipt["timeout_seconds"] = self.budget()
        if q.dry_run:
            self.receipt["would_run"] = {
                "host": q.host, "minutes": plan["minutes"], "tools": plan["tools"],
                "workspace": plan["workspace"], "prelude_mode": prelude_mode(q.workspace),
                "stop_policy": STOP_POLICY_AFTER_TICK if q.stop_after_tick else STOP_POLICY_WARM,
                "release_prefix": q.release_prefix, "prompt_bytes": self.receipt["prompt_bytes"],
            }
            return self.finish(STATUS_OK, "dry-run", "dry_run", launched=False)
        if not q.allowed_hosts:
            return self.refused("no_allowed_hosts", "name the hosts this controller may start")
        if q.host not in q.allowed_hosts:
            return self.refused("host_not_allowed", q.host)
        fleet = self.fleet
        if fleet is None:
            try:
                fleet = self.fleet = Ec2FleetTransport(Ec2FleetConfig.from_env(q.env), env=dict(q.env))
            except FleetError as exc:
                return self.refused("fleet_config", exc.message)
        lock = HostLock(q.state_dir, q.host)
        if not lock.acquire():
            return self.deferred("host_locked", str(lock.path))
        try:
            if self._intent_persisted():
                return self.unknown("concurrent_intent")
            return self._locked(plan)
        finally:
            lock.release()

    def _expiry(self, minutes: int) -> str:
        seconds = max(self.budget(), minutes * 60.0) + JOB_TIMEOUT_SLACK
        return utc_stamp(self.started + timedelta(seconds=seconds))

    def _blocker(self) -> dict | None:
        """Another obligation's job that may still be running on this host."""
        blocker = None
        moment = self.started + timedelta(seconds=self.elapsed())
        for record in self.store.read():
            if record.get("intent_id") == self.intent_id:
                continue
            expiry = parse_stamp(record.get("expires_at"))
            if record.get("state") == "terminal":
                if expiry is None or moment >= expiry + INTENT_RETENTION:
                    self.store.drop(record["intent_id"])
                continue
            if record.get("command_id"):
                try:
                    polled = self.fleet.poll_result(record["job_id"], self.q.host, record["command_id"])
                except Exception:  # noqa: BLE001 - an unreadable job is a job still in the way
                    polled = None
                if polled is not None and polled.get("status") in TERMINAL_STATES:
                    record["state"] = "terminal"
                    record["terminal"] = self._terminal_summary(polled)
                    self.store.put(record)
                    continue
            blocker = record
        return blocker

    def _locked(self, plan: dict) -> dict:
        q = self.q
        blocker = self._blocker()
        if blocker is not None:
            return self.deferred("job_in_flight", f"job {blocker['job_id']} is unresolved")
        err = self._bring_up()
        if err is not None:
            return err
        record = {
            "intent_id": self.intent_id, "job_id": self.job_id, "host": q.host,
            "slot_ob": q.slot, "state": "submitting", "command_id": None,
            "started_at": self.started_at, "expires_at": self._expiry(plan["minutes"]),
            "submit": {key: plan[key] for key in ("prompt", "model", "minutes", "workspace", "tools")},
            "terminal": None, "adherence_recorded": False,
            **{key: plan["_meta"].get(key) for key in
               ("model", "route", "routing_sha256", "brief_sha256", "prompt_sha256",
                "prompt_bytes", "slot", "markers", "brief_bytes")},
        }
        # The job id and the exact request are durable BEFORE the fleet hears of it.
        self.store.put(record)
        outcome = self._submit(record)
        return outcome if outcome is not None else self._poll_and_settle(record)

    # -- bring-up ----------------------------------------------------------
    def _bring_up(self) -> dict | None:
        """Status, start (allowed targets only), ready: every failure here proves no launch."""
        q, fleet = self.q, self.fleet
        try:
            reply = _with_transition_retry(lambda: fleet.status(q.host), self.sleep)
        except Exception as exc:  # noqa: BLE001
            return self.deferred("status_failed", f"{type(exc).__name__}: {getattr(exc, 'message', exc)}")
        instance = reply.get("instance") if isinstance(reply, Mapping) else None
        state = str((instance or {}).get("state") or "").lower()
        self.receipt["host_state"] = state or None
        if state != "running":
            try:
                _with_transition_retry(lambda: fleet.start_host(q.host), self.sleep)
            except Exception as exc:  # noqa: BLE001
                return self.deferred("start_failed", f"{type(exc).__name__}: {getattr(exc, 'message', exc)}")
        ready_budget = min(q.ready_timeout, self.budget() / 4.0)
        deadline = self.monotonic() + ready_budget
        while True:
            try:
                answer = fleet.ready(q.host)
                if isinstance(answer, Mapping) and answer.get("ready") is True:
                    return None
            except Exception:  # noqa: BLE001 - a transient ready failure is just "not yet"
                pass
            if self.monotonic() >= deadline:
                return self.deferred("not_ready", f"host not ready within {ready_budget:g}s")
            self.sleep(min(5.0, max(0.1, deadline - self.monotonic())))

    # -- submit ------------------------------------------------------------
    def _submit(self, record: dict) -> dict | None:
        q, fleet = self.q, self.fleet
        submit = record["submit"]
        try:
            job = fleet.submit_job(instance_id=q.host, job_id=record["job_id"], **submit)
        except ValidationError as exc:
            # Raised client-side, before any request left this machine.
            self.store.drop(record["intent_id"])
            return self.refused("request_invalid", exc.message)
        except Exception as exc:  # noqa: BLE001 - classified below, never swallowed
            detail = f"{type(exc).__name__}: {getattr(exc, 'message', exc)}"
            if _definitive(exc):
                # A refusal of the first send proves no job exists.
                self.store.drop(record["intent_id"])
                return self.deferred("submit_refused", detail)
            return self.unknown("submission_unconfirmed", detail)
        command_id = job.get("command_id")
        if command_id is None:
            return self.unknown("no_command_id", "the fleet accepted the job without a command id")
        record["command_id"] = str(command_id)
        record["state"] = "submitted"
        self.store.put(record)
        self.receipt.update(command_id=record["command_id"], launched=True)
        self.log(f"tick: submitted job={record['job_id']} command={record['command_id']}")
        return None

    # -- poll --------------------------------------------------------------
    def _terminal_summary(self, polled: Mapping[str, Any]) -> dict:
        status = polled.get("status")
        exit_code = polled.get("exit_code")
        summary = {"status": status, "exit_code": exit_code,
                   "passed": status == "Success" and exit_code == 0}
        # The fleet's bounded ``OMP_JOB_RECEIPT`` fields (exit_code, outcome, budget_s,
        # elapsed_s, stderr_tail, artifacts), present on failed exits too.
        if isinstance(polled.get("receipt"), Mapping):
            summary["receipt"] = dict(polled["receipt"])
        return summary

    def _poll(self, job_id: str, command_id: str, deadline: float) -> tuple[dict | None, str, dict]:
        """``(terminal, why, last)``: poll until a terminal state, errors or the deadline."""
        errors = 0
        polls = 0
        last: dict = {}
        while True:
            polls += 1
            try:
                polled = self.fleet.poll_result(job_id, self.q.host, command_id)
                errors = 0
                last = dict(polled)
                if polled.get("status") in TERMINAL_STATES:
                    last["polls"] = polls
                    return dict(polled), "", last
            except Exception as exc:  # noqa: BLE001
                errors += 1
                if errors >= POLL_ERROR_LIMIT:
                    self.note("poll_failed", f"{errors}x {type(exc).__name__}: {getattr(exc, 'message', exc)}")
                    return None, "poll_failed", {"polls": polls}
            if self.monotonic() >= deadline:
                return None, "deadline", {"polls": polls, **{k: last.get(k) for k in ("status",)}}
            self.sleep(self.q.poll_interval)

    def _poll_and_settle(self, record: dict, polled: Mapping[str, Any] | None = None) -> dict:
        terminal = record.get("terminal")
        polls = 0
        if terminal is None:
            if polled is None:
                polled, why, last = self._poll(record["job_id"], record["command_id"], self.t0 + self.budget())
                polls = last.get("polls", 0)
                if polled is None:
                    return self.unknown(why, f"job {record['job_id']} has no terminal result yet")
            terminal = self._terminal_summary(polled)
            record["state"] = "terminal"
            record["terminal"] = terminal
            if record.get("submit"):
                self.store.put(record)
            evidence, worker_text = collect_evidence(self.fleet, record["job_id"], polled)
        else:
            evidence, worker_text = collect_evidence(self.fleet, record["job_id"], {})
        self.receipt["terminal"] = {**terminal, "polls": polls}
        return self._settle(record, terminal, evidence, worker_text)

    def _settle(self, record: dict, terminal: dict, evidence: str, worker_text: str) -> dict:
        q = self.q
        slot = record.get("slot") or record.get("slot_ob") or q.slot
        check_in = find_checkin(worker_text, slot) if terminal.get("passed") else None
        adherence = evaluate_adherence(
            terminal=terminal, check_in=check_in,
            owes_check_in=bool(record.get("slot_ob") or q.slot), evidence=evidence,
            job_id=record["job_id"], require_dispatch=q.require_dispatch)
        facts = host_evidence(evidence)
        gate_text = worker_text or evidence
        if not _TOOL_READINESS.search(gate_text):
            gate_text = f"{gate_text}\n{readiness_artifact(self.fleet, record['job_id'])}"
        readiness = parse_tool_readiness(gate_text, host=q.host, slot=slot, now=self.now())
        if facts.get("prelude_fault"):
            # The gate never ran verified: whatever else the output says about the
            # tooling cannot speak for a host nobody proved, so it is a fault.
            readiness = {**unknown_tool_readiness(q.host, slot, self.now(), "PRELUDE_MISSING_OR_DRIFTED"),
                         "status": "failed"}
        job_receipt = terminal.get("receipt")
        if (isinstance(job_receipt, Mapping) and not terminal.get("passed")
                and readiness["fault"] == "TOOL_READINESS_ABSENT"):
            # The job died before the gate could report: say how it ended, not that
            # a marker was missing.
            readiness = {**readiness, "fault": f"JOB_{str(job_receipt.get('outcome') or 'failed').upper()}"}
        adherence["tool_readiness"] = readiness
        adherence["tool_ready"] = tool_ready(readiness)
        # A wake that ran is not thereby a healthy delivery: only a proven ready
        # toolchain is. A failed one is an explicit tooling fault, whatever the exit.
        adherence["delivery"] = (
            "tool_fault" if readiness["status"] == "failed" or readiness["sender_ready"] is False
            else "healthy" if adherence["verdict"] == "GREEN" and adherence["tool_ready"]
            else "unverified" if adherence["verdict"] == "GREEN" else "failed")
        keep_warm = self.receipt["adopted"] or not q.stop_after_tick
        policy = STOP_POLICY_WARM if keep_warm else STOP_POLICY_AFTER_TICK
        adherence["stop_policy"] = policy
        self.receipt.update(adherence=adherence, host_evidence=facts or None, tool_readiness=readiness,
                            check_in=check_in, evidence={"sha256": sha256_hex(evidence),
                                                         "bytes": len(evidence.encode("utf-8"))})
        if facts.get("setup_state", {}).get("status") == "failed":
            self.note("host_setup_failed", json.dumps(facts["setup_state"], sort_keys=True))
        if facts.get("disk_hygiene") == "critical":
            self.note("disk_hygiene_critical", "the gate refused new work")
        if adherence["delivery"] == "tool_fault":
            self.note("tool_fault", readiness["fault"] or "tool readiness failed")
        if facts.get("prelude_fault"):
            self.note("prelude_fault", PRELUDE_FAULT_MARKER)
        self._record_adherence(record, terminal, adherence, evidence)
        self.receipt["stopped"] = self._stop(adherence, keep_warm)
        if adherence["verdict"] == "GREEN":
            return self.finish(STATUS_OK, "green", "green")
        self.note("red", adherence["red_reason"] or "")
        return self.finish(STATUS_FAILED, "red", adherence["red_reason"] or "red")

    def _stop(self, adherence: Mapping[str, Any], keep_warm: bool) -> dict:
        """The host's own fate. The default is warm: only an explicit opt-in ever stops it."""
        q = self.q
        if keep_warm:
            return {"ok": True, "kept_warm": True}
        if adherence["active_workers"]:
            return {"ok": False, "deferred": "active_workers", "active_workers": adherence["active_workers"]}
        if q.host not in q.allowed_hosts:
            return {"ok": False, "refused": "host_not_allowed"}
        try:
            _with_transition_retry(lambda: self.fleet.stop_host(q.host), self.sleep)
        except Exception as exc:  # noqa: BLE001 - a stop failure never changes the job's verdict
            return {"ok": False, "error": redact(f"{type(exc).__name__}: {getattr(exc, 'message', exc)}")}
        return {"ok": True}

    def _record_adherence(self, record: dict, terminal: Mapping[str, Any],
                          adherence: Mapping[str, Any], evidence: str) -> None:
        """One executed-window record in :mod:`otto.adherence`, written at most once per intent."""
        if record.get("adherence_recorded") or not record.get("submit"):
            return
        q = self.q
        window = str(record.get("slot_ob") or record["intent_id"])
        # The prompt the fleet was actually handed; the digest, byte count and layer
        # markers below are all re-derived from it, so a record whose ``prompt_sha256``
        # or ``prompt_bytes`` names any other bytes fails closed (mismatch) rather than
        # attesting the separately rendered brief that was never submitted.
        submitted_prompt = (record.get("submit") or {}).get("prompt")
        detail = json.dumps({
            "job_id": record["job_id"], "host": q.host, "verdict": adherence["verdict"],
            "red_reason": adherence["red_reason"], "job_status": terminal.get("status"),
            "exit_code": terminal.get("exit_code"), "checkin_state": adherence["checkin_state"],
            "reporting_complete": adherence["reporting_complete"],
            "tool_readiness": adherence["tool_readiness"], "tool_ready": adherence["tool_ready"],
            "delivery": adherence["delivery"],
            "active_workers": adherence["active_workers"], "stop_policy": adherence["stop_policy"],
            "sent_prompt_sha256": record.get("prompt_sha256"),
            "brief_sha256": record.get("brief_sha256"), "evidence_sha256": sha256_hex(evidence),
            "duration_s": round(self.elapsed(), 2),
        }, sort_keys=True)
        outcome = "ran" if terminal.get("passed") else "failed"
        tick = adherence_mod.build_tick(
            q.lane or f"{q.role}@{q.target}", window, outcome, at=self.started_at,
            model_id=record.get("model"),
            prompt=submitted_prompt if isinstance(submitted_prompt, str) else None,
            prompt_sha256=record.get("prompt_sha256"), prompt_bytes=record.get("prompt_bytes"),
            markers=submitted_prompt_markers(
                submitted_prompt if isinstance(submitted_prompt, str) else ""),
            detail=detail)
        adherence_mod.append_tick(q.state_dir, tick)
        record["adherence_recorded"] = True
        self.store.put(record)
        if not tick.ok:
            self.note("adherence_invalid", ",".join(tick.reasons))

    # -- adopt only ----------------------------------------------------------
    def _adopt_only(self) -> dict:
        q = self.q
        if q.dry_run:
            return self.unknown("adopt_dry_run")
        lock = HostLock(q.state_dir, q.host)
        if not lock.acquire():
            return self.unknown("host_locked")
        try:
            return self._recover()
        finally:
            lock.release()

    def _recover(self) -> dict:
        q = self.q
        record = next((r for r in self.store.read()
                       if r.get("job_id") == self.job_id or r.get("intent_id") == self.intent_id), None)
        if record and (record["job_id"] != self.job_id or record["host"] != q.host):
            return self.unknown("intent_mismatch")
        record = record or {"intent_id": self.intent_id, "job_id": self.job_id, "slot_ob": q.slot}
        command_id = record.get("command_id") or q.command_id
        if q.command_id and command_id != q.command_id:
            return self.unknown("command_mismatch")
        if (record.get("terminal") or {}).get("status") == "Absent":
            return self.finish(STATUS_FAILED, "absent", record["reason"])
        if q.adopt_only and q.env.get("OTTO_CONTROLLER_CONFIRMED_ABSENT") == self.job_id:
            if command_id or record.get("terminal"):
                return self.unknown("command_mismatch")
            return self._absent(record, "operator_confirmed_absent")
        polled = None
        try:
            if self.fleet is None:
                self.fleet = Ec2FleetTransport(Ec2FleetConfig.from_env(q.env), env=dict(q.env))
            if not command_id:
                lookup = self.fleet.lookup_result(self.job_id, q.host)
                if lookup["lookup"] == "absent":
                    return self._absent(record, "fleet_confirmed_absent")
                if lookup["lookup"] == "unconfirmed":
                    return self.unknown("submission_unconfirmed")
                command_id = lookup["command_id"]
                if lookup["lookup"] == "terminal":
                    if lookup.get("status") not in TERMINAL_STATES:
                        return self.unknown("lookup_failed")
                    polled = lookup
        except FleetError as exc:
            # Old functions require a command id. A refusal is not an absent job.
            if isinstance(exc, FleetRefused) and (
                    "incorrect fields" in exc.message.lower() or "command_id" in exc.message.lower()):
                return self.unknown("lookup_unsupported")
            return self.unknown("lookup_failed")
        # A supplied command is only a hint until verified by the fleet.
        # A typo must not permanently pin an unverified ID to the intent.
        if record.get("submit") and not record.get("command_id") and not q.command_id:
            record.update(command_id=command_id, state="submitted")
            self.store.put(record)
        record["command_id"] = command_id
        self.receipt.update(command_id=command_id, adopted=True)
        return self._poll_and_settle(record, polled)

    def _absent(self, record: dict, reason: str) -> dict:
        if record.get("submit"):
            record.update(state="terminal", terminal={"status": "Absent"}, reason=reason)
            self.store.put(record)
        return self.finish(STATUS_FAILED, "absent", reason)


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #
def exit_code_for(receipt: Mapping[str, Any]) -> int:
    status, outcome = receipt.get("status"), receipt.get("outcome")
    if status == STATUS_OK:
        return EXIT_OK
    if status == STATUS_DEFERRED:
        return EXIT_DEFERRED
    if status == STATUS_UNKNOWN:
        return EXIT_UNKNOWN
    if outcome == "usage":
        return EXIT_USAGE
    return EXIT_RED if outcome == "red" else EXIT_REFUSED


def main(argv: Sequence[str] | None = None, *, env: Mapping[str, str] | None = None, fleet=None,
         sleep=time.sleep, monotonic=time.monotonic, now=None, out=None, log=None) -> int:
    """Run one wake, print its receipt, return the exit code (see the module docstring)."""
    environ = dict(os.environ if env is None else env)
    stream = out if out is not None else sys.stdout
    try:
        args = build_parser().parse_args(list(argv) if argv is not None else None)
        request = Request(args, environ)
        request.validate()
    except UsageError as exc:
        receipt = {"version": VERSION, "status": STATUS_FAILED, "outcome": "usage", "reason": "usage",
                   "launched": False, "reasons": [redact(str(exc))], "ok": False}
        stream.write(json.dumps(receipt, sort_keys=True) + "\n")
        stream.flush()
        return EXIT_USAGE
    tick = Tick(request, fleet=fleet, sleep=sleep, monotonic=monotonic, now=now, log=log)
    receipt = tick.run()
    stream.write(json.dumps(receipt, sort_keys=True, default=str) + "\n")
    stream.flush()
    return exit_code_for(receipt)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
