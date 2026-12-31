"""AP-1 offline contract examples. No Otto, filesystem, Git or provider calls.

Two pure models, both offline and independent of Otto, Git, the network and any
real provider:

* ``preview`` — the RS1.7 resolved declaration result: the proposed change, the
  verified existing state, the independently sourced effective schedule input,
  the parent permission, the board disposition and every aggregated blocker,
  computed with no mutation.
* ``apply_declaration`` / ``reconcile`` — the RS1.3 cross-controller one-writer
  arbitration for declaration and board creation/adoption, over one shared
  operation store and a counting in-memory provider.

The identity, fence, migration and reversal models below are unchanged.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
import hashlib
import json

# The declared vocabulary: a role and the scope kinds its binding must supply.
# The four AP-1 fixtures are instances of this table, not the table itself — a
# pack declares its own roles and the resolver stays unchanged (finding B2).
DECLARED_ROLES = {
    "leader": ("release",),
    "manager": ("project",),
    "orchestrator": ("release", "lane"),
    "initiative-lead": ("initiative",),
    "curator": ("lane",),  # a declared role outside the four fixtures
}
ALIASES = {"lead": "leader", "release-lead": "leader"}


def slot(workspace, role, *scope):
    # Inputs are verified registry IDs after assignment and pack resolution.
    role = ALIASES.get(role, role)
    arity = DECLARED_ROLES.get(role)
    if arity is None or len(scope) != len(arity) or any(
            type(x) is not str or not x.strip() for x in (workspace, *scope)):
        raise ValueError("unresolved binding")
    return (workspace, role, *scope)


# ---------------------------------------------------------------------------
# RS1.3 — cross-controller one-writer arbitration for declaration + board join
# ---------------------------------------------------------------------------

BOARD_MODES = ("create", "adopt", "boardless")


class SendError(RuntimeError):
    """Typed refusal. Mirrors ``otto/send.py``: an unavailable or inconsistent
    operation store never degrades to a clone-local write."""


def input_digest(identity, declaration, board_mode, destination, parent):
    """One stable digest over everything a reviewed declaration pins, so a
    reused operation identity can never replay unrelated content."""
    payload = {
        "identity": list(identity),
        "guidance": declaration.get("guidance"),
        "workstreams": list(declaration.get("workstreams") or ()),
        "checkins": list(declaration.get("checkins") or ()),
        "board_mode": board_mode,
        "destination": destination,
        "parent": parent,
    }
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


class OperationStore:
    """The one authoritative safe-send store every participating controller shares.

    ``shared`` is the only safe configuration (``otto/send.py:1-19``): separate
    clone-local stores are not safe, so a non-shared or non-durable store refuses
    before any write instead of serialising nothing. One operation binds one input
    digest; a different digest under the same identity is a collision, not a retry.
    """

    def __init__(self, *, shared, durable=True):
        self.shared = shared
        self.durable = durable
        self.rows = {}
        self._writer = False

    @contextmanager
    def writer(self):
        if not (self.shared and self.durable) or self._writer:
            raise SendError("store")
        self._writer = True
        try:
            yield self
        finally:
            self._writer = False

    def intent(self, operation, digest, **fields):
        """Durable intent, written before any external effect; idempotent."""
        row = self.rows.get(operation)
        if row is None:
            self.rows[operation] = row = {
                "operation": operation, "digest": digest,
                "phase": "intent", "issue": None, **fields}
        elif row["digest"] != digest:
            raise SendError("operation-collision")
        return row

    def row(self, operation):
        return self.rows.get(operation)


@dataclass
class CountingProvider:
    """Counting in-memory create. AP-4 replaces it with a counting fake
    transport in front of the real provider; here it only counts."""

    creates: int = 0
    _by_marker: dict = field(default_factory=dict)

    def create(self, marker):
        self.creates += 1
        self._by_marker[marker] = str(self.creates)
        return self._by_marker[marker]

    def find(self, marker):
        # A list miss is not proof of absence: reconcile holds, never resends.
        return self._by_marker.get(marker)


def _marker(identity):
    return "otto-board-ensure:" + "/".join(map(str, identity))


def apply_declaration(store, provider, identity, declaration, operation, *,
                      board_mode="create", destination="example/team",
                      parent="permitted", bindings=None, reply_then_fail=False):
    """Idempotent declaration + board join under one shared writer (RS1.3).

    Returns ``(outcome, issue)`` with outcome one of created / adopted /
    boardless / replayed / hold. Raises ``SendError`` when the operation cannot be
    serialised, when one operation identity is reused with different content, or
    when the board mode is unknown. A withdrawn parent authority holds and
    publishes nothing, so no stale target is ever published.
    """
    digest = input_digest(identity, declaration, board_mode, destination, parent)
    bindings = {} if bindings is None else bindings
    with store.writer():                       # exclusive across every controller
        row = store.intent(operation, digest, identity=identity,
                           destination=destination, board_mode=board_mode)
        if row["phase"] == "confirmed":
            if row["issue"] is not None:
                bindings.setdefault(identity, {"repository": row["destination"],
                                               "issue": row["issue"]})
            return ("replayed", row["issue"])  # original receipt, never a resend
        if board_mode not in BOARD_MODES:
            raise SendError("authorization")   # unknown mode: refuse, do not guess
        if board_mode == "boardless":
            row.update(phase="confirmed", issue=None)
            return ("boardless", None)         # joins nothing; zero create calls
        if board_mode == "adopt":
            if "#" not in destination:
                return ("hold", "missing-destination")
            issue = destination.rsplit("#", 1)[-1]
            row.update(phase="confirmed", issue=issue)
            bindings.setdefault(identity, {"repository": destination, "issue": issue})
            return ("adopted", issue)          # zero create calls
        bound = bindings.get(identity)
        if bound is not None:
            row.update(phase="confirmed", issue=bound["issue"])
            return ("adopted", bound["issue"])  # the identity already owns an issue
        if parent != "permitted":
            return ("hold", "forbidden-delegation")   # publishes nothing
        issue = provider.create(_marker(identity))
        if reply_then_fail:
            return ("hold", "reconcile-lost-reply")   # effect happened; reply lost
        row.update(phase="confirmed", issue=issue)
        bindings.setdefault(identity, {"repository": destination, "issue": issue})
        return ("created", issue)


def reconcile(store, provider, identity, operation, *, bindings=None):
    """Unknown-outcome reconciliation by operation identity; never resends."""
    issue = provider.find(_marker(identity))
    if issue is None:
        return ("hold", "unconfirmed-create")
    bindings = {} if bindings is None else bindings
    with store.writer():
        row = store.row(operation)
        if row is None:
            return ("hold", "no-durable-intent")
        row.update(phase="confirmed", issue=issue)
        bindings.setdefault(identity, {"repository": row["destination"],
                                       "issue": issue})
    return ("reconciled", issue)


# ---------------------------------------------------------------------------
# RS1.7 — the pure resolved declaration preview
# ---------------------------------------------------------------------------

def preview(identity, declaration, *, existing=None, schedule_input=None,
            parent="permitted", board=None):
    """Pure resolved declaration result AP-3a implements (RS1.7).

    Computes the proposed change, the verified existing state, the independently
    sourced effective schedule input, the parent permission, the board disposition
    and every aggregated blocker, and changes nothing. ``apply_declaration`` is the
    only writer; ``inspect`` must agree with this result on facts and blockers.
    """
    blockers = []
    try:
        slot(*identity)
    except ValueError:
        blockers.append("undeclared-role")
    if not declaration.get("guidance"):
        blockers.append("missing-guidance")
    if not declaration.get("workstreams"):
        blockers.append("missing-workstreams")
    mode = (board or {}).get("mode", "create")
    if mode not in BOARD_MODES:
        blockers.append("unknown-board-mode")
    if parent not in ("permitted", "forbidden"):
        blockers.append("missing-parent-authority")
    elif parent == "forbidden":
        blockers.append("forbidden-delegation")
    if existing is not None and existing.get("identity") not in (None, identity):
        blockers.append("existing-identity-conflict")
    if schedule_input is None and mode != "boardless":
        blockers.append("missing-schedule-input")
    action = {"create": "create-one-issue",
              "adopt": "adopt-existing-issue",
              "boardless": "join-nothing"}.get(mode, "hold")
    return {
        "identity": identity,
        "proposed": {"guidance": declaration.get("guidance"),
                     "workstreams": tuple(declaration.get("workstreams") or ()),
                     "checkins": tuple(declaration.get("checkins") or ())},
        "existing": existing,
        "schedule": schedule_input,
        "parent": parent if parent in ("permitted", "forbidden") else "missing",
        "board": {"mode": mode, "action": action, "issue": (board or {}).get("issue")},
        "blockers": tuple(blockers),
    }


def delegate(parent_receipt, child_identity):
    """A declaration confers no child privilege and no recursive delegation."""
    return {"identity": child_identity, "inherits": None, "recursive": False,
            "parent": parent_receipt["identity"]}


@dataclass(frozen=True)
class Fence:
    key: tuple
    run: str
    revision: str
    appointment: str
    holder: str
    version: int
    allocation: str
    generation: int
    writer_epoch: int


def check(name, condition):
    if not condition:
        raise AssertionError(name)
    print("PASS", name)


def migration(inventory, settled, fenced, proven):
    # Each row is (source, normalized active evidence). None means unresolved.
    if not proven or not fenced or not settled or not inventory:
        return "hold"
    seen = {}
    for source, record in inventory:
        if record is None or seen.setdefault(record.key, record) != record:
            return "hold"
    return "compare-import"


def reversal(paused, new_fenced, reconciled, representable, epoch_advanced):
    if not paused:
        return "pause"
    if not new_fenced:
        return "fence"
    if not reconciled or not representable or not epoch_advanced:
        return "hold"
    return "one-legacy-writer"


def main():
    # Identity. Two distinct homes can accept the same legacy role independently.
    homes = [{}, {}]
    for home, who in zip(homes, ("A", "B")):
        home["repo::manager::42"] = (who, 1)
    check("legacy local stores disagree (model)", homes[0] != homes[1])
    roots = {"/a/repo": "W", "/b/repo": "X", "/c/clone": "W"}

    def get(root, *args):
        return slot(roots[root], *args)

    k = get("/a/repo", "manager", "42")
    check("same basename stays distinct", k != get("/b/repo", "manager", "42"))
    check("two clones and lead alias", get("/a/repo", "lead", "R") ==
          get("/c/clone", "leader", "R") == slot("W", "release-lead", "R"))
    check("standalone and in-lane project identity", k == slot("W", "manager", "42")
          != slot("W", "manager", "43"))
    check("qualified lanes", slot("W", "orchestrator", "R", "L") !=
          slot("W", "orchestrator", "S", "L"))
    check("role separation", len({k, slot("W", "leader", "42"),
          slot("W", "initiative-lead", "42"), slot("W", "orchestrator", "R", "42")}) == 4)
    check("a declared role outside the fixtures resolves",
          slot("W", "curator", "L") == ("W", "curator", "L"))
    for args in [("W", "orchestrator", "L"), ("", "manager", "42"),
                 ("W", "initiative-lead", ""), ("W", "unbound", "42"),
                 ("W", "curator", "L", "R")]:
        try:
            slot(*args)
        except ValueError:
            continue
        raise AssertionError(args)
    check("invalid inputs rejected", True)

    # RS1.7 — the pure resolved preview computes, and changes nothing.
    decl = {"guidance": "lane guidance", "workstreams": ("lane",),
            "checkins": ("02", "32")}
    identity = slot("W", "curator", "L")
    frozen = json.dumps(decl, sort_keys=True)
    create = preview(identity, decl, schedule_input=("02", "32"),
                     parent="permitted", board={"mode": "create"})
    check("preview resolves a create", create["board"]["action"] == "create-one-issue"
          and create["parent"] == "permitted" and not create["blockers"])
    check("preview is pure", json.dumps(decl, sort_keys=True) == frozen)
    check("preview adopts an existing issue",
          preview(identity, decl, schedule_input=(), parent="permitted",
                  board={"mode": "adopt", "issue": "42"})["board"]["action"]
          == "adopt-existing-issue")
    check("preview boardless joins nothing",
          preview(slot("W", "curator", "M"), decl, board={"mode": "boardless"})
          ["board"]["action"] == "join-nothing")
    check("preview refuses a forbidden delegation",
          "forbidden-delegation" in preview(identity, decl, schedule_input=(),
              parent="forbidden", board={"mode": "create"})["blockers"])
    check("preview refuses an undeclared role",
          "undeclared-role" in preview(("W", "ghost", "L"), decl, schedule_input=(),
              parent="permitted", board={"mode": "create"})["blockers"])
    missing = preview(identity, {}, schedule_input=None, parent="permitted",
                      board={"mode": "create"})
    check("preview aggregates missing inputs",
          {"missing-guidance", "missing-workstreams", "missing-schedule-input"}
          <= set(missing["blockers"]))
    check("preview reports an identity conflict",
          "existing-identity-conflict" in preview(identity, decl, schedule_input=(),
              parent="permitted", board={"mode": "adopt", "issue": "42"},
              existing={"identity": ("W", "curator", "R")})["blockers"])

    # RS1.3 — one shared writer serialises every controller.
    announcement = {"guidance": "release guidance", "workstreams": ("release",),
                    "checkins": ("12", "42")}
    ident = slot("W", "orchestrator", "R", "L")
    store, provider, home = OperationStore(shared=True), CountingProvider(), {}
    first = apply_declaration(store, provider, ident, announcement, "op-1",
                              bindings=home)
    again = apply_declaration(store, provider, ident, announcement, "op-1",
                              bindings=home)
    check("same request creates one issue and replays",
          first[0] == "created" and again == ("replayed", first[1])
          and provider.creates == 1)
    other = apply_declaration(store, provider, ident, announcement, "op-2",
                              bindings=home)
    check("a second operation adopts the one issue",
          other[0] == "adopted" and other[1] == first[1] and provider.creates == 1)
    for changed in ({"board_mode": "boardless"}, {"destination": "other/team"},
                    {"parent": "forbidden"}):
        args = {"board_mode": "create", "destination": "example/team",
                "parent": "permitted"}
        args.update(changed)
        try:
            apply_declaration(store, provider, ident, announcement, "op-1",
                              bindings=home, **args)
        except SendError as exc:
            check("one operation identity refuses different content " + repr(changed),
                  str(exc) == "operation-collision")
            continue
        raise AssertionError(changed)
    check("no extra create after the refusals", provider.creates == 1)

    # Independent, unshared or non-durable stores cannot serialise: refuse early.
    for local in (OperationStore(shared=False),
                  OperationStore(shared=True, durable=False)):
        try:
            apply_declaration(local, CountingProvider(), ident, announcement, "op-1")
        except SendError as exc:
            check("an unshared store refuses before writing", str(exc) == "store")
            continue
        raise AssertionError("a local store accepted a write")

    # A lost create reply holds, then reconciles by operation identity — never a resend.
    store2, provider2, home2 = OperationStore(shared=True), CountingProvider(), {}
    lost = apply_declaration(store2, provider2, ident, announcement, "op-9",
                             bindings=home2, reply_then_fail=True)
    check("a lost create reply holds", lost == ("hold", "reconcile-lost-reply")
          and provider2.creates == 1)
    restored = reconcile(store2, provider2, ident, "op-9", bindings=home2)
    check("reconcile adopts the created issue without a resend",
          restored[0] == "reconciled" and provider2.creates == 1)
    replay = apply_declaration(store2, provider2, ident, announcement, "op-9",
                               bindings=home2)
    check("after reconcile the operation replays its receipt",
          replay == ("replayed", restored[1]) and provider2.creates == 1)

    # Interrupted before binding publication: a restart from the other home reads
    # the confirmed row and republishes, never creating a second issue.
    store3, provider3 = OperationStore(shared=True), CountingProvider()
    home_a, home_b = {}, {}
    c_a = apply_declaration(store3, provider3, ident, announcement, "op-5",
                            bindings=home_a)
    c_b = apply_declaration(store3, provider3, ident, announcement, "op-5",
                            bindings=home_b)
    check("a restart from the other home replays and republishes",
          c_a[0] == "created" and c_b == ("replayed", c_a[1])
          and provider3.creates == 1
          and home_b.get(ident, {}).get("issue") == c_a[1])

    # Adoption and boardless make zero create calls; a withdrawn parent holds.
    store4, provider4, home4 = OperationStore(shared=True), CountingProvider(), {}
    adopted = apply_declaration(store4, provider4, ident, announcement, "ad-1",
                                board_mode="adopt", destination="example/team#77",
                                bindings=home4)
    boardless = apply_declaration(store4, provider4, slot("W", "manager", "7"),
                                  {"guidance": "g", "workstreams": ("project",)},
                                  "bl-1", board_mode="boardless", bindings=home4)
    check("adoption and boardless make zero create calls",
          adopted == ("adopted", "77") and boardless == ("boardless", None)
          and provider4.creates == 0)
    store5, provider5, home5 = OperationStore(shared=True), CountingProvider(), {}
    held = apply_declaration(store5, provider5, ident, announcement, "pp-1",
                             parent="forbidden", bindings=home5)
    check("a withdrawn parent authority holds and publishes nothing",
          held == ("hold", "forbidden-delegation") and provider5.creates == 0
          and home5 == {})
    child = delegate({"identity": ident}, slot("W", "manager", "43"))
    check("no automatic child privilege",
          child["inherits"] is None and not child["recursive"])

    # Fences, migration and reversal are unchanged models.
    a = Fence(k, "r1", "d1", "p1", "A", 1, "m1", 1, 1)
    b = replace(a, appointment="p2", holder="B", version=2, allocation="m2")
    moved = replace(b, generation=2)
    c = replace(moved, run="r2", revision="d2", appointment="p3", holder="C", version=4)
    # Equality is necessary for a holder-bound effect, never sufficient authority.
    receipt = {"op-A": a}
    check("old replay immutable", receipt["op-A"] == a and receipt["op-A"] != b)
    check("move invalidates delayed effect", b != moved and b.version == moved.version)
    check("assignment change", replace(b, revision="d3") != b)
    check("old close after reopen", replace(c, run="r1") != c and moved != c)
    check("pause, transfer and retire share one generation",
          replace(c, run="r9") != c and c.version == moved.version + 2)
    rows = [("home1", a), ("mirror", a)]
    check("agreeing import", migration(rows, True, True, True) == "compare-import")
    for conflict in [None, replace(a, holder="B"), b]:
        check("unresolved or conflicting import",
              migration(rows + [("home2", conflict)], True, True, True) == "hold")
    for gates in [(False, True, True), (True, False, True), (True, True, False)]:
        check("incomplete migration", migration(rows, *gates) == "hold")
    for index, expected in enumerate(
            ["pause", "fence", "hold", "hold", "hold", "one-legacy-writer"]):
        check("rollback boundary " + str(index),
              reversal(*(i < index for i in range(5))) == expected)
    check("pre-rollback writer fenced", replace(c, writer_epoch=2) != c)


if __name__ == "__main__":
    main()
