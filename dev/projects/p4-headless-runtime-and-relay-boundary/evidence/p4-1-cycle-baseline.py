#!/usr/bin/env python3
"""P4-1 — reproduce the runtime/host cycle baseline (both SCCs, cut sets).

One static ``ast`` scan of the ``otto/`` import graph through the *same*
machinery the P3-1 Strata-DAG checker uses (``tests/test_strata_dag.py``:
``discover_modules`` -> ``collect_edges`` -> ``strongly_connected_components``).
Nothing is imported; no network, no credentials.

It resolves every backedge of the two Dossier B §B1 components to a
``path:line`` and prints, for each, the induced non-trivial SCC, every cycle
edge (module-level / function-body / ancestor-``__init__``), and a minimal
feedback arc set (the candidate "cut set").

    python3 dev/projects/p4-headless-runtime-and-relay-boundary/evidence/p4-1-cycle-baseline.py

Exit status is 0 whether or not cycles remain — this is an inventory, not a
gate. (The gate is ``tests/test_strata_dag.py``.)
"""
from __future__ import annotations

import importlib.util
import itertools
import sys
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "tests"))

_spec = importlib.util.spec_from_file_location("sdag", REPO_ROOT / "tests" / "test_strata_dag.py")
sdag = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sdag)

#: Dossier B §B1 — the runtime component (``otto/adherence.py`` +
#: ``otto/runtime/{__init__,brief,launch,supervisor}.py``), and the same set
#: widened by the two modules that the P3-1 inventory measured as lazily fused.
RUNTIME_5 = ("otto.runtime", "otto.runtime.brief", "otto.runtime.launch",
             "otto.runtime.supervisor", "otto.adherence")
RUNTIME_7 = RUNTIME_5 + ("otto.runtime.allocation", "otto.managed_models")
#: Dossier B §B1 — the host component.
HOST_5 = ("otto.hosts", "otto.hosts.base", "otto.hosts.omp_controller",
          "otto.hosts.omp_relay", "otto.hosts.schedule")


def build(root: Path = REPO_ROOT):
    modules = sdag.discover_modules(root)
    edges = sdag.collect_edges(root, modules)
    places = {name: sdag.classify(name) for name in modules}
    info: dict = {}
    for edge in sorted(edges, key=lambda e: (e.src, e.dst, e.line, e.lazy)):
        if edge.src == edge.dst:
            continue
        slot = info.setdefault((edge.src, edge.dst),
                               {"module": [], "lazy": [], "implicit": []})
        slot["implicit" if edge.implicit else ("lazy" if edge.lazy else "module")].append(edge.line)
    return modules, edges, places, info


def _loc(modules, src, info, pair):
    lines = info[pair]["module"] + info[pair]["lazy"] + info[pair]["implicit"]
    return f"{modules[src].relative_to(REPO_ROOT)}:{min(lines)}"


def describe(modules, info, pair):
    src, dst = pair
    kinds = "/".join(k for k in ("module", "lazy", "implicit") if info[pair][k]) or "?"
    stmt = sorted(set(info[pair]["module"] + info[pair]["lazy"]))
    implicit = sorted(set(info[pair]["implicit"]))
    text = f"{src} -> {dst}  [{kinds}]  {_loc(modules, src, info, pair)}"
    if stmt:
        text += f"  stmt-line(s)={stmt}"
    if implicit:
        text += f"  ancestor-init-line(s)={implicit}"
    return text


def induced_scc(modules, info, nodes):
    nodes = set(nodes)
    inner = [(s, t) for (s, t) in info if s in nodes and t in nodes]
    adjacency = defaultdict(set)
    for src, dst in inner:
        adjacency[src].add(dst)
    comps = [c for c in sdag.strongly_connected_components(nodes & set(modules), adjacency)
             if len(c) > 1]
    return comps, inner


def minimal_feedback_arc_set(members, info):
    """Smallest set of induced edges whose removal leaves no non-trivial SCC."""
    members = set(members)
    inner = sorted((s, t) for (s, t) in info if s in members and t in members)
    for size in range(len(inner) + 1):
        for combo in itertools.combinations(range(len(inner)), size):
            removed = set(combo)
            adjacency = defaultdict(set)
            for i, (src, dst) in enumerate(inner):
                if i not in removed:
                    adjacency[src].add(dst)
            if not [c for c in sdag.strongly_connected_components(members, adjacency)
                    if len(c) > 1]:
                return [inner[i] for i in combo]
    return inner


def report():
    modules, edges, places, info = build()
    print(f"pinned revision: {REPO_ROOT} (run `git rev-parse HEAD` for the SHA)")
    print(f"modules: {len(modules)}")
    sccs = sdag.non_trivial_sccs(list(modules), edges)
    print(f"non-trivial SCCs: {len(sccs)}  sizes={[len(c) for c in sccs]}")
    for component, nodes in (("RUNTIME (Dossier B §B1)", RUNTIME_5),
                             ("RUNTIME (+allocation,managed_models)", RUNTIME_7),
                             ("HOSTS (Dossier B §B1)", HOST_5)):
        print(f"\n===== {component} =====")
        print("  on disk:", sorted(n for n in nodes if n in modules),
              " missing:", sorted(n for n in nodes if n not in modules))
        comps, inner = induced_scc(modules, info, nodes)
        for comp in sorted(comps, key=lambda c: -len(c)):
            print(f"  induced SCC ({len(comp)} nodes):")
            for pair in sorted((s, t) for (s, t) in info if s in comp and t in comp):
                print("    " + describe(modules, info, pair))
            cut = minimal_feedback_arc_set(comp, info)
            print(f"  minimal feedback arc set ({len(cut)} edge(s)):")
            for pair in cut:
                print("    " + describe(modules, info, pair))
        print("  boundary edges (component -> outside):")
        for pair in sorted((s, t) for (s, t) in info if s in nodes and t not in nodes):
            print("    " + describe(modules, info, pair))


if __name__ == "__main__":
    report()
