"""Pure local projections and receipts for opt-in dated work.

A snapshot is a private report, never a dispatch queue.  Only the edit boundary
writes source changes.  No component here imports a workspace or calls a host.
"""

from collections import defaultdict
from datetime import datetime, time, timezone
import hashlib
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import dated_source


DATES = dated_source.TIMES
_DECISIONS = ("input", "review", "approval")
_REPLIES = ("acknowledge", "refuse")
_MISSING_VERSION = re.compile(
    r"(?i)(?<![a-z0-9])(?:head|latest|current|tbd|unknown|pending|unversioned|main|master)"
    r"(?![a-z0-9])|refs/(?:heads|remotes)/|@\{"
)


def _zone(name):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, TypeError, ValueError):
        raise ValueError("expected an IANA timezone") from None


def _utc(value):
    try:
        return dated_source.instant(value).astimezone(timezone.utc)
    except OverflowError:
        raise ValueError("time outside the supported UTC range") from None


def _local(instant, zone):
    try:
        return instant.astimezone(zone)
    except OverflowError:
        raise ValueError("time outside the supported local range") from None


def civil_instant(value, zone, field):
    """Resolve a civil promise at the first or last instant of its source day."""
    end = field in ("deadline", "target")
    wall = datetime.combine(value, time.max if end else time.min, zone)
    # A midnight transition may repeat or skip the nominal boundary. Validate
    # both offsets by round trip. A skipped day has no valid interpretation.
    try:
        instants = [wall.replace(fold=fold).astimezone(timezone.utc) for fold in (0, 1)]
    except OverflowError:
        raise ValueError("time outside the supported UTC range") from None
    valid = [i for i in instants if _local(i, zone).date() == value]
    if not valid:
        raise ValueError("civil date does not exist in this timezone")
    return _local((max if end else min)(valid), zone)


def _timing(node, now, display):
    """Compare instants in UTC. Civil promises expire in their source zone."""
    flags = []
    day = _local(now, display).date()
    if "plan_day" in node and dated_source.parse_date(node["plan_day"]) == day:
        flags.append("today")
    for field in ("deadline", "target", "check_at", "not_before"):
        if field not in node:
            continue
        value = dated_source.parse_date(node[field])
        if isinstance(value, datetime):
            when = _utc(node[field])
        elif node.get("source_zone"):
            when = civil_instant(value, _zone(node["source_zone"]), field).astimezone(timezone.utc)
        else:
            flags.append("unresolved_time")
            continue
        if _local(when, display).date() == day:
            flags.append("today")
        if field == "deadline" and when < now:
            flags.append("overdue")
        if field == "target" and when < now:
            flags.append("missed_target")
        if field == "check_at" and when <= now:
            flags.append("check_due")
        if field == "not_before" and when > now:
            flags.append("starts_later")
    return list(dict.fromkeys(flags))


def date_flags(node, *, at, zone):
    """Recompute flags using only the fields authorised for this projection."""
    return _timing(node, _utc(at), _zone(zone))


def _digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def _binding(node):
    actor = node.get("next_actor", node.get("assignee"))
    person = actor and actor.startswith("person:")
    return (actor, node.get("holder", actor if person else None),
            node.get("generation", 1 if person else None))


def _identity(node, results, holder, generation):
    # Day changes, text before a section and line moves are deliberately absent.
    # A different entry edge, question or deliverable invalidates old decisions.
    subject = {k: node.get(k) for k in (
        "ref", "kind", "source_subject", "section", "summary", "assignee",
        "next_actor", "follow_up", "subject",
    )}
    if "requested_by" in node:
        subject["requested_by"] = node["requested_by"]
    subject.update(action=node.get("action", "work"), holder=holder,
                   generation=generation, inputs={k: results.get(k) for k in node["requires"]})
    return _digest("otto.dated-subject.v1", subject)


