"""Managed Pulse entry points. Delivery, check-in and source verification are separate."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tomllib
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .engine import board_sender
from .packs.boards import reviews as writer
from .packs.boards.boards import BoardFormatError, parse_message
from .packs.boards.checkin import parse_checkin
from .pulse_events import login
from .pulse_render import render_pulse
from .surfaces import instant


def add_options(pulse):
    pulse.add_argument("handle", nargs="?", help="pulse respond HANDLE fixed|explained|follow")
    pulse.add_argument("decision", nargs="?", choices=("fixed", "explained", "follow"))
    pulse.add_argument("--managed", metavar="SLOT", help="deliver this pass to the bound holder for a check-in")
    pulse.add_argument("--actor-session", help="session authorized for the current assignment")
    pulse.add_argument("--reviews", choices=("all", "pending", "fixed", "systemic"),
                       help="inspect decisions, evidence and direct reports without recording a pass")
    for key in ("did", "because", "proof", "expect", "by", "recheck", "possible-systemic"):
        pulse.add_argument("--" + key, help="response " + key.replace("-", " "))


def wants_reviews(args):
    return any(getattr(args, name, None) for name in (
        "reviews", "managed", "handle", "decision", "actor_session", "did", "proof",
        "because", "expect", "by", "recheck", "possible_systemic")) or args.scope == "respond"


@dataclass(frozen=True)
class Route:
    assignment: str
    role: str
    scope: str
    run: str
    session: str
    generation: int
    repo: str
    issue: int
    parent: str = ""
    trusted: tuple = ()
    host_bound: bool = False
    root: bool = False
    board_run: str = ""
    worker_boards: tuple[str, ...] = ()
    worker_since: datetime | None = None
    schedule_ids: tuple[str, ...] = ()

    @property
    def mailbox_run(self):
        return self.board_run or self.run

    def binding(self, workspace, slot):
        return dict(workspace="workspace:" + workspace.config.name, assignment=self.assignment,
                    role=self.role, actor=self.assignment, scope=self.scope,
                    run=self.run, session=self.session, generation=self.generation,
                    repo=self.repo, issue=self.issue, parent=self.parent, slot=slot,
                    **({"board_run": self.board_run} if self.board_run else {}))


def _routes(workspace):
    """Use comms bindings first. A review-only pilot never changes fleet scheduling."""
    from .pulse_reviews import review_comms_bindings
    bindings = review_comms_bindings(workspace)
    rows = {name: asdict(value) for name, value in bindings.items()}
    path = workspace.root / "pulse-reviews.toml"
    if not rows and path.is_file():
        with path.open("rb") as source:
            pilot = tomllib.load(source)
        if pilot.get("workspace") != workspace.config.name:
            raise ValueError("review configuration is for a different workspace")
        rows = pilot.get("bindings", {})
        if not isinstance(rows, dict):
            raise ValueError("Invalid pilot binding table")
        if "owner" in rows and "owner" in getattr(getattr(workspace.config, "comms", None), "bindings", {}):
            raise ValueError("The review pilot cannot replace a declared workspace owner")
    routes = {}
    for name, row in rows.items():
        if not isinstance(row, dict) or not isinstance(row.get("board"), str):
            continue
        board = re.fullmatch(r"(?:https://github\.com/)?([\w.-]+/[\w.-]+)(?:#|/issues/)([1-9]\d*)",
                             row.get("board") or "")
        if (not board or type(row.get("generation")) is not int or row["generation"] < 1
                or any(not isinstance(row.get(k), str) or not row[k].strip()
                       for k in ("role", "scope", "session", "run"))):
            continue
        # A carried lane keeps its original mailbox. Only the operator-controlled
        # pilot can opt in. Never infer a different run from a comment.
        board_run = ""
        if not bindings and "board_run" in row:
            board_run = row["board_run"]
            if not isinstance(board_run, str) or not re.fullmatch(r"[a-zA-Z0-9._-]+", board_run):
                raise ValueError(f"Invalid board_run for {name}")
        schedule_ids = ()
        if not bindings and "schedule_ids" in row:
            schedule_ids = row["schedule_ids"]
            if (not isinstance(schedule_ids, list)
                    or any(not isinstance(entry, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", entry)
                           for entry in schedule_ids)):
                raise ValueError(f"Invalid schedule_ids for {name}")
            schedule_ids = tuple(dict.fromkeys(schedule_ids))
        workers = row.get("worker_boards", []) if not bindings else []
        if (not isinstance(workers, list) or len(workers) > 32 or
                any(not isinstance(key, str) or not re.fullmatch(re.escape(board[1]) + r"#[1-9]\d*", key)
                    for key in workers) or workers and not row["scope"].startswith("lane:")):
            raise ValueError(f"Invalid worker_boards for {name}")
        since = row.get("worker_since")
        if workers and (not isinstance(since, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", since)):
            raise ValueError(f"Use worker_since in UTC for {name}")
        routes[name] = Route(name, row["role"], row["scope"], row["run"], row["session"],
                             row["generation"], board[1], int(board[2]), row.get("reports_to") or "",
                             tuple(row.get("trusted") or ()), not bindings, row.get("root", False), board_run,
                             tuple(dict.fromkeys(workers)), instant(since) if workers else None,
                             schedule_ids=schedule_ids)
    return routes


def _check_session(route, session):
    if route.host_bound:
        try:
            actual = Path("/var/lib/cloud/data/instance-id").read_text().strip()
        except OSError as exc:
            raise ValueError("Cannot verify the active host for this review assignment") from exc
        if actual != route.session:
            raise ValueError("This host does not hold the current review assignment")
        session = session or actual
    if not session or session != route.session:
        raise ValueError("Current assignment and actor session do not match")


def _destination(route, routes, to, session):
    """The check-in stays on the holder's own board or goes to its named parent."""
    if to in ("self", route.assignment):
        return session in (route.session, "all")
    if route.host_bound and route.role == "lead" and session == "all":
        # The existing Lead distribution list is checked against its previous
        # STATUS by the sender. It is not a new escalation route.
        return "owner" in {member.strip() for member in to.split(";")}
    parents = [r for r in routes.values() if r.run == route.run
               and route.parent in (r.assignment, r.role)]
    return (len(parents) == 1 and parents[0].assignment == to and
            session == parents[0].session)


