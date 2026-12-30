"""P3-1: the mechanical Strata-DAG test — technical philosophy §2, over ``otto/``.

Philosophy §2 ("The cohesive one-package strata DAG") fixes **seven strata plus
one composition root**: the layered core path ``core ← workspace ← engine ←
application ← cli`` and the side strata ``adapters/``, ``packs/`` and
``bootstrap.py``.  This module enforces that allowlist **mechanically**, over
the **current** import graph, and starts green on a frozen debt baseline:

1. **Allowlist (§2 tables).**  ``RULES`` encodes the two §2 tables as
   ``(may_import, may_not_import)`` per stratum.  Every module-level import
   edge between two ``otto`` modules must be legal, or be a **P4-deferred**
   residual edge named — with the P4 task that owns its dissolution — in
   ``P4_DEFERRED_RUNTIME_HOST_EDGES``.  **P3-owned illegal edges are zero.**
2. **Zero non-trivial SCCs in ``core`` / ``workspace`` / ``engine``.**  Tarjan
   over the full resolved graph; an SCC that contains a `core`, `workspace` or `engine` member is a
   violation, frozen in ``BASELINE_CORE_PATH_SCC_MEMBERS``.
3. **Nothing imports ``cli/``.**  ``BASELINE_CLI_IMPORTS`` freezes the debt.
4. **No lazy import may hide an upward edge.**  The graph is built with ``ast``
   (nothing is imported), walking module-level *and* function-body imports; a
   violating edge that only exists inside a function body is frozen in
   ``P4_DEFERRED_RUNTIME_HOST_LAZY_EDGES``.  Hiding a named module-level edge in
   a function body moves it from one table to the other and fails both.  Dynamic
   ``importlib.import_module`` / ``__import__`` call sites are allowlisted by
   ``DYNAMIC_IMPORT_SITES`` and their targets are edges of ``DYNAMIC_EDGES``.

**The residual only ratchets down.**  A violation that is not named as P4 debt
fails (regression).  A named P4 edge the graph no longer has *also* fails (stale
entry) — delete it from the table at the bottom of this file in the same change
that fixed it.  ``python3 tests/test_strata_dag.py --print-baseline`` prints the
current violations in the table's format.  P3-R1.2b (release-lead ruling
``#175/8220437405`` item 4) partitioned the residual: **P3 owns zero illegal
eager or lazy edges**; what remains is the runtime/host substrate (``plan.md``
Limit 5 — "the runtime/host substrate stays where it is until P4"), frozen
pair-by-pair under the P4 task that owns it, plus the side SCCs in
``DEFERRED_SCCS``.  The named buckets are the ruling's: **Bucket B** (``hosts``
↔ ``runtime``/``session_logs``/``wake``/``idle_detection``/``coordination``/
``packs.boards``/``packs.delivery.dispatch_ports``) and **Bucket C**
(``runtime.quick_chat``/``wake``/``shared_reads`` → ``packs.boards.*``).

**Tree shape.**  Today the core path is partly flat (``otto/core/``,
``otto/workspace/`` and 78 top-level ``otto/*.py``), and ``runtime/``,
``hosts/``, ``skills/``, ``session_logs/`` and ``calibration/`` are legacy
packages.  ``FLAT_MODULES`` / ``LEGACY_PACKAGES`` map every real module to the
§2 stratum it is destined for; ``STRATUM_DIRECTORIES`` classifies the §2
directories themselves, so a module moved into ``otto/engine/`` is classified
by its path.  An unclassified module fails the test.

**Edge model.**  ``import a.b.c`` / ``from a.b import c`` resolve to the longest
existing module (a submodule when ``c`` is one).  Importing a submodule also
executes its ancestor packages' ``__init__``, so those edges are added too, for
SCC detection only (not for the allowlist).  The graph is **complete**: the bare
``otto`` root is a node (classified ``core``, a leaf holding ``__version__``) and
a one-component target such as ``import otto`` or ``from otto import
__version__`` is an edge, function-body imports included.  The implicit
ancestor edges stop below the root — importing ``otto.a.b`` always runs
``otto/__init__``, but crediting that edge would close a cycle with every module
the root imports and fabricate SCCs — so a root-mediated cycle is found only
through the root's own explicit imports.  The root has none: ``otto/__init__.py``
is **not** a second composition root, ``bootstrap`` is the only one
(``root_imports`` below must stay empty).  Edges to anything outside ``otto``
are ignored.
"""
from __future__ import annotations

import ast
import sys
import unittest
from collections import defaultdict
from pathlib import Path
from typing import Iterable, NamedTuple

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "otto"

# --------------------------------------------------------------------------- #
# §2 as data: the strata and the two tables.
# --------------------------------------------------------------------------- #

CORE, WORKSPACE, ENGINE, APPLICATION, CLI = "core", "workspace", "engine", "application", "cli"
ADAPTERS, PACKS, BOOTSTRAP = "adapters", "packs", "bootstrap"

LAYERED_CORE_PATH = (CORE, WORKSPACE, ENGINE, APPLICATION, CLI)
SIDE_STRATA = (ADAPTERS, PACKS, BOOTSTRAP)
STRATA = LAYERED_CORE_PATH + SIDE_STRATA
#: §2: "Zero non-trivial SCCs in ``core``, ``workspace`` and ``engine``."
SCC_FREE_STRATA = (CORE, WORKSPACE, ENGINE)


class Rule(NamedTuple):
    may_import: frozenset
    may_not_import: frozenset


def _rule(may: str, may_not: str) -> Rule:
    return Rule(frozenset(may.split()), frozenset(may_not.split()))


#: §2's "Stratum | May import | MAY NOT import" table, verbatim.  ``stdlib`` and
#: "injected ports" are not strata.  "The codecs it implements" (adapters) are
#: the ``core/`` document codecs.  Imports inside one stratum are free
#: ("Same-layer rules"), except between two packs (see ``legal``).
RULES = {
    CORE: _rule("", "workspace engine adapters application packs cli bootstrap"),
    WORKSPACE: _rule("core", "engine adapters application packs cli bootstrap"),
    ENGINE: _rule("core workspace", "adapters application packs cli bootstrap"),
    APPLICATION: _rule("core workspace engine", "adapters cli packs bootstrap"),
    CLI: _rule("application bootstrap", "core workspace engine adapters packs"),
    ADAPTERS: _rule("core", "workspace engine application packs cli bootstrap"),
    # "the public seams of core/workspace/engine" — which names are *public*
    # is not mechanically declared yet (P1-4 seams only), so the whole stratum
    # is allowed; "Core internals" are enforced by P1-1's private-reach ledger.
    PACKS: _rule("core workspace engine", "application adapters cli bootstrap"),
    BOOTSTRAP: _rule("core workspace engine adapters application packs", "cli"),
}

#: "No sibling-pack backedges ... never a sibling pack except through a declared
#: capability": ``(importing module, imported module)`` pairs that a declared
#: capability legalises.  Empty — no pack declares a capability yet.
DECLARED_CAPABILITY_EDGES: frozenset = frozenset()


class Place(NamedTuple):
    stratum: str
    pack: str = ""  # the pack id, for ``packs`` only


# --------------------------------------------------------------------------- #
# The classification: every real module -> its §2 stratum (data).
# --------------------------------------------------------------------------- #