def _versioned(node):
    version = node.get("subject")
    return bool(version and not _MISSING_VERSION.search(version))


def _needs_version(node):
    action = node.get("action", "work")
    if action == "work":
        return True
    # A review may name a package by the exact revisions of all of its inputs.
    return ("subject" in node or
            (action in ("review", "approval") and not node["requires"]))


def _missing_result(node):
    return node["checked"] and _needs_version(node) and not _versioned(node)


def _proof_subject(node, subject):
    """Bind a work result to the exact checked evidence, never a pickup or a verdict."""
    if node["kind"] == "task" and node["checked"] and node.get("action", "work") == "work":
        return _digest("otto.dated-proof.v1", subject, node["progress"])
    return subject


def _is_done(node, receipt, reopened):
    """Never infer acceptance from the text of a tick or a date."""
    if node["kind"] == "block":
        return True
    if node["kind"] == "task" and not node["checked"]:
        return False
    if _needs_version(node) and not _versioned(node):
        return False
    if node.get("action") in _DECISIONS:
        return receipt == "accept"
    if receipt is not None:
        return receipt == "complete"
    # Checked independent work has its own source proof. Dependent work must
    # also bind that proof to the results it used, as must a reopened task.
    return node["kind"] == "task" and not node["requires"] and not reopened


def _verify_event(node, event, holder, status, offer_id, *, closed):
    """Validate a transition against the state immediately before the receipt."""
    kind = event["kind"]
    if node["kind"] == "block":
        raise ValueError("record evidence against the block's members")
    expected = node.get("follow_up") if kind in ("offer", "reopen") else holder
    if event["actor"] != expected:
        raise ValueError("the current holder must record this event")
    if kind in _REPLIES:
        if status != "offer" or not offer_id or event.get("offer") != offer_id:
            raise ValueError("response needs the current open offer")
        return
    if event.get("offer") is not None:
        raise ValueError("only a pickup response uses an offer id")
    if kind == "reopen":
        if not closed and not status:
            raise ValueError("no response or completed work to reopen")
        return
    if closed or status in ("complete", "accept", "decline", "refuse"):
        raise ValueError("this occurrence already has a response")
    if kind == "offer":
        actor = node.get("next_actor", node.get("assignee"))
        if status or not actor.startswith("agent:"):
            raise ValueError("only an eligible agent can receive a new offer")
        return
    if status == "offer":
        raise ValueError("acknowledge or refuse the outstanding offer first")
    decision = node.get("action") in _DECISIONS
    if kind in ("accept", "decline"):
        if not decision:
            raise ValueError("only a decision accepts a verdict")
    elif kind == "complete":
        if decision:
            raise ValueError("a decision requires an explicit verdict")
        if node["kind"] == "task" and not node["checked"]:
            raise ValueError("record checked source proof before completion")
    else:
        raise ValueError("unknown event kind")
    if kind != "decline" and _needs_version(node) and not _versioned(node):
        raise ValueError("an immutable version is required for this result")