def checkin_sender(args, workspace):
    """Select a private assignment profile only for its actual check-in."""
    route = _routes(workspace).get(args.role)
    if (route and args.actor == route.assignment and args.actor_session == route.session
            and args.repo == route.repo and args.issue == route.issue and args.run == route.mailbox_run):
        return board_sender.assignment(route.assignment, route.session, route.trusted)
    return board_sender.assignment(args.actor, args.actor_session)


def _probe_sender(route, install=None, initialize=False):
    """Read-only unless explicitly enrolling. Never claims GitHub accepted a write."""
    from . import effects
    from .send import Destination
    with board_sender.assignment(route.assignment, route.session, route.trusted):
        path, poster = board_sender.resolve(
            route.repo, installing=install, initialize=initialize)
        if not initialize:
            board_sender.verify_store(path)
        target = f"/repos/{route.repo}/issues/{route.issue}"
        effects.board_credentials(Destination("github", target, poster, poster))
        if initialize:
            board_sender.initialize_store(path, route.assignment)
        if install is not None or initialize:
            board_sender.provision(route.assignment, route.session, route.repo, path, poster)
            if effects.board_binding(route.repo) != (path, poster):
                raise ValueError("Board sender changed during enrollment")


def _sender_status(route, install=None, initialize=False):
    try:
        _probe_sender(route, install, initialize)
    except ValueError as exc:
        # The resolver and credential boundary provide fixed, non-secret errors.
        return dict(state="blocked", reason=str(exc))
    except OSError:
        return dict(state="blocked", reason="Board sender state unavailable")
    return dict(state="ready", reason="Journal and repository access checked. Publication unverified.")


def sender_command(args, workspace, emit):
    route = _routes(workspace).get(args.assignment)
    if not route or not route.trusted:
        raise ValueError("Use a current board assignment with a trusted sender")
    _check_session(route, args.actor_session)
    status = _sender_status(route, args.install, args.initialize)
    emit(json.dumps(status, sort_keys=True) if args.json else
         f"Board sender {status['state']} · {status['reason']}")
    return 0 if status["state"] == "ready" else 1


def review_binding(args, workspace, config):
    """Only attach staged entries on the exact authorized check-in path."""
    if os.getenv("OTTO_PULSE_REVIEWS") == "off":
        return None
    routes = _routes(workspace)
    route = routes.get(args.role)
    if not route:
        return None
    binding = route.binding(workspace, args.slot)
    receipt = writer.active_pass(workspace.root, binding)
    if not receipt:
        return None
    _slot(route, args.slot, args.actor_session, datetime.now(timezone.utc))
    # Resolve the deployment pair again. Read-side login aliases are unsafe
    # here: a bare slug can publish as [bot] but cannot confirm the write.
    from .effects import board_binding
    board_binding(route.repo)
    session = getattr(args, "to_session", None) or (
        route.session if args.to in ("self", route.assignment) else "all")
    if not _destination(route, routes, args.to, session):
        raise ValueError("Check-in recipient is outside the review route")
    if route.host_bound:
        if session == "all" and args.to not in ("self", route.assignment):
            if receipt.get("recipients") != [args.to, session]:
                raise ValueError("Keep the existing STATUS recipients for this review")
        _recheck_claim(route, args.slot, receipt.get("claim"))
    if args.run != route.mailbox_run or any(getattr(args, k) != binding[k] for k in ("actor", "repo", "issue")):
        raise ValueError("Managed Pulse and check-in assignment or destination differ")
    return binding


def _slot(route, slot, session, now):
    if os.getenv("OTTO_PULSE_REVIEWS") == "off":
        raise ValueError("Managed Pulse is disabled. Read Pulse without --managed.")
    _check_session(route, session)
    if not slot or not slot.isprintable() or any(ch.isspace() for ch in slot):
        raise ValueError("Use the existing check-in slot with --managed SLOT")
    if route.host_bound:
        owner, _, stamp = slot.partition("@")
        if not stamp:
            raise ValueError(
                f"Slot {slot!r} has no UTC timestamp; the managed check-in needs "
                f"<owner>@<UTC>")
        if owner != "slot:" + route.assignment and owner not in route.schedule_ids:
            raise ValueError(
                f"Slot owner {owner!r} is not declared for this assignment; accepted "
                f"owners are `slot:{route.assignment}` or an id listed in "
                f"schedule_ids, currently {list(route.schedule_ids)}")
        if not -120 <= (now - instant(stamp)).total_seconds() <= 7200:
            raise ValueError("Slot is outside this check-in window")
        runtime = os.environ.get("OTTO_LANE_ROLE")
        if runtime and runtime not in (route.assignment, route.role):
            raise ValueError("Runtime role and assignment differ")


def _until(value, now):
    if match := re.fullmatch(r"([1-9]\d*)([mh])", value):
        minutes = int(match[1]) * (60 if match[2] == "h" else 1)
        if minutes > 1440:
            raise ValueError("Recheck within 24 hours")
        end = now + timedelta(minutes=minutes)
    elif re.fullmatch(r"\d\d:\d\dZ", value):
        end = instant(f"{now.date()}T{value}")
        if end <= now:
            end += timedelta(days=1)
    else:
        end = instant(value)
    if not now < end <= now + timedelta(days=1):
        raise ValueError("Name a future time within 24 hours")
    return end.isoformat()


