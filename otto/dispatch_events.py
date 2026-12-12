"""Closed dispatch payload forms and normalization of HB observations.

The wire payload is JSON (one object); prose after a separated canonical
payload is not policy. The board envelope is always parsed by HB. TD owns the
semantic form and rejects before invoking the HB write port (RS1.12).
"""
from collections.abc import Mapping
from dataclasses import dataclass
import json
import re
from .dispatch_types import canonical_task, canonical_scope, utc, frozen


class FormError(ValueError):
    def __init__(self, path, detail):
        self.path = path or "/"
        super().__init__(f"event-form-mismatch {self.path}: {detail}")


def fail(path, detail):
    raise FormError(path, detail)


def text(value, path):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        fail(path, "expected a nonempty string")
    return value


def token(value, path):
    text(value, path)
    if any(c.isspace() for c in value):
        fail(path, "expected exact identifier")
    return value


def sha(value, path):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{40}", value):
        fail(path, "expected full 40-digit commit SHA")
    return value


def digest(value, path):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        fail(path, "expected SHA-256 digest")
    return value


def repository(value, path):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value):
        fail(path, "expected owner/repository")
    return value


def positive(value, path):
    if type(value) is not int or value < 1:
        fail(path, "expected positive integer")
    return value


def boolean(value, path):
    if type(value) is not bool:
        fail(path, "expected boolean")
    return value


def instant(value, path):
    if not isinstance(value, str):
        fail(path, "expected UTC timestamp")
    try:
        utc(value)
    except ValueError:
        fail(path, "expected UTC timestamp")
    return value


def enum(*choices):
    def check(value, path):
        if not isinstance(value, str) or value not in choices:
            fail(path, "expected one of " + ", ".join(choices))
        return value
    return check


def nullable(check):
    return lambda v, p: None if v is None else check(v, p)


def sequence(check, *, nonempty=False, unique=False):
    def validate(value, path):
        if not isinstance(value, (list, tuple)) or (nonempty and not value):
            fail(path, "expected " + ("nonempty " if nonempty else "") + "array")
        for i, item in enumerate(value):
            check(item, f"{path}/{i}")
        if unique:
            for i, item in enumerate(value):
                if item in value[:i]:
                    fail(f"{path}/{i}", "duplicate value")
        return value
    return validate


def table(value, path, required, optional=None):
    optional = optional or {}
    if not isinstance(value, Mapping):
        fail(path, "expected object")
    for key in value:
        if key not in required and key not in optional:
            fail(f"{path}/{key}", "unknown field")
    for key, check in required.items():
        if key not in value:
            fail(f"{path}/{key}", "required field missing")
        check(value[key], f"{path}/{key}")
    for key, check in optional.items():
        if key in value:
            check(value[key], f"{path}/{key}")
    return value


def obj(required, optional=None):
    return lambda v, p: table(v, p, required, optional)


def task_ref(value, path):
    try:
        return canonical_task(value)
    except ValueError as exc:
        fail(path, str(exc))


def scope_ref(value, path):
    try:
        return canonical_scope(value)
    except ValueError as exc:
        fail(path, str(exc))


def role(value, path):
    if not isinstance(value, str) or not re.fullmatch(r"role:[^/\s]+/[^/\s]+", value):
        fail(path, "expected canonical role")
    return value


def actor(value, path):
    # The trusted binding resolves the label; aliases are not authenticated
    # here. Whitespace, structured or empty actors are not wire identifiers.
    return token(value, path)


logical_ref = obj({"logical_board": token, "event_id": token})
native_ref = obj({"repository": repository, "issue": positive, "comment": positive})


def cause(value, path):
    if isinstance(value, str):
        return token(value, path)
    if isinstance(value, Mapping):
        if "logical_board" in value or "event_id" in value:
            return logical_ref(value, path)
        return native_ref(value, path)
    fail(path, "expected exact event or native comment reference")


def proof_repository(value, path):
    table(value, path, {"repository": repository, "head": sha, "base": sha,
                        "branch": token, "run": token, "attempt": positive,
                        "conclusion": token},
          {"workflow": token, "receipt": token, "evidence_refs": sequence(token, nonempty=True)})
    return value