#: §2 directories.  ``otto/core/``, ``otto/workspace/``, ``otto/application.py``
#: and ``otto/cli.py`` already exist; the rest are the destinations.  Longest
#: matching module name or prefix wins; a pack is ``otto.packs.<id>``.
STRATUM_DIRECTORIES = {
    "otto.core": CORE,
    "otto.workspace": WORKSPACE,
    "otto.engine": ENGINE,
    "otto.application": APPLICATION,
    "otto.cli": CLI,
    "otto.adapters": ADAPTERS,
    "otto.bootstrap": BOOTSTRAP,
}
PACKS_DIRECTORY = "otto.packs"

#: Packages that are not §2 directories, placed wholesale at their destination
#: (philosophy §2: ``adapters/`` — "files, github, hosts"; ``packs/`` —
#: "guidance, boards, delivery, runtime (placement per RS0-1)").  Most are
#: legacy debt awaiting P5; ``otto.controller`` is P4-5a's host-local leaf,
#: written already-isolated (stdlib only, reached through the ``otto task
#: pulse`` subprocess contract, never imported by the core path), so it is
#: classified here rather than moved under a §2 directory.
LEGACY_PACKAGES = {
    "otto.controller": "adapters",
    "otto.hosts": "adapters",
    "otto.runtime": "packs:runtime",
    "otto.session_logs": "packs:runtime",
    "otto.skills": "packs:guidance",
    "otto.calibration": "packs:calibration",  # peripheral; P5 owns its disposition
    "otto.accounting": "packs:runtime",  # cost accounting; schema-only until CA-1a wires it
}

#: A legacy-package member that belongs elsewhere than its package.
MODULE_OVERRIDES = {
    "otto.calibration.cli": "cli",  # the ``otto calibrate`` command surface
    # The bare package root: ``__version__`` only.  It is a leaf every stratum may
    # read; ``root_imports`` rejects any import it makes, so it cannot become a
    # second wiring root.
    "otto": "core",
}

#: The top-level ``otto/*.py`` modules, by the stratum each is destined for.
#: ``packs:<id>`` names the first-party pack (``guidance``, ``boards``,
#: ``delivery``, ``runtime``; ``marketing`` has no module yet).
FLAT_MODULES = {
    "core": "ids markdown outcomes exits executor_process",
    # ``policies`` reads ``.otto/branch-policy.toml`` — workspace-authored config,
    # exactly like ``permissions`` (``.otto/permissions.toml``) beside it — and
    # imports only ``core``.  It was mis-filed under ``packs:delivery``; the tool
    # trust grant reader in ``tool_runner`` composes against the workspace layer,
    # so ``application`` never has to reach into a pack to run a declared tool.
    "workspace": "config records repos relationships tables pipelines permissions policies surfaces",
    # The pulse command composes delivery and runtime readers with the GitHub adapter;
    # its event reader does the same, and its renderer reads their shared contract.
    # ``pulse_flow`` is the pure flow and bottleneck reduction beside them.
    "bootstrap": "executor_conformance pulse pulse_accountability pulse_claims pulse_concerns pulse_events pulse_expected_source dispatch_expectations pulse_flow pulse_hub_parent pulse_portfolio pulse_render pulse_reviews pulse_review_cli pulse_review_dispatch pulse_review_sources",
    "engine": ("checks views transitions declarations builtins effects conformance "
               "runs impact send templates shrinkage executor_manifest executor_runner pack_manifest inventory "
               "adaptations dated_calendar dated_edit dated_insert dated_portfolio dated_source dated_work "
               "plan plan_dates plan_changes "
               "task_events pulse_expected cadence"),
    "adapters": "gh git git_mirror github_budget shared_reads",
    # P3-4 co-located ``guidance``, ``boards`` and ``delivery`` (with
    # ``dispatch_*``) under ``otto/packs/<id>/``.  ``classify`` places the real
    # implementations by PATH (``otto.packs.<id>``); the OLD flat paths stay as
    # thin re-export aliases (``otto/<mod>.py`` -> ``otto.packs.<id>.<mod>``) so
    # the ``dev/`` workspace keeps importing them under the pinned released Otto
    # too, where the flat module is native.  Each alias carries a single
    # same-pack edge, so it is allowlisted; ``marketing`` ships as a pack
    # directory with no module of its own yet.
    "packs:boards": "boards checkin comms comms_inbox correspondence health provisioning",
    "packs:delivery": ("broker chunks consumer_contract contribution contribution_auto_merge "
                       "contribution_intake contribution_setup delivery delivery_guards "
                       "delivery_navigation dispatch_admission dispatch_capacity dispatch_commands "
                       "dispatch_config dispatch_decisions dispatch_events dispatch_holders "
                       "dispatch_known_red dispatch_ports dispatch_queues dispatch_review "
                       "dispatch_state dispatch_types dispatch_views landing_scope lifecycle "
                       "milestones release_graph release_train snapshot software_lifecycle "
                       "time_snapshot work_supply"),
    "packs:guidance": "agent_tests workstreams",
    "packs:runtime": ("executor_host wake idle_detection dedication host_profile managed_models "
                      "adherence worker_brief usage ready coordination"),
    # ``pack_cli`` is the ``otto packs`` command surface (PK-3).  It drives the
    # ``pack_manifest`` engine layer, so it sits in ``application``: ``cli``
    # may only import ``application``/``bootstrap``, and ``application`` is the
    # public use case over the engine — the same seam ``otto packs check`` will
    # keep when P3-2 converts ``otto/cli.py`` into ``otto/cli/``.
    # ``task_events_cli`` is the ``otto task-events`` command surface (UP-5): like
    # ``dated_cli``/``plan_cli`` it binds an engine store to a parser and handler,
    # so ``cli`` reaches the event ref through ``application`` and no lower.
    # ``project_ci`` is the ``otto ci`` command surface: it plans a merge's scope
    # from trusted Git inputs, so it too sits in ``application``.
    "application": "pack_cli tool_runner dated_cli plan_cli plan_text task_events_cli project_ci",
    # ``otto/__main__.py`` is the ``python -m otto`` door into ``otto.cli``: it owns
    # the entry point and nothing else, so it sits in the ``cli`` stratum beside it.
    "cli": "__main__",
    # ``cli`` is otherwise classified by ``STRATUM_DIRECTORIES``.
}


def _parse_placement(text: str) -> Place:
    stratum, _, pack = text.partition(":")
    if stratum not in STRATA or bool(pack) != (stratum == PACKS):
        raise ValueError(f"bad placement {text!r}")
    return Place(stratum, pack)


_FLAT_PLACEMENT = {f"{PACKAGE}.{name}": _parse_placement(placement)
                   for placement, names in FLAT_MODULES.items() for name in names.split()}


def classify(module: str) -> Place | None:
    """The §2 placement of ``module`` (dotted name), or ``None`` when unclassified."""
    if module in MODULE_OVERRIDES:
        return _parse_placement(MODULE_OVERRIDES[module])
    if module in _FLAT_PLACEMENT:
        return _FLAT_PLACEMENT[module]
    if module == PACKS_DIRECTORY or module.startswith(PACKS_DIRECTORY + "."):
        parts = module.split(".")
        return Place(PACKS, parts[2] if len(parts) > 2 else "")
    for prefix, stratum in STRATUM_DIRECTORIES.items():
        if module == prefix or module.startswith(prefix + "."):
            return Place(stratum)
    for prefix, placement in LEGACY_PACKAGES.items():
        if module == prefix or module.startswith(prefix + "."):
            return _parse_placement(placement)
    return None