def _respond(args, workspace, binding, now):
    if not args.decision or not args.handle:
        raise ValueError("Use pulse respond HANDLE fixed|explained|follow")
    receipt = writer.active_pass(workspace.root, binding)
    if not receipt:
        raise ValueError("No matching managed pass. Run Pulse for this assignment and slot first.")
    items = [item for item in receipt["items"] if item.get("handle") == args.handle]
    if len(items) != 1:
        raise ValueError(f"{args.handle} is outside this pass or has changed. Read the managed slot again.")
    item = items[0]
    prior = writer.existing_response(workspace.root, binding, receipt["id"], item["id"])
    # Resolve relative times against the original answer on an idempotent retry.
    answered = instant(prior["at"]) if prior else now
    required = {"fixed": ("did",), "explained": ("because", "recheck"),
                "follow": ("did", "expect", "by")}[args.decision]
    response = {k: item[k] for k in ("id", "occurrence", "revision")}
    response.update(kind=args.decision, at=now.isoformat(), pass_id=receipt["id"])
    for key in ("proof", "did", "because", "expect", "by", "recheck", "possible_systemic"):
        value = (getattr(args, key) or "").strip()
        option = "--" + key.replace("_", "-")
        if not value:
            if key == "proof" or key in required:
                raise ValueError(f"{args.decision} requires {option}")
            continue
        if key not in required and key not in ("proof", "possible_systemic"):
            raise ValueError(f"{option} does not apply to {args.decision}")
        if len(value) > 500 or not value.isprintable():
            raise ValueError(f"{option} needs one short line")
        if key in ("by", "recheck"):
            value = _until(value, answered)
            deadline = item.get("spec", {}).get("deadline", item.get("due"))
            if deadline and answered < instant(deadline) < instant(value):
                raise ValueError("This would extend the source deadline")
        response[key] = value
    if prior:
        if any(response.get(k) != prior.get(k) for k in set(prior) | set(response) if k != "at"):
            raise ValueError("Already answered in this pass. Re-read changed evidence before replacing it.")
        return prior
    writer.stage_response(workspace.root, binding, response)
    return response


def _malformed_check_in(post, error):
    """One check-in-shaped post the codec refuses, named for the reader.

    The board grammar is the one this reader parses, so a post written in it
    that will not parse is a real check-in that never landed: it is named with
    its comment URL and the parse error rather than dropped in silence, and the
    rest of the history is still returned.
    """
    return f"Malformed check-in at {post.url} (comment {post.comment_id}): {error}"


def _message(post, route, extra_types=None):
    if (post.edited or post.type != "STATUS" or post.run != route.mailbox_run
            or post.board != f"{route.repo}#{route.issue}" or post.role != route.assignment
            or not route.trusted or login(post.author) not in {login(x) for x in route.trusted}):
        return None
    msg = parse_message(post.body, extra_types=extra_types)
    # Legacy check-ins sometimes describe the host. This only establishes
    # last board activity. A managed receipt requires the canonical session.
    matches = msg.from_session == route.session or (
        route.host_bound and not writer.has_reviews(msg.body)
        and msg.from_session == f"omp-fleet worker {route.session} (no public session URL)")
    if matches and msg.from_role == route.assignment and msg.run == route.mailbox_run:
        return msg
    return None


@dataclass(frozen=True)
class ReviewPublication:
    """Verified broker evidence projected onto the original Pulse assignment.

    Only an operator-installed reader may provide this projection. It resolves
    the native repository and object, validates the broker receipt and current
    access, and joins the original assignment at publication time. It must not
    derive a binding from the comment or consume a delivery on each read.
    An unavailable or withdrawn grant cannot be replaced by a login match.
    """

    receipt_id: str
    url: str
    author_id: int
    content_sha256: str
    binding: dict
    grant_valid: bool