def _receipts(node, events, now, holder, generation, identity, after):
    """Fold only receipts for this version and occurrence, in source order."""
    occurrence = node["ref"]
    subject = _digest(identity, occurrence)
    status = offer = last = previous = recorded = None
    stale_count, history, pending = 0, [], []
    prior_generation, prior_holder = 0, None
    for event in events:
        received = _utc(event["recorded_at"])
        occurred = _utc(event["at"])
        if previous is not None and (occurred < previous or received < recorded):
            raise ValueError("out-of-order event history")
        previous, recorded = occurred, received
        # A partial restore of the appointment must not resurrect an earlier
        # holder's receipts. Check the whole retained history, including pending
        # receipts, before discarding anything as stale.
        n, who = event["generation"], event["holder"]
        if (n < prior_generation or (n == prior_generation and who != prior_holder)
                or generation is not None and (n > generation or n == generation and who != holder)):
            raise ValueError(f"{node['ref']}: holder replacement needs a newer generation")
        prior_generation, prior_holder = n, who
        if received > now:
            pending.append(event["id"])
            continue
        history.append(event["id"])
        proof = _proof_subject(node, subject)
        if event["kind"] == "complete" and node["kind"] == "task":
            matches = node["checked"] and event["subject"] == proof
        else:
            # A pickup or verdict can precede the source check.
            matches = event["subject"] in (subject, proof)
        if not matches or who != holder or n != generation:
            # A newer response on a different version supersedes the earlier
            # chain. Restoring old bytes cannot make an earlier verdict current.
            stale_count = len(history)
            status = offer = last = None
            if event["kind"] == "reopen":
                # The unique occurrence survives clearing and restoring the
                # preceding proof. Pickups accepted after it stay attached.
                occurrence = event["id"]
                subject = _digest(identity, occurrence)
            else:
                occurrence = node["ref"]
                subject = _digest(identity, occurrence, "after", event["id"])
            continue
        if after and occurred < after:
            raise ValueError("receipt predates its prerequisite evidence")
        # Initially checked independent tasks can be reopened before the
        # source checkbox is cleared. Never re-test that past check as of now.
        source_reopen = (event["kind"] == "reopen" and len(history) == 1
                         and node["kind"] == "task" and not node["requires"]
                         and node.get("action", "work") == "work")
        _verify_event(node, event, holder, status, offer, closed=source_reopen)
        last = event
        status = event["kind"]
        if status == "reopen":
            occurrence = event["id"]
            subject = _digest(identity, occurrence)
            status = offer = None
        elif status == "offer":
            offer = event["id"]
    # A checked, independent result without any receipts can only reopen.
    # Keep that reopen independent of the checkbox it will clear.
    if node["requires"] or history:
        subject = _proof_subject(node, subject)
    return dict(occurrence=occurrence, fingerprint=subject, history=history,
                stale_events=history[:stale_count], pending_events=pending, receipt=status, event=last,
                offer=offer)


def _classify(row):
    """Return one primary state, retaining all wait reasons in the report."""
    reasons = row["reasons"]
    # A typed `hold` event on the task-event ref holds the card even when its
    # status prose names no reason at all.
    held = bool(row.get("hold") or row["inherited_holds"] or row.get("source_held")
                or row.get("event_held"))
    unknown = bool(row["ambiguous"] or row["unresolved"])
    if row.get("hold"):
        reasons.append(row["hold"])
    reasons.extend(row["inherited_holds"])
    if row.get("source_held"):
        reasons.append("source hold")
    if row.get("event_held"):
        reasons.append(row.get("event_hold_reason") or "task event hold")
    if row["ambiguous"]:
        reasons.append("unresolved source dependency or evidence")
    if row["unresolved"]:
        reasons.append("unverified outside dependency")
    if "unresolved_time" in row["date_flags"]:
        reasons.append("source timezone required")
    if row["blocking"]:
        reasons.append("prerequisites outstanding")
    if "starts_later" in row["date_flags"]:
        reasons.append("earliest start is in the future")
    if row["intent"] != "confirmed":
        reasons.append("proposal only")
        return "proposed"
    if held:
        return "held"
    if unknown:
        return "unknown"
    status = row["receipt"]
    # Dates constrain outstanding work. Rescheduling cannot revoke a valid
    # result or change its identity. Retain the timing flags for inspection.
    if (not row["blocking"] and (row["kind"] == "block" or row["holder"])
            and _is_done(row, status, bool(row["history"]))):
        return "done"
    if "unresolved_time" in row["date_flags"]:
        return "unknown"
    if row["blocking"]:
        return "waiting"
    if "starts_later" in row["date_flags"]:
        return "later"
    if row["kind"] != "block" and not row["holder"]:
        reasons.append("no confirmed holder for this appointment")
        return "unknown"
    if status in ("decline", "refuse"):
        reasons.append("follow-up required")
        return "declined" if status == "decline" else "refused"
    if status in ("accept", "complete"):
        reasons.append("reconcile the current checked source proof")
        return "waiting"
    if status in ("offer", "acknowledge"):
        reasons.append("awaiting pickup" if status == "offer" else "in progress")
        return "offered" if status == "offer" else "acknowledged"
    if _missing_result(row):
        reasons.append("immutable result version required")
        return "unknown"
    if row["checked"] and row.get("action") in _DECISIONS:
        reasons.append("awaiting an affirmative decision on this version")
    if row["stale_events"]:
        reasons.append("prior response belongs to a different subject or holder")
    return "ready"