def legal(src: str, dst: str, src_place: Place, dst_place: Place) -> bool:
    """Is the import ``src -> dst`` allowed by §2?"""
    if (src, dst) in DECLARED_CAPABILITY_EDGES:
        return True
    if src_place.stratum == dst_place.stratum:
        # Same-layer imports are free; sibling packs are not.
        return src_place.stratum != PACKS or src_place.pack == dst_place.pack
    return dst_place.stratum in RULES[src_place.stratum].may_import


# --------------------------------------------------------------------------- #
# Reading the import graph with ``ast`` (no module is imported).
# --------------------------------------------------------------------------- #

class Edge(NamedTuple):
    src: str
    dst: str
    line: int
    lazy: bool      # inside a function body
    implicit: bool  # an ancestor package's __init__ executed by the import (SCCs only)


def discover_modules(root: Path = REPO_ROOT) -> dict[str, Path]:
    """Dotted name -> source file for every module under ``otto/``, the bare root included."""
    found = {}
    for path in sorted((root / PACKAGE).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        parts = list(path.relative_to(root).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        found[".".join(parts)] = path
    return found


_TREES: dict = {}


def parse(path: Path) -> ast.AST:
    """Parse ``path`` once per (path, mtime): ``ast.parse`` of ``otto/`` costs seconds."""
    key = (path, path.stat().st_mtime_ns)
    if key not in _TREES:
        _TREES[key] = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return _TREES[key]


def _ancestors(module: str) -> Iterable[str]:
    parts = module.split(".")
    for end in range(2, len(parts)):
        yield ".".join(parts[:end])


def _longest_module(name: str, modules: dict) -> str | None:
    parts = name.split(".")
    while parts:
        candidate = ".".join(parts)
        if candidate in modules:
            return candidate
        parts.pop()
    return None


def _statically_imported(tree: ast.AST, package: str, modules: dict):
    """Yield ``(target module, line, lazy)`` for every import in ``tree``."""
    def visit(node, lazy):
        for child in ast.iter_child_nodes(node):
            inner = lazy or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
            if isinstance(child, ast.Import):
                for alias in child.names:
                    target = _longest_module(alias.name, modules)
                    if target:
                        yield target, child.lineno, lazy
            elif isinstance(child, ast.ImportFrom):
                if child.level:
                    base = package.split(".")
                    base = base[:len(base) - (child.level - 1)]
                    source = ".".join(base + ([child.module] if child.module else []))
                else:
                    source = child.module or ""
                if source == PACKAGE or source.startswith(PACKAGE + "."):
                    for alias in child.names:
                        sub = f"{source}.{alias.name}"
                        target = sub if sub in modules else (source if source in modules else None)
                        if target:
                            yield target, child.lineno, lazy
            yield from visit(child, inner)
    yield from visit(tree, False)


#: A dynamic import cannot be resolved by ``ast`` from a call alone, so each
#: call site is allowlisted (module -> number of sites) and its targets are
#: declared here as lazy edges.  ``otto/packs/delivery/release_train.py`` resolves
#: ``PROVIDER_MODULES`` through ``importlib.import_module`` in ``_installed``.
DYNAMIC_IMPORT_SITES = {"otto.packs.delivery.release_train": 1}
DYNAMIC_EDGES = (("otto.packs.delivery.release_train", "otto.packs.delivery.landing_scope"),
                 ("otto.packs.delivery.release_train", "otto.packs.delivery.consumer_contract"))


def dynamic_import_sites(root: Path = REPO_ROOT, modules: dict | None = None) -> dict[str, int]:
    """``importlib.import_module(...)`` / ``__import__(...)`` call sites per module."""
    modules = discover_modules(root) if modules is None else modules
    sites = {}
    for name, path in modules.items():
        count = 0
        for node in ast.walk(parse(path)):
            if isinstance(node, ast.Call):
                func = node.func
                if (isinstance(func, ast.Attribute) and func.attr == "import_module") or \
                        (isinstance(func, ast.Name) and func.id in {"__import__", "import_module"}):
                    count += 1
        if count:
            sites[name] = count
    return sites


def collect_edges(root: Path = REPO_ROOT, modules: dict | None = None,
                  dynamic: Iterable = DYNAMIC_EDGES) -> list[Edge]:
    modules = discover_modules(root) if modules is None else modules
    edges = []
    for name, path in modules.items():
        package = name if path.name == "__init__.py" else name.rpartition(".")[0]
        tree = parse(path)
        for target, line, lazy in _statically_imported(tree, package, modules):
            if target == name:
                continue
            edges.append(Edge(name, target, line, lazy, False))
            edges.extend(Edge(name, ancestor, line, lazy, True)
                         for ancestor in _ancestors(target) if ancestor in modules and ancestor != name)
    for src, dst in dynamic:
        if src in modules and dst in modules:
            edges.append(Edge(src, dst, 0, True, False))
    return edges


# --------------------------------------------------------------------------- #
# Strongly-connected components (iterative Tarjan).
# --------------------------------------------------------------------------- #

def strongly_connected_components(nodes: Iterable[str], adjacency: dict) -> list[frozenset]:
    """Every SCC of the graph, as frozensets (singletons included)."""
    index, low, on_stack, stack, result = {}, {}, set(), [], []
    counter = 0
    for root in sorted(nodes):
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        work = [(root, iter(sorted(adjacency.get(root, ()))))]
        while work:
            node, successors = work[-1]
            advanced = False
            for succ in successors:
                if succ not in index:
                    index[succ] = low[succ] = counter
                    counter += 1
                    stack.append(succ)
                    on_stack.add(succ)
                    work.append((succ, iter(sorted(adjacency.get(succ, ())))))
                    advanced = True
                    break
                if succ in on_stack:
                    low[node] = min(low[node], index[succ])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component = set()
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.add(member)
                    if member == node:
                        break
                result.append(frozenset(component))
    return result


def non_trivial_sccs(modules: Iterable[str], edges: Iterable[Edge]) -> list[frozenset]:
    adjacency = defaultdict(set)
    for edge in edges:
        if edge.src != edge.dst:
            adjacency[edge.src].add(edge.dst)
    return sorted((c for c in strongly_connected_components(modules, adjacency) if len(c) > 1),
                  key=lambda c: (-len(c), sorted(c)))


# --------------------------------------------------------------------------- #
# The analysis: violations of the allowlist, the cli rule and the SCC rule.
# --------------------------------------------------------------------------- #

class Analysis(NamedTuple):
    unclassified: list
    module_edges: set      # violating (src, dst) with a module-level occurrence
    lazy_edges: set        # violating (src, dst) that occur only inside function bodies
    cli_imports: set       # (src, dst): a non-cli module importing a cli module
    core_path_scc_members: frozenset
    side_sccs: frozenset   # frozenset of frozensets: non-trivial SCCs outside the core path
    where: dict            # (src, dst) -> "path:line" of the first occurrence
    root_imports: set = frozenset()  # (otto, dst): the bare root importing anything


def analyse(root: Path = REPO_ROOT) -> Analysis:
    modules = discover_modules(root)
    places = {name: classify(name) for name in modules}
    unclassified = sorted(name for name, place in places.items() if place is None)
    edges = collect_edges(root, modules)

    where, kinds = {}, defaultdict(set)
    for edge in sorted((e for e in edges if not e.implicit), key=lambda e: (e.src, e.dst, e.line)):
        src_place, dst_place = places[edge.src], places[edge.dst]
        if src_place is None or dst_place is None:
            continue
        pair = (edge.src, edge.dst)
        kinds[pair].add("lazy" if edge.lazy else "module")
        where.setdefault(pair, f"{modules[edge.src].relative_to(root)}:{edge.line}")

    module_edges, lazy_edges, cli_imports = set(), set(), set()
    for pair, seen in kinds.items():
        src_place, dst_place = places[pair[0]], places[pair[1]]
        if not legal(pair[0], pair[1], src_place, dst_place):
            (module_edges if "module" in seen else lazy_edges).add(pair)
        if dst_place.stratum == CLI and src_place.stratum != CLI:
            cli_imports.add(pair)

    members, side = set(), set()
    for scc in non_trivial_sccs([n for n in modules], edges):
        touches = any(places[m] is not None and places[m].stratum in SCC_FREE_STRATA for m in scc)
        if touches:
            members |= scc
        else:
            side.add(scc)
    root_imports = {(edge.src, edge.dst) for edge in edges if edge.src == PACKAGE and not edge.implicit}
    return Analysis(unclassified, module_edges, lazy_edges, cli_imports,
                    frozenset(members), frozenset(side), where, root_imports)


# --------------------------------------------------------------------------- #
# The tests.
# --------------------------------------------------------------------------- #

def _ratchet_problems(label: str, found: set, baseline: set, describe=str) -> list[str]:
    """Regressions (found - baseline) and stale baseline entries (baseline - found)."""
    problems = [f"NEW {label}: {describe(item)}" for item in sorted(found - baseline)]
    problems += [f"STALE baseline entry — fixed, delete it from the baseline: {label}: {describe(item)}"
                 for item in sorted(baseline - found)]
    return problems


class StrataDagTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.analysis = analyse()

    def _describe_edge(self, pair):
        src, dst = pair
        where = self.analysis.where.get(pair)
        return (f"{src} ({classify(src).stratum}) -> {dst} ({classify(dst).stratum})"
                + (f" at {where}" if where else ""))

    # -- the data is sound ------------------------------------------------- #

    def test_rule_table_is_total_and_consistent(self):
        self.assertEqual(set(RULES), set(STRATA))
        for stratum, rule in RULES.items():
            self.assertFalse(rule.may_import & rule.may_not_import, stratum)
            self.assertEqual(rule.may_import | rule.may_not_import | {stratum}, set(STRATA), stratum)
        # §2: nothing imports cli/, and the composition root never imports it.
        self.assertTrue(all(CLI not in rule.may_import for rule in RULES.values()))
        # §2: core path is strictly downward; adapters/packs are never imported by it.
        layer = {name: rank for rank, name in enumerate(LAYERED_CORE_PATH)}
        for stratum in (CORE, WORKSPACE, ENGINE, APPLICATION):
            for target in RULES[stratum].may_import:
                self.assertLess(layer[target], layer[stratum], (stratum, target))
        # §2: only bootstrap crosses strata onto both side strata.
        self.assertEqual({s for s, r in RULES.items() if {ADAPTERS, PACKS} <= r.may_import}, {BOOTSTRAP})

    def test_every_module_is_classified_and_the_table_has_no_stale_names(self):
        self.assertEqual(self.analysis.unclassified, [], "classify every new module in FLAT_MODULES / "
                         "LEGACY_PACKAGES, or place it under a §2 directory")
        on_disk = set(discover_modules())
        stale = sorted(name for name in _FLAT_PLACEMENT if name not in on_disk)
        self.assertEqual(stale, [], "FLAT_MODULES names no module on disk (moved or deleted?)")
        self.assertEqual(sorted(m for m in MODULE_OVERRIDES if m not in on_disk), [])

    # -- §2 allowlist ------------------------------------------------------ #

    def test_allowlist_has_no_new_violation_and_baseline_only_ratchets_down(self):
        problems = _ratchet_problems("illegal import", self.analysis.module_edges,
                                     BASELINE_EDGES, self._describe_edge)
        self.assertEqual(problems, [], "\n" + "\n".join(problems))

    def test_lazy_imports_cannot_hide_an_upward_edge(self):
        problems = _ratchet_problems("illegal function-body import", self.analysis.lazy_edges,
                                     BASELINE_LAZY_EDGES, self._describe_edge)
        self.assertEqual(problems, [], "\n" + "\n".join(problems))

    def test_dynamic_imports_are_allowlisted(self):
        self.assertEqual(dynamic_import_sites(), DYNAMIC_IMPORT_SITES,
                         "a dynamic import hides an edge from ast: declare it in DYNAMIC_EDGES")
        modules = discover_modules()
        for src, dst in DYNAMIC_EDGES:
            self.assertIn(src, DYNAMIC_IMPORT_SITES)
            self.assertIn(dst, modules)

    # -- nothing imports cli/ ---------------------------------------------- #

    def test_nothing_imports_cli(self):
        problems = _ratchet_problems("import of cli/", self.analysis.cli_imports,
                                     BASELINE_CLI_IMPORTS, self._describe_edge)
        self.assertEqual(problems, [], "\n" + "\n".join(problems))

    # -- SCCs --------------------------------------------------------------- #

    def test_no_non_trivial_scc_in_core_workspace_engine(self):
        # §2 is zero, not "equal to a frozen count": there is no baseline to match.
        self.assertEqual(BASELINE_CORE_PATH_SCC_MEMBERS, frozenset())
        self.assertEqual(sorted(self.analysis.core_path_scc_members), [],
                         "a non-trivial core/workspace/engine SCC (complete graph, root included)")

    def test_the_graph_is_complete_and_the_package_root_is_not_a_wiring_root(self):
        modules = discover_modules()
        self.assertIn(PACKAGE, modules)
        self.assertEqual(classify(PACKAGE), Place(CORE))
        # Complete graph: the root is a node and function-body ``import otto`` /
        # ``from otto import __version__`` are edges to it.
        into_root = {(e.src, e.lazy) for e in collect_edges() if e.dst == PACKAGE}
        self.assertIn(("otto.skills.documents", True), into_root)
        # ``otto/__init__.py`` is not a second composition root: it imports nothing.
        self.assertEqual(sorted(self.analysis.root_imports), [],
                         "otto/__init__.py wires modules: move the import to otto.bootstrap")

    def test_runtime_and_host_sccs_are_deferred_to_p4_and_cannot_grow(self):
        found = {tuple(sorted(scc)) for scc in self.analysis.side_sccs}
        baseline = {tuple(sorted(members)) for members in DEFERRED_SCCS.values()}
        problems = _ratchet_problems("non-trivial SCC outside the core path", found, baseline,
                                     lambda scc: f"{len(scc)} nodes {list(scc)}")
        self.assertEqual(problems, [], "\n" + "\n".join(problems))

    def test_baseline_entries_are_well_formed(self):
        modules = discover_modules()
        for pair in BASELINE_EDGES | BASELINE_LAZY_EDGES | BASELINE_CLI_IMPORTS:
            self.assertIn(pair[0], modules)
            self.assertIn(pair[1], modules)
        self.assertFalse(BASELINE_EDGES & BASELINE_LAZY_EDGES)
        self.assertLessEqual(BASELINE_CLI_IMPORTS, BASELINE_EDGES | BASELINE_LAZY_EDGES)
        for member in BASELINE_CORE_PATH_SCC_MEMBERS:
            self.assertIn(member, modules)

    # -- P3-R1.2b: the residual is P4's, and it is named -------------------- #

    def test_p3_owned_illegal_edges_are_zero(self):
        """Every illegal pair the graph has is P4-frozen — and nothing is stale.

        The two frozen tables *are* ``P4_DEFERRED_RUNTIME_HOST_EDGES``; comparing
        them to the graph both ways is the ratchet: a new illegal edge fails here
        and in the two ratchet tests above, and an entry the graph no longer has
        (a fixed edge left behind) fails too.  P3 owns zero.
        """
        found = self.analysis.module_edges | self.analysis.lazy_edges
        named = BASELINE_EDGES | BASELINE_LAZY_EDGES
        problems = [f"NEW P3-owned illegal edge: {self._describe_edge(pair)}"
                    for pair in sorted(found - named)]
        problems += [f"STALE P4 entry — fixed, delete it from the table: {pair[0]} -> {pair[1]}"
                     for pair in sorted(named - found)]
        self.assertEqual(problems, [], "\n" + "\n".join(problems))

    def test_every_deferred_edge_carries_its_p4_owner(self):
        """No anonymous debt: each frozen pair names the P4 task that dissolves it."""
        deferred = {**P4_DEFERRED_RUNTIME_HOST_EDGES, **P4_DEFERRED_RUNTIME_HOST_LAZY_EDGES}
        self.assertEqual(set(deferred), set(BASELINE_EDGES | BASELINE_LAZY_EDGES))
        self.assertEqual([pair for pair, owner in deferred.items() if not owner.startswith("P4-")],
                         [], "every deferred edge names its P4 owner")
        # ... and the owners are the real P4 cards, not prose: P4-2a carries the
        # coordination adapter, P4-2b the headless ports, P4-3 the runtime/hosts
        # residuals, P4-5b the schedule merge.
        tasks = {owner.split(" ", 1)[0].split("/")[0] for owner in deferred.values()}
        self.assertTrue({"P4-2a", "P4-2b", "P4-3", "P4-5b"} <= tasks, tasks)


class MechanismTests(unittest.TestCase):
    """The checker catches what it claims to catch, on a synthetic ``otto/``."""

    def _tree(self, files: dict) -> Path:
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="strata-dag-"))
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        files = {"otto/__init__.py": "", **files}
        for rel, text in files.items():
            path = tmp / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return tmp

    def test_tarjan_finds_only_real_cycles(self):
        edges = [Edge("otto.a", "otto.b", 1, False, False), Edge("otto.b", "otto.c", 1, False, False),
                 Edge("otto.c", "otto.a", 1, False, False), Edge("otto.c", "otto.d", 1, False, False)]
        self.assertEqual(non_trivial_sccs(["otto.a", "otto.b", "otto.c", "otto.d"], edges),
                         [frozenset({"otto.a", "otto.b", "otto.c"})])

    def test_an_upward_import_is_illegal_and_a_lazy_one_is_seen(self):
        root = self._tree({
            "otto/core/__init__.py": "",
            "otto/core/ids.py": "def f():\n    from otto.engine import checks\n",
            "otto/engine/__init__.py": "",
            "otto/engine/checks.py": "from otto.core import ids\n",
            "otto/engine/views.py": "from otto.cli import main\n",
            "otto/cli.py": "from .engine import checks\nmain = 1\n",
        })
        result = analyse(root)
        self.assertEqual(result.unclassified, [])
        # core -> engine hidden in a function body; engine -> cli; cli -> engine.
        self.assertEqual(result.lazy_edges, {("otto.core.ids", "otto.engine.checks")})
        self.assertEqual(result.module_edges, {("otto.engine.views", "otto.cli"),
                                               ("otto.cli", "otto.engine.checks")})
        self.assertEqual(result.cli_imports, {("otto.engine.views", "otto.cli")})
        # core.ids <-> engine.checks is a cycle touching the core path, via the lazy edge.
        self.assertEqual(result.core_path_scc_members, {"otto.core.ids", "otto.engine.checks"})

    def test_lazy_edge_alone_closes_a_cycle(self):
        root = self._tree({
            "otto/workspace/__init__.py": "",
            "otto/workspace/a.py": "from . import b\n",
            "otto/workspace/b.py": "def g():\n    from .a import x\n",
        })
        self.assertEqual(analyse(root).core_path_scc_members, {"otto.workspace.a", "otto.workspace.b"})

    def test_the_root_counts_without_fabricating_implicit_parent_cycles(self):
        root = self._tree({
            "otto/core/__init__.py": "",
            "otto/core/a.py": "from otto import __version__\n",
            "otto/core/b.py": "def f():\n    import otto\n    from . import a\n",
        })
        edges = {(e.src, e.dst, e.lazy, e.implicit) for e in collect_edges(root)}
        # One-component targets are edges, lazy or not ...
        self.assertIn(("otto.core.a", "otto", False, False), edges)
        self.assertIn(("otto.core.b", "otto", True, False), edges)
        # ... the root is never the target of an implicit ancestor edge ...
        self.assertFalse([e for e in edges if e[1] == "otto" and e[3]])
        # ... so a leaf root closes no cycle and imports nothing.
        result = analyse(root)
        self.assertEqual(result.core_path_scc_members, frozenset())
        self.assertEqual(result.root_imports, set())

    def test_a_second_wiring_root_and_a_lazy_root_mediated_cycle_are_rejected(self):
        root = self._tree({
            "otto/__init__.py": "def _compose():\n    from .core import ids\n",
            "otto/core/__init__.py": "",
            "otto/core/ids.py": "import otto\n",
            "otto/packs/__init__.py": "",
            "otto/packs/guidance/__init__.py": "",
            "otto/packs/guidance/w.py": "x = 1\n",
        })
        result = analyse(root)
        # The root's function-body import is a root import and closes ids -> otto -> ids.
        self.assertEqual(result.root_imports, {("otto", "otto.core.ids")})
        self.assertEqual(result.core_path_scc_members, {"otto", "otto.core.ids"})
        # Importing a pack from the root is also an upward core -> packs edge.
        wired = self._tree({
            "otto/__init__.py": "def _compose():\n    from .packs.guidance import w\n",
            "otto/packs/__init__.py": "",
            "otto/packs/guidance/__init__.py": "",
            "otto/packs/guidance/w.py": "x = 1\n",
        })
        found = analyse(wired)
        self.assertEqual(found.root_imports, {("otto", "otto.packs.guidance.w")})
        self.assertEqual(found.lazy_edges, {("otto", "otto.packs.guidance.w")})

    def test_sibling_packs_need_a_declared_capability(self):
        root = self._tree({
            "otto/packs/__init__.py": "",
            "otto/packs/boards/__init__.py": "",
            "otto/packs/boards/x.py": "from otto.packs.delivery import y\n",
            "otto/packs/delivery/__init__.py": "",
            "otto/packs/delivery/y.py": "import json\n",
        })
        self.assertEqual(analyse(root).module_edges,
                         {("otto.packs.boards.x", "otto.packs.delivery.y")})

    def test_unclassified_module_and_dynamic_import_are_reported(self):
        root = self._tree({"otto/stray.py": "import importlib\nimportlib.import_module('otto.x')\n"})
        self.assertEqual(analyse(root).unclassified, ["otto.stray"])
        self.assertEqual(dynamic_import_sites(root), {"otto.stray": 1})

    def test_rules_follow_philosophy_section_two(self):
        def ok(src, dst):
            return legal("s", "d", Place(src, "p" if src == PACKS else ""),
                         Place(dst, "p" if dst == PACKS else ""))
        self.assertTrue(ok(CLI, APPLICATION) and ok(CLI, BOOTSTRAP))
        self.assertFalse(ok(CLI, ENGINE) or ok(APPLICATION, CLI) or ok(BOOTSTRAP, CLI))
        self.assertFalse(ok(ENGINE, PACKS) or ok(ADAPTERS, WORKSPACE) or ok(CORE, WORKSPACE))
        self.assertTrue(ok(BOOTSTRAP, ADAPTERS) and ok(PACKS, ENGINE) and ok(ADAPTERS, CORE))
        self.assertFalse(ok(PACKS, ADAPTERS) or ok(PACKS, APPLICATION))

    # -- the four negative controls (r-round-1.md Finding 2) --------------- #
    # Finding 2: "Negative controls must reject a second privileged module,
    # private pack reach, undeclared sibling access and lazy backedges."

    def test_a_second_privileged_module_cannot_cross_onto_both_side_strata(self):
        """Only the composition root wires ``adapters`` and ``packs`` together."""
        privileged = {"otto/bootstrap/__init__.py": "",
                      "otto/bootstrap/wiring.py": ("from otto.hosts.base import b\n"
                                                   "from otto.packs.guidance.w import w\n"),
                      "otto/hosts/__init__.py": "", "otto/hosts/base.py": "x = 1\n",
                      "otto/packs/__init__.py": "", "otto/packs/guidance/__init__.py": "",
                      "otto/packs/guidance/w.py": "x = 1\n"}
        self.assertEqual(analyse(self._tree(privileged)).module_edges, set(),
                         "the composition root reaches both side strata")
        # The very same reach from a module that is not the composition root is a
        # violation: a second module may not hold bootstrap's cross-strata reach.
        second = self._tree({**privileged, "otto/engine/__init__.py": "",
                             "otto/engine/checks.py": ("from otto.hosts.base import b\n"
                                                       "from otto.packs.guidance.w import w\n")})
        self.assertEqual(analyse(second).module_edges,
                         {("otto.engine.checks", "otto.hosts.base"),
                          ("otto.engine.checks", "otto.packs.guidance.w")})

    def test_private_pack_reach_is_rejected(self):
        """A private module of one pack is as unreachable as a public one."""
        root = self._tree({
            "otto/core/__init__.py": "", "otto/core/ids.py": "x = 1\n",
            "otto/packs/__init__.py": "", "otto/packs/boards/__init__.py": "",
            "otto/packs/boards/_internal.py": "def helper():\n    return 1\n",
            "otto/packs/delivery/__init__.py": "",
            "otto/packs/delivery/y.py": "from otto.packs.boards._internal import helper\n",
            "otto/engine/__init__.py": "",
            "otto/engine/checks.py": "from otto.packs.boards._internal import helper\n",
        })
        result = analyse(root)
        # The private submodule is a module like any other: it cannot hide the reach.
        self.assertIn("otto.packs.boards._internal", discover_modules(root))
        self.assertEqual(result.module_edges,
                         {("otto.packs.delivery.y", "otto.packs.boards._internal"),
                          ("otto.engine.checks", "otto.packs.boards._internal")})

    def test_undeclared_sibling_pack_access_is_rejected(self):
        """No sibling pack, no declared capability: the only escape is empty."""
        root = self._tree({
            "otto/packs/__init__.py": "", "otto/packs/boards/__init__.py": "",
            "otto/packs/boards/boards.py": "x = 1\n",
            "otto/packs/delivery/__init__.py": "",
            "otto/packs/delivery/y.py": "from otto.packs.boards import boards\n",
        })
        result = analyse(root)
        self.assertEqual(result.module_edges,
                         {("otto.packs.delivery.y", "otto.packs.boards.boards")})
        # ... and it stays refused: nothing declares the capability that legalises it.
        self.assertEqual(DECLARED_CAPABILITY_EDGES, frozenset(),
                         "add no bypass: §2 stays intact (ruling #175/8220437405 item 1)")
        self.assertFalse(legal("otto.packs.delivery.y", "otto.packs.boards.boards",
                               Place(PACKS, "delivery"), Place(PACKS, "boards")))

    def test_lazy_backedges_are_rejected(self):
        """A backedge inside a function body is an edge, not a hiding place."""
        root = self._tree({
            "otto/packs/__init__.py": "", "otto/packs/boards/__init__.py": "",
            "otto/packs/boards/boards.py": "def read():\n    from otto.hosts.base import b\n",
            "otto/hosts/__init__.py": "", "otto/hosts/base.py": "x = 1\n",
        })
        result = analyse(root)
        # The pack reaches a side stratum from inside a function: a lazy violation,
        # and *not* a module-level one (so it cannot hide in ``module_edges``).
        self.assertEqual(result.module_edges, set())
        self.assertEqual(result.lazy_edges,
                         {("otto.packs.boards.boards", "otto.hosts.base")})
        # A lazy backedge to a sibling pack is caught too, and closes no blind spot.
        sibling = self._tree({
            "otto/packs/__init__.py": "", "otto/packs/boards/__init__.py": "",
            "otto/packs/boards/boards.py": "def read():\n    from otto.packs.delivery import y\n",
            "otto/packs/delivery/__init__.py": "", "otto/packs/delivery/y.py": "x = 1\n",
        })
        self.assertEqual(analyse(sibling).lazy_edges,
                         {("otto.packs.boards.boards", "otto.packs.delivery.y")})