class Observations:
    """Consume only previously trusted posts, from the same source read as Pulse."""

    def __init__(self, workspace, routes, *, verify_historical=None, read_publication=None):
        self.workspace = workspace
        # One reader, one grammar: this reader parses with the workspace's own declared
        # board types, as every other board reader does (`bootstrap/pulse.py`, the wake
        # reader), so a declared type is never refused here as a malformed check-in.
        self.extra_types = workspace.config.board_type_extensions
        self.routes = routes
        self.contacts = routes
        self.directory = _routes(workspace)
        self.reported = {}
        self.sender_faults = {}
        self.records = []
        self.posts = []
        self.whole = set()
        self.gaps = []
        self.history_gaps = []
        self.dispatch_rows = ()
        self.anchors = {}
        self.verify_historical = verify_historical or writer.confirmed
        self.read_publication = read_publication
        self.last = {}
        self.worker_boards = {board: route.scope for route in routes.values()
                              for board in route.worker_boards}

    def _publication(self, post, route, binding):
        """Resolve by native location alone. No sender-supplied receipt selector."""
        failure = "refused"
        expected = f"https://github.com/{route.repo}/issues/{route.issue}#issuecomment-{post.comment_id}"
        if (type(post.comment_id) is int and post.comment_id > 0 and post.url == expected
                and type(post.author_id) is int and post.author_id > 0 and not post.edited):
            try:
                record = self.read_publication(route.repo, route.issue, post.comment_id)
            except OSError:
                failure = "unavailable"
            except ValueError:
                failure = "refused"
            else:
                if record is None:
                    failure = "missing"
                elif (isinstance(record, ReviewPublication) and record.grant_valid is True
                      and isinstance(record.receipt_id, str) and record.receipt_id.strip()
                      and record.url == expected and type(record.author_id) is int
                      and record.author_id == post.author_id
                      and record.content_sha256 == hashlib.sha256(post.body.encode("utf-8")).hexdigest()
                      and type(record.binding) is dict and record.binding == binding
                      and all(type(value) is type(binding[key]) for key, value in record.binding.items())):
                    return True
        self.history_gaps.append(f"Review publication {failure} at {post.url}")
        return False

    def __call__(self, history, whole):
        self.whole.update(whole)
        self.posts = history
        for board in sorted(self.worker_boards.keys() - self.whole):
            self.gaps.append(f"{board} worker coverage incomplete")
        if self.read_publication is not None:
            # One native comment can appear in both overlapping page reads.
            # Conflicting copies cannot establish an immutable publication.
            unique = {}
            for index, post in enumerate(history):
                key = ((post.board, post.comment_id) if post.type == "STATUS" and post.comment_id
                       else ("unkeyed", index))
                if key in unique and post != unique[key]:
                    if unique[key] is not None:
                        self.history_gaps.append(f"Conflicting review observations at {post.url}")
                    unique[key] = None
                else:
                    unique[key] = post
            history = [post for post in unique.values() if post is not None]
        for post in sorted(history, key=lambda p: (p.at, p.comment_id or 0)):
            route = self.routes.get(post.role)
            if not route:
                continue
            try:
                msg = _message(post, route, self.extra_types)
            except BoardFormatError as exc:
                self.history_gaps.append(_malformed_check_in(post, exc))
                continue
            if not msg:
                try:
                    record = self._historical(post, route)
                except BoardFormatError as exc:
                    self.history_gaps.append(_malformed_check_in(post, exc))
                    continue
                if record:
                    self.records.append(record)
                continue
            self.last[post.role] = {"at": post.at.isoformat(), "url": post.url,
                                    "recipients": [msg.to_role, msg.to_session]}
            if not writer.has_reviews(msg.body):
                # A fallback STATUS reports a fault, never a completed review.
                if ("pulse-sender: blocked" in msg.body.splitlines() or
                        any(line.startswith("WRONG:") and "comms check-in" in line
                            and "blocked" in line and "pre-send" in line and "OTTO_BOARD_" in line
                            for line in msg.body.splitlines())):
                    self.sender_faults[post.role] = post.url
                continue
            data = writer.decode_reviews(msg.body)
            checkin = parse_checkin(msg.body)
            if not data or not checkin or not self._matches(data, msg, route, checkin, post):
                record = self._historical(post, route)
                if record:
                    self.records.append(record)
                else:
                    self.gaps.append(f"Unverified review at {post.url}")
                continue
            # Shared senders can describe a review. They cannot establish
            # which assignment ran it from self-declared headers alone.
            identities = [r for r in self.directory.values()
                          if login(post.author) in {login(author) for author in r.trusted}]
            if self.read_publication is not None:
                verified = self._publication(post, route, data["binding"])
            else:
                verified = len(identities) == 1 or writer.confirmed(
                    self.workspace.root, data["binding"], msg.body, post.url)
            if not verified:
                self.reported[post.role] = dict(url=post.url, at=post.at.isoformat(),
                                                responses=len(data["responses"]))
                if post.role in self.sender_faults:
                    self.reported[post.role]["after_fault"] = self.sender_faults[post.role]
                continue
            self.sender_faults.pop(post.role, None)
            self.reported.pop(post.role, None)
            self.records.append(dict(data, url=post.url, completed=checkin["state"] != "failed",
                                     completed_at=post.at.isoformat()))

        for record in self.records:
            reference = writer.checkpoint(record)
            if reference:
                self.anchors.setdefault(reference["url"], []).append((reference, record))
        positions = {record["url"]: index for index, record in enumerate(self.records)}
        for record in self.records:
            receipt = record["receipt"]
            if "checkpoint" in receipt and not self._anchor(receipt["checkpoint"], record):
                self.history_gaps.append(f"Review history checkpoint unavailable at {record['url']}")
            if receipt.get("history_gap") and not self._republished(record, positions):
                self.history_gaps.append(f"Review history coverage incomplete at {record['url']}")

    def _republished(self, gapped, positions):
        """Is this gap superseded by a later clean pass of the same lineage?

        A gap states what one publication could not carry, never that the route
        lost the work for good: an answer stays staged until a checked send
        publishes it, so a later pass that composes under the board budget and
        continues from this pass or a later one has carried that work already.
        Only the gapped publication's own verified anchor chain can retire it:
        a clean pass on another assignment never carried these answers forward,
        however its own chain is ordered on the board.
        """
        for later in self.records[positions[gapped["url"]] + 1:]:
            if later["receipt"].get("history_gap"):
                continue
            if self._carried_forward(later, gapped["url"]):
                return True
        return False

    def _carried_forward(self, carrier, url):
        """Does this pass's verified anchor chain reach the gapped publication?"""
        seen = set()
        while carrier is not None and carrier["url"] not in seen:
            if carrier["url"] == url:
                return True
            seen.add(carrier["url"])
            carrier = self._anchor(carrier["receipt"].get("checkpoint"), carrier)
        return False

    def _anchor(self, reference, carrier):
        if (not isinstance(reference, dict) or type(reference.get("version")) is not int
                or reference["version"] != 1 or not isinstance(reference.get("url"), str)
                or reference["url"] == carrier["url"]):
            return None
        candidates = self.anchors.get(reference["url"], ())
        if len(candidates) != 1:
            return None
        expected, original = candidates[0]
        scope = ("workspace", "run", "scope", "assignment", "repo", "issue", "board_run")
        if (expected != reference or any(carrier["binding"].get(key) != original["binding"].get(key)
                                        for key in scope)
                or instant(original["completed_at"]) > instant(carrier["completed_at"])):
            return None
        return original

    def checked_records(self):
        for record in self.records:
            receipt = record["receipt"]
            prior = []
            for entry in receipt.get("prior", []):
                if "delivery_ref" not in entry:
                    prior.append(entry)
                    continue
                original = self._anchor(entry["delivery_ref"], record)
                if (not original or original["binding"] != entry.get("binding")
                        or original["receipt"]["id"] != entry.get("id")):
                    self.history_gaps.append(f"Original review delivery unavailable at {record['url']}")
                    continue
                prior.append(dict(original["receipt"], binding=original["binding"]))
            yield dict(record, receipt=dict(receipt, prior=prior))

    def _historical(self, post, route):
        """Resolve an original retired assignment without relaxing current STATUS checks."""
        if (post.edited or post.type != "STATUS" or post.run != route.mailbox_run
                or post.board != f"{route.repo}#{route.issue}" or post.role != route.assignment
                or not writer.has_reviews(post.body)):
            return None
        msg = parse_message(post.body, extra_types=self.extra_types)
        checkin = parse_checkin(msg.body)
        data = writer.decode_reviews(msg.body)
        if not checkin or not data:
            return None
        original = data["binding"]
        expected = route.binding(self.workspace, checkin["slot"])
        generation = original.get("generation")
        if (type(generation) is not int or not 0 <= generation < route.generation
                or not original.get("session") or msg.from_session != original["session"]
                or msg.from_role != route.assignment or msg.run != route.mailbox_run
                or original != dict(expected, generation=generation, session=original["session"],
                                    parent=original.get("parent"))
                or not self._matches(data, msg, route, checkin, post, historical=original)):
            return None
        if self.read_publication is not None:
            if not self._publication(post, route, original):
                return None
        elif not self.verify_historical(self.workspace.root, original, msg.body, post.url):
            return None
        return dict(data, url=post.url, completed=checkin["state"] != "failed",
                    completed_at=post.at.isoformat())

    def _matches(self, data, msg, route, checkin, post, *, historical=None):
        slot = checkin["slot"]
        if historical is None and not _destination(route, self.directory, msg.to_role, msg.to_session):
            return False
        expected = historical or route.binding(self.workspace, slot)
        name = self.workspace.config.name
        if msg.message_id != f"checkin:{name}:{route.assignment}:{slot}" or data["binding"] != expected:
            return False
        receipt = data["receipt"]
        # Never accept a nested claim for another holder, actor or board.
        prior = receipt.get("prior", [])
        if (not isinstance(prior, list) or type(receipt.get("complete")) is not bool
                or not post.url or any(not isinstance(answer, dict) for answer in data["responses"])):
            return False
        if receipt.get("binding", expected) != expected:
            return False
        for record in prior:
            if (not isinstance(record, dict) or "prior" in record
                    or any(key in record for key in ("completed", "completed_at", "url"))
                    or not isinstance(record.get("items"), list)):
                return False
            original = record.get("binding", expected)
            if not isinstance(original, dict) or original != dict(expected, slot=original.get("slot")):
                return False
        try:
            if (not isinstance(receipt.get("id"), str)
                    or not re.fullmatch(r"[a-f0-9]{24}", receipt["id"])
                    or not isinstance(receipt.get("items"), list)
                    or "completed" in receipt or "completed_at" in receipt or "url" in receipt):
                return False
            if instant(receipt["at"]) > post.at + timedelta(minutes=2):
                return False
            return all(isinstance(item, dict) and all(isinstance(item.get(k), str)
                       for k in ("id", "revision", "occurrence")) for item in receipt["items"])
        except (TypeError, ValueError, KeyError):
            return False