def _project(node, events, now, display, results, times, cutoff):
    key = node["ref"]
    actor, holder, generation = _binding(node)
    row = {k: v for k, v in node.items() if k != "source_subject"}
    row.update(actor=actor, holder=holder, generation=generation, reasons=[], successors=[],
               releases=[], handoff=None, blocking=[k for k in node["requires"] if k not in results],
               unresolved=[k for k in node["requires"] if not k.startswith(key.split("::")[0] + "::")])
    row["date_flags"] = flags = _timing(node, now, display)
    if node["kind"] == "record":
        # Owning records have dates, but no occurrence, action or result. A
        # project deadline cannot complete a task or invalidate a decision.
        if events:
            raise ValueError("record timing cannot receive events")
        if "unresolved_time" in flags:
            row["reasons"].append("source timezone required")
        if row["intent"] == "proposed":
            row["reasons"].append("proposal only")
        row.update(state="record" if row["intent"] == "confirmed" else "proposed",
                   eligible=False, completed=False, occurrence=None, fingerprint=None,
                   history=[], stale_events=[], pending_events=[], receipt=None, event=None,
                   offer=None)
        return row
    after = max((times[k] for k in node["requires"] if k in times), default=None)
    identity = _identity(node, results, holder, generation)
    row.update(_receipts(node, events, cutoff, holder, generation, identity, after))
    for start in node["starts"]:
        if start != node.get("not_before"):
            inherited = _timing(dict(not_before=start, source_zone=node.get("source_zone")), now, display)
            flags.extend(flag for flag in inherited if flag not in flags)
    row["state"] = state = _classify(row)
    row["eligible"] = state == "ready" and node["kind"] != "block"
    row["completed"] = state == "done"
    if row["offer"]:
        row["handoff"] = dict(offer=row["offer"], holder=holder, generation=generation,
                              status=row["receipt"], follow_up=row.get("follow_up"))
    if row["completed"]:
        result = _digest(row["fingerprint"], row["event"], node.get("progress"))
        results[key] = row["result"] = result
        if row["event"]:
            times[key] = _utc(row["event"]["recorded_at"])
        elif after:
            times[key] = after
    return row


def _releases(item, rows):
    """One change may finish several joins. Never count them as extra actions."""
    if item["completed"] or item["kind"] in ("block", "record") or item["state"] not in (
        "ready", "proposed", "acknowledged", "offered"
    ):
        return []
    satisfied = {item["ref"]}
    frontier = list(item["successors"])
    released = set()
    while frontier:
        key = frontier.pop()
        row = rows[key]
        if (key in satisfied or not row["blocking"] or not satisfied.issuperset(row["blocking"])
                or row["ambiguous"] or _missing_result(row) or row.get("hold") or row["inherited_holds"]
                or row.get("event_held")
                or (row["intent"] == "confirmed" and row.get("source_held"))
                or any(f in row["date_flags"] for f in ("unresolved_time", "starts_later"))):
            continue
        if row["kind"] == "block":
            if row["intent"] == "confirmed" or item["intent"] == "proposed":
                satisfied.add(key)
                frontier.extend(row["successors"])
        elif row["intent"] == "proposed" and item["intent"] == "proposed":
            released.add(key)
        elif row["intent"] == "confirmed" and row["holder"]:
            released.add(key)
    return sorted(released)


