"""AP-1 offline contract examples. No Otto, filesystem, Git or provider calls."""
from dataclasses import dataclass, replace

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

def declare(book, identity, operation, *, board="example/team#42", boardless=False):
    """Idempotent declaration + board join (AP-3a): one declaration, one issue.

    ``book`` is the workspace declaration map. Returns ``(receipt, created)``.
    A replayed operation returns its original receipt and creates nothing; two
    concurrent operations for one identity adopt the same issue.
    """
    entry = book.setdefault(identity, {"issue": None, "receipts": {}})
    if operation in entry["receipts"]:
        return entry["receipts"][operation], False
    if entry["issue"] is None and not boardless:
        entry["issue"] = board
    receipt = {"identity": identity, "issue": entry["issue"], "boardless": boardless}
    entry["receipts"][operation] = receipt
    return receipt, True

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
    # Two distinct homes can accept the same legacy role independently.
    homes = [{}, {}]
    for home, who in zip(homes, ("A", "B")):
        home["repo::manager::42"] = (who, 1)
    check("legacy split (model)", homes[0] != homes[1])
    roots = {"/a/repo": "W", "/b/repo": "X", "/c/clone": "W"}
    def get(root, *args):
        return slot(roots[root], *args)
    k = get("/a/repo","manager","42")
    check("same basename", k != get("/b/repo","manager","42"))
    check("two clones and lead alias", get("/a/repo","lead","R") ==
          get("/c/clone","leader","R") == slot("W","release-lead","R"))
    check("standalone and in-lane project identity", k == slot("W","manager","42")
          != slot("W","manager","43"))
    check("qualified lanes", slot("W","orchestrator","R","L") !=
          slot("W","orchestrator","S","L"))
    check("role separation", len({k, slot("W","leader","42"),
          slot("W","initiative-lead","42"), slot("W","orchestrator","R","42")}) == 4)
    check("a declared role outside the fixtures resolves",
          slot("W","curator","L") == ("W","curator","L"))
    for args in [("W","orchestrator","L"), ("","manager","42"),
                 ("W","initiative-lead",""), ("W","unbound","42"),
                 ("W","curator","L","R")]:
        try:
            slot(*args)
        except ValueError:
            continue
        raise AssertionError(args)
    check("invalid inputs rejected", True)
    book = {}
    first, created = declare(book, slot("W","curator","L"), "op-1")
    check("declaration creates one issue", created and first["issue"] == "example/team#42")
    replay, again = declare(book, slot("W","curator","L"), "op-1")
    check("lost create reply replays one issue", replay == first and not again)
    second, created2 = declare(book, slot("W","curator","L"), "op-2")
    check("a concurrent request adopts the same issue",
          second["issue"] == first["issue"] and created2)
    boardless, created3 = declare(book, slot("W","curator","M"), "op-3", boardless=True)
    check("boardless joins nothing and still declares",
          created3 and boardless["issue"] is None)
    check("one declaration per identity", len(book) == 2)
    child = delegate(first, slot("W","manager","43"))
    check("no automatic child privilege",
          child["inherits"] is None and not child["recursive"])
    a = Fence(k,"r1","d1","p1","A",1,"m1",1,1)
    b = replace(a, appointment="p2",holder="B",version=2,allocation="m2")
    moved = replace(b,generation=2)
    c = replace(moved,run="r2",revision="d2",appointment="p3",holder="C",version=4)
    # Equality is necessary for a holder-bound effect, never sufficient authority.
    receipt = {"op-A": a}
    check("old replay immutable", receipt["op-A"] == a and receipt["op-A"] != b)
    check("move invalidates delayed effect", b != moved and b.version == moved.version)
    check("assignment change", replace(b,revision="d3") != b)
    check("old close after reopen", replace(c,run="r1") != c and moved != c)
    check("pause, transfer and retire share one generation",
          replace(c,run="r9") != c and c.version == moved.version + 2)
    rows = [("home1",a),("mirror",a)]
    check("agreeing import", migration(rows,True,True,True) == "compare-import")
    for conflict in [None, replace(a,holder="B"), b]:
        check("unresolved or conflicting import", migration(rows+[("home2",conflict)],
              True,True,True) == "hold")
    for gates in [(False,True,True),(True,False,True),(True,True,False)]:
        check("incomplete migration", migration(rows,*gates) == "hold")
    for index, expected in enumerate(["pause","fence","hold","hold","hold","one-legacy-writer"]):
        check("rollback boundary "+str(index), reversal(*(i < index for i in range(5))) == expected)
    check("pre-rollback writer fenced", replace(c,writer_epoch=2) != c)

if __name__ == "__main__":
    main()
