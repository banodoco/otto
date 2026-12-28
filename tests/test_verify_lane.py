"""Regression cases for the refactor-lane self-check ``verify_lane.py``.

The lane-bundle check 3 must accept a freshly authored five-column counted pack
(the event-backed contract writes no committed counter), keep reading a
historical six-column pack, and still refuse a malformed allowance.
"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
# Import without leaving a ``__pycache__`` beside the tool: the packaging test
# treats every file under ``guidance/`` as an authored source file.
_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    SPEC = spec_from_file_location(
        "verify_lane", ROOT / "guidance/workstreams/architecture-audit-and-refactor-lane/tools/verify_lane.py")
    verify_lane = module_from_spec(SPEC)
    SPEC.loader.exec_module(verify_lane)
finally:
    sys.dont_write_bytecode = _bytecode

PROJECTS = verify_lane.PROJECTS
DOSSIERS = verify_lane.DOSSIERS

TOML = "\n".join(
    ['[projects]']
    + [f'"{slug}" = {{ stops = ["RS{n}", "R"], routes = ["S", "S"] }}'
       for n, slug in enumerate(PROJECTS, 1)]
)
ONE = '[projects]\n"p1" = { stops = ["RS1", "R"], routes = ["S", "S"] }\n'

PHILOSOPHY = "The lane unifies identity, authority and evidence; it never counts files.\n"
FACTS = "# Narrow facts\n\nNo counts are hardcoded here.\n"


def _tasks(number, progress):
    """A reachable pack for project ``number``; ``progress`` adds the 6th cell."""
    rows = [
        ("P%d-1 base" % number, "S", "—", "base", "proof"),
        ("RS%d review" % number, "S", "P%d-1" % number, "read-only", "critique"),
        ("R final", "S", "RS%d" % number, "read-only", "verdict"),
    ]
    if number == 4:  # the RS4-before-P4-6 invariant check 2 guards
        rows = [
            ("P4-5a base", "S", "—", "base", "proof"),
            ("RS4 review", "S", "P4-5a", "read-only", "critique"),
            ("P4-6 landing", "S", "RS4", "land", "proof"),
            ("R final", "S", "P4-6", "read-only", "verdict"),
        ]
    head = "| Task / outcome | Route | Depends on | Scope | Focused proof |"
    rule = "| --- | --- | --- | --- | --- |"
    if progress:
        head += " Progress |"
        rule += " --- |"
    lines = ["# Tasks", "", head, rule]
    for name, route, dep, scope, proof in rows:
        cell = "[ ] rounds used: 0 of 1" if progress and _is_stop(name) else "[ ]"
        cells = f"| {name} | {route} | {dep} | {scope} | {proof} |"
        lines.append(cells + (f" {cell} |" if progress else ""))
    return "\n".join(lines) + "\n"


def _is_stop(name):
    stop = name.split()[0]
    return stop.startswith("RS") or stop == "R"


def write_lane(root, progress=False):
    """A complete, minimal, passing lane bundle."""
    (root / "dossiers").mkdir(parents=True)
    (root / "technical-philosophy.md").write_text(PHILOSOPHY, encoding="utf-8")
    (root / "narrow-facts.md").write_text(FACTS, encoding="utf-8")
    for dossier in DOSSIERS:
        (root / "dossiers" / f"dossier-{dossier}.md").write_text("# Dossier\n", encoding="utf-8")
    lane = root / "lane-bundle"
    (lane / "releases" / "architecture-consolidation" / "briefs").mkdir(parents=True)
    (lane / "review-stops-patch.toml").write_text(TOML, encoding="utf-8")
    (lane / "releases" / "architecture-consolidation.md").write_text(
        "# Release — architecture consolidation\n\n"
        "## Rulings and readiness\n\n"
        "### Portfolio fit @ 068f708a\n\n"
        "| Lens | Finding | Cards affected | Disposition |\n"
        "| --- | --- | --- | --- |\n"
        "| Custody | one owner per seam | P1-1 | adopt |\n"
        "| Same seam, two owners | resolved | P2-1 | adopt |\n"
        "| Pays twice | deduplicated | P3-1 | adopt |\n",
        encoding="utf-8")
    (lane / "releases" / "architecture-consolidation" / "briefs" / "architecture-consolidation.md"
     ).write_text("# Brief\n", encoding="utf-8")
    for number, slug in enumerate(PROJECTS, 1):
        pack = lane / "projects" / slug
        pack.mkdir(parents=True)
        (pack / "plan.md").write_text("# Plan\n", encoding="utf-8")
        (pack / "inputs.md").write_text("# Inputs\n", encoding="utf-8")
        (pack / "tasks.md").write_text(_tasks(number, progress), encoding="utf-8")
    return root


def failures_for(toml, tasks_by_slug):
    """Run check_review_stops over one manifest and its packs; return failures."""
    with tempfile.TemporaryDirectory() as tmp:
        projects = Path(tmp) / "projects"
        projects.mkdir()
        for slug, tasks in tasks_by_slug.items():
            pack = projects / slug
            pack.mkdir()
            (pack / "tasks.md").write_text(tasks, encoding="utf-8")
        patch = Path(tmp) / "review-stops-patch.toml"
        patch.write_text(toml, encoding="utf-8")
        fails = []
        verify_lane.check_review_stops(patch, projects, lambda c, m: fails.append(f"[{c}] {m}"))
        return fails


FIVE = ("| Task | Route | Depends on | Scope | Focused proof |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| P1-1 base | S | — | base | proof |\n"
        "| RS1 review | S | P1-1 | read-only | critique |\n"
        "| R final | S | RS1 | read-only | verdict |\n")
SIX = ("| Task | Route | Depends on | Scope | Focused proof | Progress |\n"
       "| --- | --- | --- | --- | --- | --- |\n"
       "| P1-1 base | S | — | base | proof | [ ] |\n"
       "| RS1 review | S | P1-1 | read-only | critique | [ ] rounds used: 0 of 1 |\n"
       "| R final | S | RS1 | read-only | verdict | [ ] rounds used: 0 of 1 |\n")
SIX_SPENT = SIX.replace(
    "[ ] rounds used: 0 of 1 |",
    "[x] [ACCEPT](https://github.com/banodoco/otto/issues/132#issuecomment-201) rounds used: 1 of 1 |")
SIX_MALFORMED = SIX.replace("rounds used: 0 of 1", "rounds used: 0 of 2")
OPEN_R = "| verdict | [ ] rounds used: 0 of 1 |\n"
RECEIPT = "https://github.com/banodoco/otto/issues/132#issuecomment-201"
#: Each is one broken R cell on the otherwise passing six-column pack.
BROKEN_R = {
    "bare box": "| verdict | [ ] |\n",
    "missing sixth cell": "| verdict |\n",
    "unchecked ACCEPT": f"| verdict | [ ] [ACCEPT]({RECEIPT}) rounds used: 1 of 1 |\n",
    "counter without colon": "| verdict | [ ] rounds used 0 of 1 |\n",
}


class NewPackCase(unittest.TestCase):
    def test_five_column_counted_pack_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(verify_lane.run(write_lane(Path(tmp))), 0)

    def test_six_column_historical_pack_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(verify_lane.run(write_lane(Path(tmp), progress=True)), 0)


class CheckReviewStopsCase(unittest.TestCase):
    def test_five_column_row_needs_no_counter(self):
        self.assertEqual(failures_for(ONE, {"p1": FIVE}), [])

    def test_open_counter_accepted(self):
        self.assertEqual(failures_for(ONE, {"p1": SIX}), [])

    def test_spent_counter_accepted(self):
        self.assertEqual(failures_for(ONE, {"p1": SIX_SPENT}), [])

    def test_malformed_counter_rejected(self):
        fails = failures_for(ONE, {"p1": SIX_MALFORMED})
        self.assertTrue(any("malformed counter cell" in f for f in fails), fails)

    def test_open_hold_counter_accepted(self):
        held = SIX.replace(OPEN_R, f"| verdict | [ ] [HOLD 1/1]({RECEIPT}) rounds used: 1 of 1 |\n")
        self.assertEqual(failures_for(ONE, {"p1": held}), [])

    def test_a_counted_row_without_its_exact_counter_is_rejected(self):
        for name, cell in BROKEN_R.items():
            with self.subTest(name):
                fails = failures_for(ONE, {"p1": SIX.replace(OPEN_R, cell)})
                self.assertEqual(len(fails), 1, fails)
                self.assertIn("stop R ", fails[0])

    def test_a_duplicate_stop_row_is_rejected(self):
        # The dependency graph keeps the last row, so a second one must not hide.
        fails = failures_for(ONE, {"p1": SIX + "| R final | S | RS1 | read-only | verdict | [ ] |\n"})
        self.assertEqual(fails, ["[3] p1: stop R has more than one row"])

    def test_a_counter_on_a_five_column_row_is_rejected(self):
        tasks = FIVE.replace("| verdict |\n", "| [ ] rounds used: 0 of 1 |\n")
        fails = failures_for(ONE, {"p1": tasks})
        self.assertTrue(any("malformed counter cell" in f for f in fails), fails)

    def test_stops_routes_length_mismatch_rejected(self):
        toml = '[projects]\n"p1" = { stops = ["RS1", "R"], routes = ["S"] }\n'
        fails = failures_for(toml, {"p1": FIVE})
        self.assertTrue(any("stops/routes length mismatch" in f for f in fails), fails)

    def test_duplicate_stop_rejected(self):
        toml = '[projects]\n"p1" = { stops = ["RS1", "RS1"], routes = ["S", "S"] }\n'
        fails = failures_for(toml, {"p1": FIVE})
        self.assertTrue(any("duplicate or empty stop" in f for f in fails), fails)

    def test_empty_route_rejected(self):
        toml = '[projects]\n"p1" = { stops = ["RS1"], routes = [""] }\n'
        fails = failures_for(toml, {"p1": FIVE})
        self.assertTrue(any("empty route" in f for f in fails), fails)

    def test_missing_stop_row_rejected(self):
        tasks = ("| Task | Route | Depends on | Scope | Focused proof |\n"
                 "| --- | --- | --- | --- | --- |\n"
                 "| P1-1 base | S | — | base | proof |\n"
                 "| R final | S | P1-1 | read-only | verdict |\n")
        fails = failures_for(ONE, {"p1": tasks})
        self.assertTrue(any("is not a tasks.md row" in f for f in fails), fails)

    def test_exempt_entry_needs_no_pack(self):
        self.assertEqual(failures_for('[projects]\n"p1" = { stops = [] }\n', {}), [])

    def test_invalid_toml_rejected(self):
        fails = failures_for("[projects\nbroken", {})
        self.assertTrue(any(f.startswith("[4]") for f in fails), fails)


if __name__ == "__main__":
    unittest.main()