def evaluate(bundle, *, at, zone, observed_at=None):
    """Project a verified bundle in dependency order. All results are private."""
    now, display = _utc(at), _zone(zone)
    cutoff = min(now, _utc(observed_at)) if observed_at else now
    events = defaultdict(list)
    for event in bundle["events"]:
        events[event["ref"]].append(event)
    rows, results, times, coverage = {}, {}, {}, {}
    for key in bundle["order"]:
        node = bundle["nodes"][key]
        rows[key] = _project(node, events[key], now, display, results, times, cutoff)
        for ref in node["requires"]:
            if ref in rows:
                rows[ref]["successors"].append(key)
        coverage[node["companion"]] = node["record"]
    for row in rows.values():
        row["successors"].sort()
        row["releases"] = _releases(row, rows)
    return dict(schema="otto.dated-work.v1", workspace=bundle["workspace"],
                revision=bundle["revision"], private=True, dispatch=False, at=at, zone=zone,
                observed_at=observed_at or at,
                day=_local(now, display).date().isoformat(), coverage=dict(sorted(coverage.items())),
                items=list(rows.values()))


def snapshot(root, paths=None, *, at, zone, overrides=None, observed_at=None):
    """Read the selected workspace data without importing any source code."""
    return evaluate(dated_source.read_sources(root, paths, overrides=overrides), at=at, zone=zone,
                    observed_at=observed_at)


def event_record(bundle, *, item, kind, actor, evidence, event_id, subject, at, zone,
                 offer=None, recorded_at=None):
    """Prepare a uniquely keyed receipt. Exact retries are no-ops, even later."""
    recorded_at = recorded_at or at
    if not isinstance(item, str) or item not in bundle["nodes"]:
        raise ValueError("select an existing qualified item")
    if bundle["nodes"][item]["kind"] == "record":
        raise ValueError("record timing cannot receive events")
    dated_source.actor(actor)
    if not (isinstance(evidence, str) and evidence and evidence.isprintable()
            and evidence == evidence.strip()):
        raise ValueError("supply non-empty single-line evidence")
    if not isinstance(event_id, str) or not re.fullmatch(r"[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)*", event_id):
        raise ValueError("invalid event id")
    if _utc(at) > _utc(recorded_at):
        raise ValueError("recording cannot precede occurrence")
    for event in bundle["events"]:
        if event["id"] == event_id:
            if (event["ref"], event["kind"], event["actor"], event["evidence"],
                event["subject"], event.get("offer")) == (item, kind, actor, evidence, subject, offer):
                return None
            raise ValueError("this event id already names a different receipt")
        if event["ref"] == item and (_utc(event["recorded_at"]) > _utc(recorded_at)
                                     or _utc(event["at"]) > _utc(at)):
            raise ValueError("out-of-order event")
    # A decision valid when made can already be stale when the operator logs
    # it. In particular a prerequisite may have reopened in the meantime.
    for instant in dict.fromkeys((at, recorded_at)):
        view = evaluate(bundle, at=instant, zone=zone)
        row = next(r for r in view["items"] if r["ref"] == item)
        if subject != row["fingerprint"]:
            raise ValueError("stale decision subject or holder")
        if (row["intent"] != "confirmed" or row["kind"] == "block" or not row["holder"]
                or row["state"] in ("held", "later", "proposed", "unknown") or row["blocking"]):
            raise ValueError("this item is held, unresolved, unconfirmed or waiting")
        event = dict(id=event_id, item=row["id"], kind=kind, actor=actor, evidence=evidence,
                     holder=row["holder"], generation=row["generation"], subject=subject, at=at,
                     recorded_at=recorded_at)
        if offer is not None:
            event["offer"] = offer
        _verify_event(row, event, row["holder"], row["receipt"], row["offer"], closed=row["completed"])
    return event