def release_repository(value, path):
    table(value, path, {"repository": repository, "branch": nullable(token), "head": nullable(sha)})
    if (value["branch"] is None) != (value["head"] is None):
        fail(path + "/head", "branch and head must both exist or both be null")
    return value


refs = sequence(token, nonempty=True, unique=True)
notes = sequence(text)
# There is one schema per semantic kind. Distinct supported variants are
# selected explicitly by the kind and discriminants, never by trying a
# permissive fallback after a failed validation.
_DATA = {
    "reserved": ({"holder": actor, "base": sha, "repository": repository, "route": token,
                  "binding": nullable(token), "operation_id": token},
                 {"admission_ticket": token, "chatless_role": role}),
    "started": ({"binding": token, "chat": token, "base": sha, "launch_receipt": token},
                {"corrects": token}),
    "progress": ({"evidence_refs": refs},
                 {"binding": token, "resumes": token, "admission_ticket": token}),
    "proof": ({"repositories": sequence(proof_repository, nonempty=True),
               "claims_left": notes}, {"holder_chain": refs}),
    "blocked": ({"gate": token, "decider": actor, "needed_action": token, "evidence_refs": refs},
                {"reason": text, "expected_at": instant}),
    "answered": ({"stop_cause": token, "decider": actor, "decision_id": token,
                  "permitted_scope": token}, {"instruction_id": token}),
    "resume-requested": ({"stop_cause": token, "decider": actor, "instruction_id": token,
                           "permitted_scope": token}, {"decision_id": token}),
    "resume-admitted": ({"ticket": token}, {"operation_id": token, "allocation_id": token}),
    "delivery-observed": ({"binding": token, "result": enum("unknown", "queued", "read",
                           "accepted", "woken", "resumed", "refused"),
                           "receipt": token, "content_digest": digest}, {}),
    "nudge": ({}, {}),
    "released": ({"holder": actor, "reason": text, "branches": sequence(release_repository, nonempty=True),
                  "notes": notes, "stop_receipt": token}, {}),
    "merged": ({"head": sha, "verified_closure_receipt": token},
               {"repositories": sequence(release_repository, nonempty=True)}),
    "terminal-record-confirmed": ({"repository": repository, "branch": token,
                                    "accepted_heads": sequence(sha, nonempty=True),
                                    "verified_closure_receipt": token}, {}),
    "decision-recorded": ({"decision_id": token, "gate": token, "repository": repository,
                           "candidate_sha": sha, "evidence_refs": refs}, {"decision_kind": token}),
    "decision-revoked": ({"decision_id": token, "reason": text, "evidence_refs": refs}, {}),
    "scope-ask-opened": ({"owner_role": role, "request_kind": enum("action", "decision", "permission"),
                          "summary": text}, {}),
    "scope-fault-opened": ({"owner_role": role, "summary": text, "evidence_refs": refs}, {}),
    "scope-ask-resolved": ({"disposition": enum("answer", "withdraw", "supersede"),
                            "evidence_refs": refs}, {"replacement": logical_ref}),
    "scope-fault-resolved": ({"disposition": enum("repair", "authorized-disposition"),
                              "evidence_refs": refs}, {}),
}
EVENT_KINDS = frozenset(_DATA)
SCOPE_KINDS = frozenset(k for k in _DATA if k.startswith("scope-"))
CONDITION_FIELDS = {
    "id": token, "kind": enum("condition-confirmed"), "version": lambda v,p: version(v,p),
    "task": task_ref, "gate": token, "decider": actor, "authority_source": token,
    "issued_at": instant, "expires_at": instant, "evidence_refs": refs,
    "conditions": sequence(token), "revoked": boolean, "supersedes": nullable(token),
    "condition_id": token, "condition_digest": token, "card_digest": token,
    "source_digest": token,
}


def version(value, path):
    if type(value) is not int or value != 1:
        fail(path, "expected schema version 1")
    return value


def validate_condition_stamp(value, path="/stamp"):
    table(value, path, CONDITION_FIELDS)
    if utc(value["expires_at"]) <= utc(value["issued_at"]):
        fail(path + "/expires_at", "must be later than issued_at")
    return value