def _route_graph(workspace, routes):
    from .pulse_reviews import ReviewRoute
    return tuple(ReviewRoute("workspace:" + workspace.config.name, route.run, name, route.role,
                             route.scope, route.parent, route.root)
                 for name, route in routes.items())


def review_parents(workspace):
    """Direct review routes for ordinary Pulse. Never infer a Lead from a CC."""
    from .pulse_reviews import review_parent
    try:
        routes = _routes(workspace)
    except (OSError, ValueError, TypeError):
        # A broken pilot must not prevent ordinary Pulse. Keep responsibility local.
        return {}
    graph = _route_graph(workspace, routes)
    result = {}
    for name, route in routes.items():
        parent, _ = review_parent(graph, workspace="workspace:" + workspace.config.name,
                                  run=route.run, assignment=name, scope=route.scope)
        result[route.mailbox_run, f"{route.repo}#{route.issue}", name, route.scope] = (
            route.run, parent.assignment if parent else "")
    return result


def _handle(index):
    prefix, end = divmod(index, 26)
    return (_handle(prefix - 1) if prefix else "") + chr(65 + end)


def _records(workspace, observations, binding, managed):
    """Public views never include unpublished local responses or private delivery history."""
    rows = list(observations.checked_records())
    if managed:
        known = {row["receipt"]["id"] for row in rows}
        observations.local = writer.history(workspace.root, binding)
        for row in observations.local:
            receipt = row["receipt"]
            if receipt["id"] in known:
                continue
            # A local publication receipt whose post can no longer be read is
            # not a substitute for the current unedited board record.
            if row["url"]:
                row = dict(row, completed=False, responses=[], url=None)
            rows.append(row)
    return rows


def _findings(workspace, document, routes, route, records, observations, read_source):
    from .pulse_review_sources import collect_sources, worker_replies
    from .pulse_reviews import ReviewEvidence, reconcile_reviews, review_records, response_delivered

    passes, responses = review_records(records)
    # A partial board read might hide the very answer we are looking for.
    if observations.gaps or any(f"{r.repo}#{r.issue}" not in observations.whole
                                for r in observations.routes.values()):
        from dataclasses import replace
        passes = tuple(replace(p, complete=False) for p in passes)
    responses = tuple(answer for answer in responses if response_delivered(answer, passes)
                      and instant(answer.at) <= instant(document["generated_at"]))
    assignments = {name: name for name, r in routes.items() if r.run == route.run}
    roots = [r.assignment for r in routes.values()
             if r.run == route.run and r.scope == document["workspace"]]
    if len(roots) == 1:
        assignments[""] = roots[0]
    specs, evidence, holds, custody = collect_sources(
        workspace, document, run=route.run, assignments=assignments, records=records,
        posts=observations.posts, responses=responses, read=read_source,
        dispatch_rows=getattr(observations, "dispatch_rows", ()))
    for contact in getattr(observations, "contacts", {}).values():
        if contact.worker_boards and contact.run == route.run:
            for spec, fact in worker_replies(document, contact, observations.posts, observations.whole):
                specs += (spec,)
                evidence += (fact,)
    # The board records what a holder saw, never the truth of a claim. Reuse
    # local observations only to reconstruct the timeline before today's read.
    timeline = list(evidence)
    for record in getattr(observations, "local", ()):
        for item in record["receipt"]["items"]:
            for previous in item.get("observations", ()):
                timeline.append(ReviewEvidence(**previous))
    subjects = {(e.scope, e.target, e.outcome) for e in evidence}
    for spec in specs:
        if (spec.scope, spec.target, spec.outcome) not in subjects:
            timeline.append(ReviewEvidence(spec.workspace, spec.run, spec.scope, spec.target,
                                           spec.outcome, document["generated_at"], "unread", None,
                                           authoritative=True))
    findings = reconcile_reviews(specs, timeline, now=document["generated_at"], passes=passes,
                                 responses=responses, holds=holds, custody=custody)
    return findings, passes, responses