# --------------------------------------------------------------------------- #
# The frozen P4 residual (generated; edit only by DELETING what a change fixed).
# Format: ``src -> dst dst ...`` with the ``otto.`` prefix omitted.
# Regenerate for review: python3 tests/test_strata_dag.py --print-baseline
#
# P3-R1.2b (ruling ``#175/8220437405`` item 4) partitioned the residual so that
# **P3-owned illegal edges are zero**: every illegal pair the graph has is one of
# the P4-deferred edges below, annotated with the P4 task that owns its
# dissolution.  P3 closed its own: Bucket A (``cli`` -> ``config``/``exits``/
# ``templates``/``transitions`` eager, 40 lazy ``cli`` -> … and 9 lazy
# ``calibration.cli`` -> ``calibration.*`` — routed through ``otto.bootstrap``),
# Bucket D (``impact`` -> ``packs.guidance.agent_tests`` — the case grammar moved
# to ``otto.core.agent_cases``), Bucket E (``skills.documents`` ->
# ``runtime.context`` — the ``[when]`` scoped context moved to
# ``otto.core.scoped_context``).  What is left is the runtime/host substrate, and
# ``plan.md`` Limit 5 keeps it where it is until P4.
# --------------------------------------------------------------------------- #

def _pairs(text: str) -> frozenset:
    pairs, src = set(), ""
    for line in text.strip().splitlines():
        if "->" in line:  # an indented line without ``->`` continues the previous one
            head, _, line = line.partition("->")
            src = f"{PACKAGE}.{head.strip()}"
        pairs.update((src, f"{PACKAGE}.{dst}") for dst in line.split())
    return frozenset(pairs)


