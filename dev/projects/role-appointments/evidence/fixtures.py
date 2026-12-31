"""AP-1 offline contract examples. No Otto, filesystem, Git or provider calls."""
from dataclasses import dataclass, replace

def slot(workspace, role, *scope):
    # Inputs are verified registry IDs after assignment and pack resolution.
    role = {"lead": "leader", "release-lead": "leader"}.get(role, role)
    arity = {"leader": 1, "manager": 1, "orchestrator": 2, "initiative-lead": 1}
    if len(scope) != arity.get(role) or any(
            type(x) is not str or not x.strip() for x in (workspace, *scope)):
        raise ValueError("unresolved binding")
    return (workspace, role, *scope)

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
    for args in [("W","orchestrator","L"), ("","manager","42"),
                 ("W","initiative-lead",""), ("W","unbound","42")]:
        try:
            slot(*args)
        except ValueError:
            continue
        raise AssertionError(args)
    check("invalid inputs rejected", True)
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