def _supervision(routes, observations, passes, responses, findings):
    from collections import Counter
    result = []
    for name in sorted(routes):
        runs = [p for p in passes if p.actor.assignment == name]
        sent = observations.last.get(name, {})
        answers = [r for r in responses if r.actor.assignment == name]
        last = max(answers, key=lambda a: instant(a.at), default=None)
        owned = [f for f in findings if f.spec.assignment == name]
        result.append(dict(
            assignment=name, last_run=max((p.completed_at for p in runs if p.completed
                                           and p.completed_at), key=instant, default=""),
            delivered_at=max((p.at for p in runs), key=instant, default=""),
            posted_at=sent.get("at", ""), url=sent.get("url", ""),
            reported=observations.reported.get(name),
            sender_fault=observations.sender_faults.get(name),
            last_action=(last.did or last.because) if last else "",
            verified_at=max((f.verified_at for f in owned if f.verified_at), key=instant, default=""),
            counts=dict(Counter(f.state for f in owned))))
    return result


def _item(row):
    fields = ("handle", "id", "occurrence", "revision", "state", "required", "spec", "due")
    return dict({key: row[key] for key in fields}, observations=row["evidence"],
                eligible_at=row["miss_eligible_at"], miss_eligible=bool(row["miss_eligible_at"]))


def _answer(response, systemic):
    if not response:
        return None
    data = asdict(response)
    if not systemic:
        data.pop("possible_systemic", None)
    data["actor"] = response.actor.assignment
    return data


def _checkpoint(finding, assignment):
    """Keep the last elapsed check stable after the holder renews a follow-up."""
    end = instant(finding.as_of)
    for answer in reversed(finding.responses):
        if answer.actor.assignment != assignment or answer.revision != finding.revision:
            continue
        when = answer.checkpoint
        if when and instant(when) <= end:
            return when
        end = instant(answer.at)
    return ""


def _view(args, workspace, document, route, routes, observations, read_source, *, parent=None):
    from .pulse_reviews import (ReviewRoute, _expected_dispatch_rows, review_answered, review_routes,
                                reviews_for, systemic_reviews)
    binding = route.binding(workspace, args.managed)
    records = _records(workspace, observations, binding, args.managed)
    findings, passes, responses = _findings(workspace, document, routes, route, records,
                                            observations, read_source)
    graph = _route_graph(workspace, routes)
    mode = args.reviews or "fast"
    name = route.assignment
    # Project supervision only after assigning findings to the real holders.
    # This node cannot own work, publish STATUS or appear in a pass binding.
    if parent and parent["state"] == "resolved":
        graph += (ReviewRoute(document["workspace"], route.run, route.parent, route.parent, root=True),)
        name = args.for_role
        # An orphaned instruction or old receipt cannot bind the projected role.
        findings = tuple(f for f in findings if f.spec.assignment != route.parent)
    selected = reviews_for(findings, graph, workspace=document["workspace"], run=route.run,
                           assignment=name, mode=args.reviews or "all")
    groups = [asdict(g) for g in systemic_reviews(selected)] if mode == "systemic" else []
    if mode == "systemic":
        grouped = {ident for group in groups for ident in group["findings"]}
        selected = tuple(f for f in selected if f.id in grouped or
                         any(a.possible_systemic for a in f.responses))
    all_exceptions = review_routes(findings, graph)
    exceptions = [ex for ex in all_exceptions if ex.recipient == name or
                  (not ex.recipient and ex.owner == name)]
    escalated = {ex.finding_id: ex for ex in exceptions if ex.recipient == name}
    by_id = {}
    seen = set()
    for record in records:
        receipt = record["receipt"]
        if record["binding"]["assignment"] != name:
            continue
        for item in receipt["items"]:
            key = item["id"], item["occurrence"], item["revision"]
            if record["binding"]["slot"] == args.managed and item.get("handle"):
                by_id[key] = item["handle"]
            if record["completed"] and receipt.get("complete"):
                seen.add((*key, item.get("state")))
    rows = []
    comparison = []
    index = 0
    targets = [finding.spec.target for finding in selected]
    # Surface the contemporaneous consumer context without changing the
    # obligation, its proof, a previous explanation or the delivery receipt.
    hold_context = {(row["id"], row["scope"]): row.get("reason")
                    for row in document.get("concerns", ()) if row.get("review_basis")}
    expected_reasons = {(target, row["scope"]): row["reason"]
                        for row, target in _expected_dispatch_rows(document, route.run)}
    for finding in selected:
        key = finding.id, finding.occurrence, finding.revision
        # A checked answer was already published with the previous receipt.
        # Compare source facts and exceptions, not the echo of that answer.
        ex = escalated.get(finding.id)
        latest_miss = ex.latest_miss if ex else ""
        attention = _checkpoint(finding, name)
        if finding.state in ("contradicted", "authority-gap", "superseded", "verified"):
            attention = finding.state
        comparison.append((*key, attention, ex.reason if ex else "", latest_miss))
        new = (*key, finding.state) not in seen
        if mode == "fast" and (finding.state == "superseded" or
                               not new and finding.state in ("verified", "explained", "follow")):
            continue
        answered = review_answered(finding, name, latest_miss)
        required = (finding.spec.assignment == name or ex is not None) and (
            finding.state not in ("verified", "superseded") and not answered)
        handle = ""
        if args.managed and required:
            while _handle(index) in by_id.values():
                index += 1
            handle = by_id.setdefault(key, _handle(index))
        row = dict(id=finding.id, occurrence=finding.occurrence, revision=finding.revision,
                   handle=handle, new=new, required=required, spec=asdict(finding.spec),
                   state=finding.state, due=finding.due,
                   reason=finding.reason or expected_reasons.get((finding.spec.target, finding.spec.scope), ""),
                   actor=name if required else finding.spec.assignment,
                   action=finding.action, response_state=finding.response_state,
                   evidence=[asdict(e) for e in finding.evidence],
                   proof=next((e.source for e in finding.evidence if e.source != "unread"), ""),
                   coverage=finding.coverage, verified_at=finding.verified_at,
                   first_seen=finding.first_seen, eligible_at=finding.eligible_at,
                   miss_eligible_at=finding.miss_eligible_at if finding.spec.assignment == name else "",
                   historical_misses=[
                       dict(assignment=delivery.actor.assignment, at=delivery.completed_at,
                            pass_id=delivery.id, url=delivery.url)
                       for delivery in finding.historical_misses
                       if delivery.actor.assignment == name or ex and delivery.actor.assignment == ex.owner
                   ],
                   hold=asdict(finding.hold) if finding.hold else None,
                   response=_answer(finding.response, mode == "systemic"),
                   responses=[_answer(answer, mode == "systemic") for answer in finding.responses])
        if context := hold_context.get((finding.spec.target, finding.spec.scope)):
            row["hold_context"] = context
        if ex:
            row.update(action=ex.detail or "Review with the holder and agree a new route",
                       reason=ex.reason)
            if answered:
                report = next(a for a in finding.satisfied_responses if a.actor.assignment == name)
                row.update(actor=name, response=_answer(report, mode == "systemic"),
                           response_state="recorded", due=report.checkpoint or finding.due,
                           action="Check the result of your review")
        if mode == "systemic":
            row["systemic"] = next((a.possible_systemic for a in reversed(finding.responses)
                                    if a.possible_systemic), "")
        rows.append(row)
    rows.sort(key=lambda row: (not row["required"], not row["new"]))
    total = len(rows)
    if args.managed and not args.full:
        rows = rows[:3]
    gaps = [*observations.gaps, *observations.history_gaps]
    if document.get("expected_dispatch_coverage") == "unknown":
        gaps.append("Expected dispatch coverage incomplete")
    for item, _ in _expected_dispatch_rows(document, route.run):
        owner = routes.get(item["dispatcher"])
        if owner is None or owner.run != route.run:
            gaps.append(f'Expected dispatch assignment unavailable for {item["scope"]}')
    for contact in observations.contacts.values():
        board = f"{contact.repo}#{contact.issue}"
        if board not in observations.whole:
            gaps.append(f"{board} coverage incomplete")
    reports = _supervision(observations.contacts, observations, passes, responses, findings)
    # A transport exception is scoped to the direct report. It must not be
    # counted as a review omission or used as evidence that work was performed.
    routed = [asdict(ex) for ex in exceptions]
    if parent and parent["state"] == "declared":
        # The managed read did not check the external edge. Do not call it missing.
        routed = [ex for ex in routed if ex["reason"] not in ("routing-gap", "parent-routing-gap")]
    outgoing = []
    if parent and parent["state"] == "resolved":
        outgoing = [asdict(ex) for ex in all_exceptions
                    if ex.recipient == route.parent and ex.owner == route.assignment]
        parent = dict(parent, exceptions=outgoing)
    for contact in observations.contacts.values():
        fault = observations.sender_faults.get(contact.assignment)
        if not fault:
            continue
        projected = (parent and parent["state"] == "resolved" and contact.assignment == route.assignment)
        if contact.assignment == name and not projected:
            continue
        reported = observations.reported.get(contact.assignment, {})
        uncertain = reported.get("after_fault") == fault
        key = f"sender:{contact.run}:{contact.assignment}:{contact.generation}"
        fault_row = dict(id=key, finding_id=key, occurrence=key, owner=contact.assignment,
                         recipient=route.parent if projected else name,
                         reason="publication-unverified" if uncertain else "publication-blocked",
                         detail=f"{fault} · later shared report {reported['url']}" if uncertain else fault)
        if projected:
            outgoing.append(fault_row)
        if contact.assignment != name:
            routed.append(fault_row)
    return dict(assignment=name, mode=mode, slot=args.managed, managed=bool(args.managed),
                **({"parent": parent} if parent else {}),
                comparison=sorted(comparison),
                rows=rows, total=total, targets=targets, folded=total - len(rows), reports=reports,
                exceptions=routed, gaps=gaps, groups=groups)