def _names(text: str) -> frozenset:
    return frozenset(f"{PACKAGE}.{name}" for name in text.split())


# BEGIN GENERATED BASELINE

#: The P4-deferred runtime/host residual, one entry per illegal **module-level**
#: edge, keyed by ``(src, dst)``; the value is the P4 task that owns dissolving it
#: (``plan.md`` Limit 5: "the runtime/host substrate stays where it is until P4").
#: Nothing here is P3's: ``test_p3_owned_illegal_edges_are_zero`` holds the two
#: tables equal to the graph's, so a new illegal edge fails and a stale entry
#: fails.  Bucket B is the ruling's ``hosts`` ↔ ``runtime``/``session_logs``/
#: ``wake``/``idle_detection``/``coordination``/``packs.boards``/
#: ``packs.delivery.dispatch_ports`` set; Bucket C is ``runtime.quick_chat``/
#: ``wake``/``shared_reads`` → ``packs.boards.*``.
P4_DEFERRED_RUNTIME_HOST_EDGES = {
    # -- Bucket B: the host substrate ↔ every runtime-side authority --------- #
    ("otto.coordination", "otto.hosts.issue_handoff"):
        "P4-2a — the one Git CAS coordination adapter over refs/otto/coordination",
    ("otto.hosts.fleet_observer", "otto.wake"):
        "P4-2b — the wake lease becomes a headless port",
    ("otto.hosts.session_index", "otto.usage"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.hosts.worker_helpers", "otto.worker_brief"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.hosts.worker_start", "otto.worker_brief"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.idle_detection", "otto.hosts.worker_health"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.runtime.launch", "otto.hosts.base"):
        "P4-3 — the runtime leaf reads the host binding store (P4-4 cuts its backend reach)",
    ("otto.session_logs.archive", "otto.hosts.worker_checkpoint"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.session_logs.capture", "otto.hosts.omp_controller"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.session_logs.inventory", "otto.hosts"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.session_logs.inventory", "otto.hosts.omp_controller"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.session_logs.restore", "otto.hosts.session_index"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.session_logs.restore", "otto.hosts.worker_checkpoint"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.wake", "otto.hosts.worker_checkpoint"):
        "P4-2b — the wake lease becomes a headless port",
    ("otto.wake", "otto.hosts.worker_health"):
        "P4-2b — the wake lease becomes a headless port",
    # -- Bucket C: the runtime chat/wake substrate → the boards pack --------- #
    ("otto.runtime.quick_chat", "otto.packs.boards.boards"):
        "P4-2b — the chat wiring moves onto the Git CAS authority",
    ("otto.runtime.quick_chat", "otto.packs.boards.comms"):
        "P4-2b — the chat wiring moves onto the Git CAS authority",
    ("otto.wake", "otto.packs.boards.boards"):
        "P4-2b — the wake lease becomes a headless port",
    ("otto.shared_reads", "otto.packs.boards.boards"):
        "P4-3 — the shared GitHub read loses its boards reach",
    # -- the runtime substrate's remaining side-strata reach ----------------- #
    # Not in the ruling's B/C enumeration (`wake` reads the GitHub adapter's
    # shared-read cache rather than a board), but the same substrate and the same
    # owner; recorded here rather than left in a bucket of one.
    ("otto.wake", "otto.shared_reads"):
        "P4-2b — the wake lease becomes a headless port",
}