def validate_payload(payload):
    if not isinstance(payload, Mapping):
        fail("/", "expected a JSON object")
    kind = payload.get("kind")
    if not isinstance(kind, str) or kind not in EVENT_KINDS:
        fail("/kind", "unknown event kind")
    scoped = kind in SCOPE_KINDS
    preclaim = (kind in {"decision-recorded", "decision-revoked"} and
                isinstance(payload.get("data"), Mapping) and
                payload["data"].get("kind") == "condition-confirmed")
    required = {"version": version, "event_id": token, "kind": enum(kind),
                "run": token, "actor": actor, "subject": logical_ref if scoped else actor,
                "causes": sequence(cause, unique=True), "data": lambda v,p: None}
    if scoped:
        required["scope"] = scope_ref
    else:
        required["task"] = task_ref
        if not preclaim:
            required["attempt"] = token
    table(payload, "", required)
    data = payload["data"]
    if preclaim:
        validate_condition_stamp(data, "/data")
        if data["task"] != payload["task"] or data["decider"] != payload["actor"]:
            fail("/data", "condition subject and checker must match the event")
        if data["revoked"] != (kind == "decision-revoked"):
            fail("/data/revoked", "must match event kind")
        if payload["subject"] != data["id"]:
            fail("/subject", "must name the condition decision")
        return frozen(payload)
    req, opt = _DATA[kind]
    table(data, "/data", req, opt)
    if kind == "reserved":
        if payload["attempt"] != payload["event_id"]:
            fail("/attempt", "reservation must name itself")
        if data["binding"] is None:
            if "chatless_role" not in data or "admission_ticket" in data:
                fail("/data/chatless_role", "explicit chatless role without admission required")
        elif "admission_ticket" not in data or "chatless_role" in data:
            fail("/data/admission_ticket", "worker allocation requires admission ticket")
    if kind == "scope-ask-resolved":
        if ("replacement" in data) != (data["disposition"] == "supersede"):
            fail("/data/replacement", "required only for supersede")
    for field in ("branches", "repositories"):
        if field in data:
            repos = [entry["repository"].lower() for entry in data[field]]
            if len(set(repos)) != len(repos):
                fail("/data/" + field, "duplicate repository")
    return frozen(payload)


@dataclass(frozen=True)
class EventForm:
    board_type: str
    event_kind: str
    schema: str
    formatter: str

    def __post_init__(self):
        if self.event_kind not in EVENT_KINDS:
            fail("/kind", "unknown event kind")
        if self.schema != f"dispatch.{self.event_kind}-form":
            fail("/schema", "unregistered dispatch schema")
        if self.formatter != f"dispatch.{self.event_kind}-format":
            fail("/formatter", "unregistered dispatch formatter")


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            fail("/" + key, "duplicate JSON field")
        out[key] = value
    return out


def _constant(value):
    fail("/", f"non-JSON value {value}")


def parse_payload(body):
    try:
        value = json.loads(body, object_pairs_hook=_pairs, parse_constant=_constant)
    except json.JSONDecodeError as exc:
        fail("/", "invalid JSON: " + exc.msg)
    return value


def plain(value):
    if isinstance(value, Mapping):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


class Forms:
    """Immutable type/kind registry used by the TD port in both directions."""
    def __init__(self, forms):
        mapping = {}
        for form in forms:
            key = (form.board_type, form.event_kind)
            if key in mapping or any(k[1] == form.event_kind for k in mapping):
                fail("/forms", "duplicate event form")
            mapping[key] = form
        self._forms = frozen(mapping)
        self.board_types = frozenset(k[0] for k in mapping)

    def validate(self, board_type, payload):
        if not isinstance(payload, Mapping):
            fail("/", "expected object")
        kind = payload.get("kind")
        if not isinstance(kind, str) or (board_type, kind) not in self._forms:
            fail("/kind", f"kind not registered for board type {board_type}")
        return validate_payload(payload)

    def render(self, board_type, payload):
        checked = self.validate(board_type, payload)
        return json.dumps(plain(checked), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False)