def _receipt(binding, document, view):
    items = [_item(row) for row in view["rows"]]
    complete = not view["folded"] and not view["gaps"] and not document.get("boards_unread")
    comparison = view.pop("comparison")
    payload = json.dumps([binding, items, complete], sort_keys=True)
    return dict(id=hashlib.sha256(payload.encode()).hexdigest()[:24], at=document["generated_at"],
                complete=complete, items=items, comparison=comparison)


def _claim_sort_key(comment):
    try:
        return (instant(comment.get("created_at")), comment.get("id") or 0)
    except (TypeError, ValueError):
        return (datetime.min.replace(tzinfo=timezone.utc), comment.get("id") or 0)


def _live_claims(route, slot, read_source=None):
    """Read recent trusted bot CLAIM comments directly from the route's own board."""
    from functools import partial
    from . import gh
    from .pulse_events import _board_comments
    board = f"{route.repo}#{route.issue}"
    since = instant(slot.partition("@")[2]) - timedelta(minutes=6)
    reader = read_source if read_source is not None else partial(gh.read, operation="pulse")
    comments, gap = _board_comments(reader, board, since.strftime("%Y-%m-%dT%H:%M:%SZ"))
    trusted = {login(author) for author in route.trusted}
    prefix = f"CLAIM {route.role}@"
    claims = [c for c in comments if (c.get("body") or "").startswith(prefix)
              and (c.get("user") or {}).get("type") == "Bot"
              and login((c.get("user") or {}).get("login")) in trusted]
    return board, claims, gap


def _confirm_claim(route, observations, slot, *, read_source=None):
    """The pilot is restricted to the current holder on an existing claimed wake."""
    if not route.host_bound:
        return
    board, claims, gap = _live_claims(route, slot, read_source=read_source)
    claim = max(claims, key=_claim_sort_key, default=None)
    body = (claim.get("body") or "") if claim else ""
    parts = body.split()
    try:
        created_at = instant(claim["created_at"]) if claim else None
    except (KeyError, TypeError, ValueError):
        created_at = None
    if (gap or not claim or not created_at
            or claim.get("updated_at") != claim.get("created_at")
            or len(parts) < 2 or parts[1].removesuffix(";") != f"{route.role}@{route.session}"
            or created_at < instant(slot.partition("@")[2]) - timedelta(minutes=5)
            or ("slot=" in body and f"slot={slot};" not in body)):
        raise ValueError(f"No current, trusted {route.role} claim for this check-in on {board}")
    return claim.get("id")