#: The same partition for the pairs that occur **only** inside function bodies
#: (``BASELINE_LAZY_EDGES``): a backedge may not hide in a call site.
P4_DEFERRED_RUNTIME_HOST_LAZY_EDGES = {
    # -- Bucket B ----------------------------------------------------------- #
    ("otto.hosts.worker_start", "otto.session_logs.inventory"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.packs.boards.boards", "otto.hosts"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.packs.boards.correspondence", "otto.hosts.session_index"):
        "P4-3 — clear the measured runtime/hosts residuals",
    ("otto.packs.delivery.dispatch_ports", "otto.hosts.schedule"):
        "P4-5b — the dispatch runner reads the host's durable schedules",
    ("otto.runtime.admission", "otto.hosts.worker_limits"):
        "P4-3 — clear the measured runtime/hosts residuals",
    # -- Bucket C ----------------------------------------------------------- #
    ("otto.wake", "otto.packs.boards.comms"):
        "P4-2b — the wake lease becomes a headless port",
    # -- checked, not closed: transfers with Bucket C (ruling item 4) -------- #
    # ``dispatch_types.Finding.to_dict`` projects through the one P1-3 home.  The
    # delegation *is* pinned: ``tests/test_read_model_neutrality.py:137-149``
    # requires `project_finding`'s only top-level definition to be
    # ``otto/packs/boards/health.py`` **and** requires this module to carry
    # ``from ..boards.health import project_finding`` (level 2) literally, so any
    # P3 port that removed the import would make that assertion untrue.  The P3
    # disposition is therefore the ruling's second branch: document the transfer.
    ("otto.packs.delivery.dispatch_types", "otto.packs.boards.health"):
        "P4-2b/P5 — pinned by tests/test_read_model_neutrality.py:137-149 "
        "(one-home projection); transfers with Bucket C",
}

BASELINE_EDGES = frozenset(P4_DEFERRED_RUNTIME_HOST_EDGES)
BASELINE_LAZY_EDGES = frozenset(P4_DEFERRED_RUNTIME_HOST_LAZY_EDGES)
BASELINE_CLI_IMPORTS = _pairs("""
""")
BASELINE_CORE_PATH_SCC_MEMBERS = _names("""
""")
#: The non-trivial SCCs outside the core path.  Philosophy §2 requires zero only
#: in ``core``/``workspace``/``engine``; these are frozen so they cannot grow.
#: Peeling a pack *out* of the core path needs no entry here when what is left
#: is acyclic: P3-F1l removed every core-path import of ``otto.packs.boards.*``
#: (``config``/``effects``/``runtime.brief``), and the boards pack that remained
#: (``boards`` ← ``comms``/``comms_inbox``/``correspondence``/``health``) has no
#: cycle at all, so it is several singletons and not an SCC.  P3-F1m peeled the
#: ``runtime`` pack out the same way — ``config`` read ``WAKE_OWNERS`` from
#: ``runtime.schedules`` and ``checks`` read the routing and allocation readers
#: directly — and both now reach a moved home in ``core`` or the engine's
#: registration seam; unlike the boards pack, what is left of the runtime pack is
#: still cyclic (its members reach ``config``/``views`` lazily), so it is frozen
#: below instead of dissolving.  P3-F1n peeled the four remaining ``workspace``
#: modules — ``config``, ``records``, ``pipelines``, ``relationships`` — off the
#: core path the same way: the declared-table grammar moved to its one home in
#: ``core.declared_table``, the ``otto.toml`` grammar and its walker to
#: ``core.declaration_grammar``, and the engine callables ``config`` composes
#: (``CheckPolicy``, ``_DeclaredBatchProvider``, ``rule_factory`` and the
#: organisation trio) over the engine's declared seam in ``core.engine_seams``.
#: Nothing new is deferred — with ``records``/``config`` no longer reaching
#: ``checks``, the four are acyclic.  P3-F1o then dissolved the last core-path
#: SCC, the eight ``engine`` modules (``builtins``, ``checks``, ``conformance``,
#: ``declarations``, ``effects``, ``templates``, ``transitions``, ``views``), by
#: handing their upward callables over the same declared seam in
#: ``core.engine_seams``, so ``BASELINE_CORE_PATH_SCC_MEMBERS`` above is empty.
#: ``hosts`` is the host substrate — **DEFERRED to P4** (the headless-runtime
#: project owns it; P3 "may not move the runtime") — and exists only through
#: function-body imports.  ``session_logs`` is outside both §2's SCC rule and
#: P4's stated scope; it is frozen so it is visible and cannot grow.  The
#: runtime-substrate SCC frozen here at ``18f71ae0`` fused into the core-path
#: SCC at ``17ef7d4d``; P3-F1n re-classified it back out, and it is frozen
#: below under "runtime substrate"; the T1 delta inventory §8 records why.
#: Nothing else is deferred.
DEFERRED_SCCS = {
    "controller: P4-5a host-local leaf, frozen": _names("""
        controller controller.fence controller.runner controller.shadow"""),
    "hosts: deferred to P4": _names("""
        hosts hosts.base hosts.omp_controller hosts.omp_relay hosts.schedule"""),
    "session_logs: no owner yet, frozen": _names("""
        session_logs session_logs.archive session_logs.capture session_logs.restore"""),
    "packs.delivery.contribution: re-classified from BASELINE_CORE_PATH_SCC_MEMBERS": _names("""
        packs.delivery.contribution packs.delivery.contribution_auto_merge
        packs.delivery.contribution_setup"""),
    # Isolated by P3-F1h: ``declarations`` no longer imports the delivery pack, so
    # the ``delivery``/``delivery_guards`` cycle fell out of the core-path SCC. It
    # touches zero ``core``/``workspace``/``engine`` modules; frozen here so it
    # cannot grow, and handed to P5 (pack-boundary consolidation) for dissolution.
    "packs.delivery.delivery: isolated by P3-F1h, frozen for P5": _names("""
        packs.delivery.delivery packs.delivery.delivery_guards"""),
    "runtime substrate: re-classified from BASELINE_CORE_PATH_SCC_MEMBERS, frozen for P4": _names("""
        runtime.quick_chat wake"""),
    # Isolated by P3-F1i: ``config`` no longer imports the dispatch pack, so its
    # cycle fell out of the core-path SCC. The declaration reader itself moved to
    # ``core.dispatch_manifest`` (a ``workspace`` module may not import a pack, and
    # ``config`` must read a ``[dispatch]`` manifest at load), and the reading half
    # of ``dispatch_decisions``/``dispatch_known_red`` moved with it, so only the
    # pack's runtime cycle is left here. It touches zero
    # ``core``/``workspace``/``engine`` modules; frozen here so it cannot grow, and
    # handed to P5 (pack-boundary consolidation) for dissolution.
    "packs.delivery.dispatch: isolated by P3-F1i, frozen for P5": _names("""
        packs.delivery.dispatch_admission packs.delivery.dispatch_capacity
        packs.delivery.dispatch_config packs.delivery.dispatch_ports
        packs.delivery.dispatch_state"""),
    # Isolated by P3-F1j: the engine's authored-document and workstream-section
    # readers now arrive over the registration seams (``checks``, ``templates``,
    # ``views``) the guidance pack fills at import, so the pack's own cycle fell
    # out of the core-path SCC. No ``core``/``workspace``/``engine`` module is a
    # member; frozen here so it cannot grow, and handed to P5 (pack-boundary
    # consolidation) for dissolution.
    "packs.guidance: isolated by P3-F1j, frozen for P5": _names("""
        packs.guidance.agent_tests packs.guidance.workstreams skills.builder
        skills.documents"""),
    # Isolated by P3-F1m: the core path's three remaining imports of the runtime
    # pack are gone (``config`` read ``WAKE_OWNERS`` from ``runtime.schedules``;
    # ``checks`` read the routing and allocation readers directly), so the pack's
    # own cycle fell out of the core-path SCC. ``WAKE_OWNERS`` moved to its one
    # home in ``core.schedules`` and the two reader sets arrive over the engine's
    # registration seam, which ``runtime.routing``/``runtime.allocation`` fill at
    # import. It touches zero ``core``/``workspace``/``engine`` modules; frozen
    # here so it cannot grow, and handed to P4 (the headless-runtime project,
    # which owns ``runtime``) for dissolution.
    "runtime pack: isolated by P3-F1m, frozen for P4": _names("""
        adherence managed_models runtime runtime.allocation runtime.brief
        runtime.lanes runtime.launch runtime.supervisor"""),
}
# END GENERATED BASELINE