def _recheck_claim(route, slot, expected, *, read_source=None):
    """Revalidate the same provider claim immediately before reserving a send."""
    _, claims, gap = _live_claims(route, slot, read_source=read_source)
    claim = max(claims, key=_claim_sort_key, default=None)
    body = (claim.get("body") or "") if claim else ""
    parts = body.split()
    if (gap or not expected or not claim or expected != claim.get("id")
            or claim.get("updated_at") != claim.get("created_at")
            or len(parts) < 2 or parts[1].removesuffix(";") != f"{route.role}@{route.session}"
            or ("slot=" in body and f"slot={slot};" not in body)):
        raise ValueError("The managed claim has expired, changed or cannot be verified")

def review_command(args, workspace, *, read, progress, branch_checks, emit, read_source=None,
                   read_dispatch=None, read_publication=None):
    """Run a bounded read, a managed delivery or a response. Only check-in sends."""
    from .pulse_hub_parent import hub_parent
    from .pulse_reviews import review_parent
    from .pulse_render import render_reviews

    if args.at or args.scope == "portfolio" or args.interventions or args.reviews and args.managed:
        raise ValueError("Use current Pulse with either --reviews or --managed on one assignment")
    respond = args.scope == "respond"
    if not respond and any((args.handle, args.decision, args.did, args.because, args.proof,
                            args.by, args.recheck, args.expect, args.possible_systemic)):
        raise ValueError("Use pulse respond HANDLE fixed|explained|follow with response options")
    if not (args.managed or args.reviews) or respond and not args.managed:
        raise ValueError("Use --managed SLOT for the original check-in")
    routes = _routes(workspace)
    route = routes.get(args.for_role)
    if read_source is None:
        from functools import partial
        from . import gh
        read_source = partial(gh.read, operation="pulse")
    external = not route and args.for_role == "chairman" and args.reviews and not args.actor_session
    hub = None
    if external:
        candidates = [r for r in routes.values() if r.role == "lead" and r.parent == args.for_role
                      and r.scope == "workspace:" + workspace.config.name and not r.root]
        if len(candidates) != 1:
            raise ValueError("Hub reviews require one workspace Lead reporting to the Chairman")
        route = candidates[0]
        hub = hub_parent(workspace, routes, route, read_source)
        if not hub or hub["state"] != "resolved":
            raise ValueError("Hub review unavailable · " + (hub or {}).get("reason", "no Hub route"))
    if not route:
        raise ValueError("Use --for with a current, fully bound review assignment")
    now = datetime.now(timezone.utc)
    binding = route.binding(workspace, args.managed)
    if args.managed:
        _slot(route, args.managed, args.actor_session, now)
    if respond:
        answer = _respond(args, workspace, binding, now)
        result = {"staged": answer["id"], "slot": args.managed}
        if writer.response_deferred(workspace.root, binding, answer):
            result["deferred"] = True
            status = f"{args.handle} was staged for a later STATUS · {args.decision} · original slot closed"
        else:
            status = f"{args.handle} staged for STATUS · {args.decision} · verification pending"
        emit(json.dumps(result) if args.json else status)
        return 0
    sender = _sender_status(route) if args.managed else None
    scope = None if route.scope == binding["workspace"] else route.scope
    if args.scope and args.scope != route.scope:
        raise ValueError("Read reviews in the assignment's bound scope")
    contacts = {route.assignment: route}
    graph = _route_graph(workspace, routes)
    for name in routes:
        parent, _ = review_parent(graph, workspace=binding["workspace"], run=route.run,
                                  assignment=name, scope=routes[name].scope)
        if not external and parent and parent.assignment == route.assignment:
            contacts[name] = routes[name]
    # The next level is needed solely to detect a direct report that missed
    # a routed exception. Ordinary descendant findings stay behind reviews_for.
    sources = dict(contacts)
    for name in routes:
        parent, _ = review_parent(graph, workspace=binding["workspace"], run=route.run,
                                  assignment=name, scope=routes[name].scope)
        if parent and parent.assignment in contacts:
            sources[name] = routes[name]
    observed = Observations(workspace, sources, read_publication=read_publication)
    observed.contacts = contacts
    report = read(workspace, scope=scope, windows=tuple(args.window), viewer=route.assignment,
                  progress=progress, branch_checks=None if external else branch_checks, review_reader=observed)
    document = report.to_dict()
    if document["workspace"] != binding["workspace"] or document["scope"] != route.scope:
        raise ValueError("Pulse returned a different workspace or scope")
    if read_dispatch is not None and not external:
        from .pulse_review_dispatch import read_dispatch_reviews

        rows = read_dispatch_reviews(read_dispatch, workspace, run=route.run,
                                     assignment=route.assignment, cutoff=instant(document["generated_at"]))
        if rows is None:
            observed.history_gaps.append("Dispatch observations unavailable")
        else:
            observed.dispatch_rows = rows
    claim = _confirm_claim(route, observed, args.managed, read_source=read_source) if args.managed else None
    if not external:
        hub = hub_parent(workspace, routes, route, None if args.managed else read_source)
    view = _view(args, workspace, document, route, routes, observed, read_source, parent=hub)
    if args.reviews:
        view.pop("comparison")
        emit(json.dumps(view, indent=2, sort_keys=True) if args.json else
             render_reviews(view, full=args.full))
        return 0
    view["sender"] = sender
    receipt = _receipt(binding, document, view)
    for record in reversed(observed.records):
        previous = record["binding"]
        if (all(previous.get(key) == binding.get(key) for key in
                ("workspace", "run", "scope", "assignment", "repo", "issue", "board_run"))
                and (reference := writer.checkpoint(record))):
            receipt["checkpoint"] = reference
            break
    if claim is not None:
        receipt.update(claim=claim, recipients=observed.last.get(route.assignment, {}).get("recipients"))
    if args.json:
        data = json.loads(report.to_json(full=args.full))
        data["reviews"] = view
        output = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if not args.full:
            from .pulse_events import SIZE_LIMIT
            if len(output.encode()) >= SIZE_LIMIT:
                raise ValueError("Managed report exceeds the compact JSON budget. Rerun with --full.")
    else:
        output = render_pulse(dict(document, reviews=view), full=args.full, viewer=route.assignment)
    emit(output)
    # A broken pipe before delivery cannot produce a receipt.
    import sys
    sys.stdout.flush()
    writer.stage_pass(workspace.root, binding, receipt)
    return 0