def _render_baseline() -> str:
    import textwrap
    result = analyse()
    sccs = non_trivial_sccs(discover_modules(), collect_edges())

    def pairs_block(pairs):
        grouped = defaultdict(list)
        for src, dst in sorted(pairs):
            grouped[src[len(PACKAGE) + 1:]].append(dst[len(PACKAGE) + 1:])
        lines = []
        for src, dsts in grouped.items():
            lines += textwrap.wrap(f"{src} -> {' '.join(dsts)}", 96, subsequent_indent="    ",
                                   break_long_words=False)
        return "\n".join(lines)

    def names_block(names):
        return "\n".join(textwrap.wrap(" ".join(sorted(n[len(PACKAGE) + 1:] for n in names)), 96,
                                       break_long_words=False))

    def owner_block(pairs, owners):
        """The frozen table's own format: one ``(src, dst): owner`` entry per pair."""
        lines = []
        default_owner = "P4-<owner> — say why it is P4\u2019s"
        for pair in sorted(pairs):
            lines.append(f'    {pair!r}:')
            lines.append(f'        {owners.get(pair, default_owner)!r},')
        return "\n".join(lines)

    out = ['P4_DEFERRED_RUNTIME_HOST_EDGES = {',
           owner_block(result.module_edges, P4_DEFERRED_RUNTIME_HOST_EDGES),
           '}',
           'P4_DEFERRED_RUNTIME_HOST_LAZY_EDGES = {',
           owner_block(result.lazy_edges, P4_DEFERRED_RUNTIME_HOST_LAZY_EDGES),
           '}',
           f'BASELINE_CLI_IMPORTS = _pairs("""\n{pairs_block(result.cli_imports)}\n""")',
           f'BASELINE_CORE_PATH_SCC_MEMBERS = _names("""\n{names_block(result.core_path_scc_members)}\n""")']
    deferred = [f"    {tuple(sorted(s))!r}: ..." for s in sorted(result.side_sccs, key=lambda s: sorted(s))]
    out.append("# side SCCs found (fill DEFERRED_SCCS by hand):\n# " + "\n# ".join(deferred))
    out.append(f"# {len(sccs)} non-trivial SCCs in total")
    return "\n".join(out)


if __name__ == "__main__":
    if "--print-baseline" in sys.argv:
        print(_render_baseline())
    else:
        unittest.main()
