"""CA-2: the origin-lineage session-tree reader.

One fixture carries the whole card: a root transcript, three nested subagent
JSONLs, two ``__advisor`` side-chats, a fork written in reverse order, a
divergent collision, and the aggregated ``TaskToolDetails.usage`` OMP attaches
to a parent ``tool_result`` (TRAP A). The exact totals are the proof that a
lane's spend covers its children exactly once, that nothing is silently
double-counted or read as ``$0.00``, and that an unreadable tree or an
unpinned shape fails *loud* (``D5a``).
"""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from otto.accounting import schema, session_reader
from otto.cli import _parser
from otto.core.invocation_id import canonical_invocation_id

SESSION_UUID = "11111111-1111-1111-1111-111111111111"
SESSION_STEM = f"2026-12-26T10-00-00Z_{SESSION_UUID}"
PROJECT_DIR = "-home-otto-project"
SESSION_START = datetime(2026, 12, 26, 10, 0, 0, tzinfo=timezone.utc)

#: The aggregated child usage OMP hangs off a parent ``tool_result`` (TRAP A).
#: Reading it would double-count the nested JSONL this reader already reads.
TRAP_A_USAGE = {"input": 9999, "output": 9999, "totalTokens": 19998,
                "cost": {"input": 9.0, "output": 0.99, "total": 9.99}}

# The six counted rows of the fixture, and what each is worth. Components sum to
# the row's own ``total``, so the rollup can be checked in both directions.
ROOT_E2_COST = {"input": 0.30, "output": 0.10, "cacheRead": 0.05, "cacheWrite": 0.05,
                "total": 0.50}
ALPHA_E3_COST = {"input": 0.15, "output": 0.10, "total": 0.25}
BETA_E4_COST = {"input": 0.20, "output": 0.10, "total": 0.30}
GAMMA_E5_COST = {"input": 0.30, "output": 0.10, "total": 0.40}
ADVISOR_E6_COST = {"input": 0.04, "output": 0.01, "total": 0.05}
REVIEW_E7_COST = {"input": 0.05, "output": 0.01, "total": 0.06}
#: The divergent copy of ``e3``: same identity, different content, never summed.
DIVERGENT_E3_COST = {"input": 0.60, "output": 0.39, "total": 0.99}

EXPECTED_TURNS = 6
EXPECTED_TOKENS = {"input": 1110, "output": 111, "cacheRead": 5, "cacheWrite": 1,
                   "reasoningTokens": 0, "total": 1227}
EXPECTED_COST = {"input": 1.04, "output": 0.42, "cacheRead": 0.05, "cacheWrite": 0.05,
                 "total": 1.56}


def _ts(minutes: float) -> str:
    """An ISO-8601 write-time stamp ``minutes`` after the session start."""
    return (SESSION_START + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _message(entry_id: str, *, minutes: float, role: str = "assistant", **payload) -> dict:
    """One OMP 17.4.0 ``message`` entry."""
    record = {"type": "message", "id": entry_id, "timestamp": _ts(minutes),
              "parentId": None, "message": {"role": role, **payload}}
    return record


def _assistant(entry_id: str, *, minutes: float, input_tokens: int, output_tokens: int,
               cost: dict, cache_read: int = 0, cache_write: int = 0) -> dict:
    """One counted assistant message carrying OMP's own write-time cost."""
    usage = {"input": input_tokens, "output": output_tokens, "cacheRead": cache_read,
             "cacheWrite": cache_write,
             "totalTokens": input_tokens + output_tokens + cache_read + cache_write,
             "cost": dict(cost)}
    return _message(entry_id, minutes=minutes, usage=usage, model="claude-opus-5",
                    provider="anthropic", api="anthropic-messages")


def _write(path: Path, records) -> None:
    lines = [record if isinstance(record, str) else json.dumps(record) for record in records]
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")


class Fixture:
    """The acceptance session tree, written once into a temporary directory."""

    def __init__(self, base: Path):
        self.base = base
        self.sessions = base / "sessions"
        self.root = self.sessions / PROJECT_DIR / f"{SESSION_STEM}.jsonl"
        self.children = self.root.with_suffix("")
        self.alpha = self.children / "agent-alpha.jsonl"
        self.beta = self.children / "agent-beta.jsonl"
        self.gamma = self.children / "agent-gamma.jsonl"
        self.advisor = self.children / "__advisor.jsonl"
        self.review_advisor = self.children / "__advisor.review.jsonl"

    @property
    def files(self) -> tuple[str, ...]:
        """The canonical read order: root, subagents (sorted), advisors (sorted)."""
        return tuple(str(path) for path in (
            self.root, self.alpha, self.beta, self.gamma, self.advisor,
            self.review_advisor))


def write_fixture(base: Path) -> Fixture:
    """Write the acceptance tree: root + 3 subagents + 2 advisors + every trap."""
    tree = Fixture(base)
    tree.children.mkdir(parents=True)
    root_e2 = _assistant("e2", minutes=1, input_tokens=100, output_tokens=10,
                         cache_read=5, cache_write=1, cost=ROOT_E2_COST)
    alpha_e3 = _assistant("e3", minutes=3, input_tokens=200, output_tokens=20,
                          cost=ALPHA_E3_COST)
    beta_e4 = _assistant("e4", minutes=4, input_tokens=300, output_tokens=30,
                         cost=BETA_E4_COST)
    gamma_e5 = _assistant("e5", minutes=5, input_tokens=400, output_tokens=40,
                          cost=GAMMA_E5_COST)
    advisor_e6 = _assistant("e6", minutes=6, input_tokens=50, output_tokens=5,
                            cost=ADVISOR_E6_COST)
    review_e7 = _assistant("e7", minutes=7, input_tokens=60, output_tokens=6,
                           cost=REVIEW_E7_COST)
    divergent_e3 = _assistant("e3", minutes=3, input_tokens=200, output_tokens=20,
                              cost=DIVERGENT_E3_COST)

    _write(tree.root, [
        {"type": "session_start", "id": "s0", "timestamp": _ts(0),
         "sessionId": SESSION_UUID, "ompVersion": session_reader.OMP_VERSION},
        _message("p1", minutes=0.5, role="user", content="go"),
        root_e2,
        # TRAP A in both shapes OMP writes it: a tool-result *message* and a
        # typed ``tool_result`` entry, each carrying the child's aggregate.
        _message("t1", minutes=2, role="toolResult", details={"usage": TRAP_A_USAGE}),
        {"type": "tool_result", "id": "t2", "timestamp": _ts(2.2),
         "toolCallId": "t1", "details": {"usage": TRAP_A_USAGE}},
        {"type": "future_event", "id": "f1", "timestamp": _ts(2.5)},
        "{not json",
    ])
    _write(tree.alpha, [
        {"type": "model_change", "id": "m1", "timestamp": _ts(1.5), "model": "claude-opus-5"},
        root_e2,      # a fork/deep-copy of the root's row, in another file
        alpha_e3,
    ])
    # The same fork written in reverse order: the total may not depend on order.
    _write(tree.beta, [alpha_e3, root_e2, beta_e4])
    _write(tree.gamma, [divergent_e3, gamma_e5])
    _write(tree.advisor, [advisor_e6])
    _write(tree.review_advisor, [review_e7])
    return tree


class TreeTestCase(unittest.TestCase):
    """One fixture per test, read through the public entry point."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.fixture = write_fixture(self.base)
        self.tree = session_reader.read_session_tree(self.fixture.root)

    def tearDown(self):
        self._tmp.cleanup()


class SessionTreeTotals(TreeTestCase):
    """The exact single-count totals, and where every surprise is reported."""

    def test_the_reader_walks_the_root_and_every_child(self):
        self.assertEqual(self.tree.files, self.fixture.files)
        self.assertEqual(self.tree.root_session_id, SESSION_UUID)
        self.assertEqual(self.tree.omp_version, session_reader.OMP_VERSION)
        self.assertEqual(self.tree.turns, EXPECTED_TURNS)

    def test_totals_are_single_counted(self):
        totals = self.tree.totals()
        self.assertEqual(totals["turns"], EXPECTED_TURNS)
        self.assertEqual(totals["tokens"], EXPECTED_TOKENS)
        self.assertEqual(totals["cost"], EXPECTED_COST)
        self.assertEqual(totals["unpriced"], [])
        self.assertEqual(totals["unpriced_share"], 0.0)

    def test_the_fork_and_the_reversed_copy_collapse_onto_one_row(self):
        # ``e2`` is kept from the root and ``e3`` from ``agent-alpha`` — the
        # first file in canonical order — and the copies add nothing.
        kept = {leaf.entry_id: leaf for leaf in self.tree.leaves}
        self.assertEqual(sorted(kept), ["e2", "e3", "e4", "e5", "e6", "e7"])
        self.assertEqual(kept["e2"].file, str(self.fixture.root))
        self.assertEqual(kept["e3"].file, str(self.fixture.alpha))
        self.assertEqual(kept["e2"].cost["total"], ROOT_E2_COST["total"])
        self.assertEqual(kept["e3"].cost["total"], ALPHA_E3_COST["total"])

    def test_a_divergent_collision_is_quarantined_not_summed(self):
        self.assertEqual(len(self.tree.quarantined), 1)
        held = self.tree.quarantined[0].as_dict()
        self.assertEqual(held["reason"], session_reader.QUARANTINE_DIVERGENT)
        self.assertEqual(held["entry_id"], "e3")
        self.assertEqual(held["file"], str(self.fixture.gamma))
        self.assertEqual(held["kept_file"], str(self.fixture.alpha))
        # The 0.99 the divergent copy claims is nowhere in the rollup.
        self.assertEqual(self.tree.totals()["cost"]["total"], EXPECTED_COST["total"])
        self.assertEqual(self.tree.unknown,
                         ("1 divergent collision(s) quarantined (not summed)",
                          "unrecognised entry type(s): future_event"))

    def test_the_aggregated_tool_result_usage_is_never_summed(self):
        self.assertEqual(self.tree.ignored_tool_usage, 2)
        for leaf in self.tree.leaves:
            self.assertLess(leaf.tokens["input"], 9999)
        self.assertNotIn(TRAP_A_USAGE["cost"]["total"], self.tree.totals()["cost"].values())
        self.assertEqual(self.tree.totals()["tokens"]["input"], 1110)

    def test_a_non_usage_unknown_type_is_recorded_not_refused(self):
        self.assertEqual(self.tree.unknown_types, ("future_event",))

    def test_a_torn_tail_is_reported_not_counted(self):
        self.assertEqual(self.tree.malformed_lines, 1)
        self.assertEqual(self.tree.turns, EXPECTED_TURNS)

    def test_copies_share_the_canonical_invocation_id(self):
        expected = canonical_invocation_id(root_session_id=SESSION_UUID, entry_id="e2",
                                           session_timestamp=_ts(1))
        self.assertEqual(self.tree.leaves[0].invocation_id, expected)
        self.assertEqual(
            [leaf.invocation_id for leaf in self.tree.leaves
             if leaf.entry_id == "e2"], [expected])
        self.assertEqual(len({leaf.invocation_id for leaf in self.tree.leaves}),
                         EXPECTED_TURNS)

    def test_the_roles_distinguish_the_children_and_the_advisors(self):
        roles = {}
        for leaf in self.tree.leaves:
            roles.setdefault(leaf.role, []).append(leaf.entry_id)
        self.assertEqual(roles[session_reader.ROLE_ROOT], ["e2"])
        self.assertEqual(roles[session_reader.ROLE_SUBAGENT], ["e3", "e4", "e5"])
        self.assertEqual(roles[session_reader.ROLE_ADVISOR], ["e6", "e7"])

    def test_the_rollup_matches_the_lane_status_contract(self):
        document = self.tree.as_dict(leaves=True)
        self.assertEqual(document["sessionPath"], str(self.fixture.root))
        self.assertTrue(document["exists"])
        self.assertEqual(document["rootSessionId"], SESSION_UUID)
        self.assertEqual(document["files"], list(self.fixture.files))
        self.assertEqual(len(document["leaves"]), EXPECTED_TURNS)
        self.assertEqual(document["cost"]["total"], EXPECTED_COST["total"])

    def test_discovery_order_is_canonical_and_deterministic(self):
        root, children = session_reader.discover_session_files(self.fixture.root)
        self.assertEqual(root, self.fixture.root)
        self.assertEqual([path for path, _ in children],
                         [self.fixture.alpha, self.fixture.beta, self.fixture.gamma,
                          self.fixture.advisor, self.fixture.review_advisor])
        self.assertEqual([role for _, role in children],
                         [session_reader.ROLE_SUBAGENT] * 3
                         + [session_reader.ROLE_ADVISOR] * 2)


class UnpricedRows(unittest.TestCase):
    """``D5a``: a row the transcript does not price makes the amount unknown."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.fixture = write_fixture(self.base)
        self.unpriced = self.fixture.children / "agent-delta.jsonl"
        unpriced = _assistant("e8", minutes=8, input_tokens=1, output_tokens=1, cost={})
        del unpriced["message"]["usage"]["cost"]
        _write(self.unpriced, [unpriced])

    def tearDown(self):
        self._tmp.cleanup()

    def test_an_unpriced_row_makes_the_total_unknown_not_zero(self):
        tree = session_reader.read_session_tree(self.fixture.root)
        totals = tree.totals()
        self.assertEqual(tree.turns, EXPECTED_TURNS + 1)
        self.assertIsNone(totals["cost"]["total"])
        self.assertEqual(totals["cost"]["input"], EXPECTED_COST["input"])
        self.assertEqual(len(tree.unpriced), 1)
        self.assertIn("1 row(s) unpriced", tree.unknown)
        self.assertEqual(tree.unpriced_share, round(1 / 7, 6))

    def test_lane_spend_fails_closed_on_the_unpriced_row(self):
        spend = session_reader.lane_spend(self.fixture.sessions / PROJECT_DIR,
                                          now=SESSION_START + timedelta(minutes=30))
        self.assertFalse(spend.known)
        self.assertIsNone(spend.usd)
        self.assertEqual(spend.turns, EXPECTED_TURNS + 1)
        self.assertEqual(len(spend.unpriced), 1)
        self.assertTrue(spend.unknown)


class LaneSpendWindow(TreeTestCase):
    """The rolling window the breaker reads."""

    def test_the_window_sums_the_tree_once_and_reports_its_evidence(self):
        spend = session_reader.lane_spend(self.fixture.sessions / PROJECT_DIR,
                                          now=SESSION_START + timedelta(minutes=30))
        self.assertTrue(spend.known)
        self.assertEqual(spend.usd, EXPECTED_COST["total"])
        self.assertEqual(spend.turns, EXPECTED_TURNS)
        self.assertEqual(spend.unpriced_share, 0.0)
        self.assertEqual(spend.trees, (str(self.fixture.root),))
        self.assertEqual(spend.quarantined[0].entry_id, "e3")
        self.assertEqual(spend.as_dict()["rolling_1h_usd"], EXPECTED_COST["total"])

    def test_rows_outside_the_window_are_left_out(self):
        # A three-minute window ending five minutes in: ``e3``, ``e4`` and
        # ``e5`` are inside it, the earlier and the later rows are not.
        spend = session_reader.lane_spend(self.fixture.sessions / PROJECT_DIR,
                                          now=SESSION_START + timedelta(minutes=5),
                                          window_seconds=180)
        self.assertEqual(spend.turns, 3)
        self.assertEqual(spend.usd, 0.95)

    def test_a_lane_directory_that_does_not_exist_is_zero_turns(self):
        # Absence of the directory is a lane with no sessions yet, not a failed
        # read of one (``D5a``): it must not pause every fresh lane.
        spend = session_reader.lane_spend(self.base / "sessions" / "never-ran",
                                          now=SESSION_START)
        self.assertTrue(spend.known)
        self.assertEqual(spend.usd, 0.0)
        self.assertEqual(spend.turns, 0)
        self.assertEqual(spend.unknown, ())

    def test_a_root_file_that_cannot_be_read_is_unknown(self):
        broken = (self.fixture.sessions / PROJECT_DIR
                  / f"2026-12-27T10-00-00Z_{SESSION_UUID}.jsonl")
        _write(broken, [{"type": "nope", "id": "x", "usage": {"input": 1}}])
        spend = session_reader.lane_spend(self.fixture.sessions / PROJECT_DIR,
                                          now=SESSION_START + timedelta(minutes=30))
        # The readable tree is still summed, but the unreadable one makes the
        # window's amount unknown rather than quietly smaller (``D5a``).
        self.assertEqual(spend.turns, EXPECTED_TURNS)
        self.assertFalse(spend.known)
        self.assertIsNone(spend.usd)
        self.assertEqual(len(spend.trees), 2)
        self.assertIn("unknown OMP shape", " ".join(spend.unknown))


class MissingReaderPolicy(unittest.TestCase):
    """``D5a``: a missing reader is ``unknown`` and pauses, never ``$0.00``."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_missing_root_file_is_a_missing_reader(self):
        with self.assertRaises(session_reader.MissingReaderError):
            session_reader.read_session_tree(self.base / "gone.jsonl")

    def test_a_missing_sessions_root_is_a_missing_reader(self):
        with self.assertRaises(session_reader.MissingReaderError):
            session_reader.read_sessions(self.base / "no-sessions")

    def test_an_unreadable_child_fails_the_whole_tree_loudly(self):
        fixture = write_fixture(self.base)
        fixture.alpha.chmod(0o000)
        try:
            with self.assertRaises(session_reader.MissingReaderError):
                session_reader.read_session_tree(fixture.root)
        finally:
            fixture.alpha.chmod(0o600)

    def test_the_lane_rollup_reports_a_missing_session_as_unknown(self):
        from otto.runtime.lanes import parse_session_usage

        rollup = parse_session_usage(self.base / "gone.jsonl")
        self.assertFalse(rollup["exists"])
        self.assertIsNone(rollup["cost"]["total"])
        self.assertTrue(rollup["unknown"])
        self.assertNotEqual(rollup["cost"]["total"], 0.0)


class ShapeGuard(unittest.TestCase):
    """An entry the pinned OMP 17.4.0 shape does not describe is refused loudly."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.path = self.base / f"{SESSION_STEM}.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def _refuse(self, records) -> str:
        _write(self.path, records)
        with self.assertRaises(session_reader.SessionShapeError) as caught:
            session_reader.read_session_tree(self.path)
        message = str(caught.exception)
        self.assertIn(str(self.path), message)
        self.assertIn("OMP", message)
        return message

    def test_an_unknown_entry_type_carrying_usage_refuses(self):
        message = self._refuse([
            {"type": "new_fangled_event", "id": "x1", "timestamp": _ts(0),
             "usage": {"input": 1, "cost": {"total": 0.01}}}])
        self.assertIn("unknown OMP shape", message)
        self.assertIn("new_fangled_event", message)

    def test_an_unknown_entry_type_whose_message_is_an_assistant_refuses(self):
        self._refuse([
            {"type": "new_fangled_event", "id": "x1", "timestamp": _ts(0),
             "message": {"role": "assistant", "content": "hi"}}])

    def test_an_unknown_entry_type_carrying_tool_result_usage_refuses(self):
        self._refuse([
            {"type": "new_fangled_event", "id": "x1", "timestamp": _ts(0),
             "details": {"usage": TRAP_A_USAGE}}])

    def test_an_entry_without_a_usable_type_refuses(self):
        self._refuse([{"id": "x1", "timestamp": _ts(0)}])

    def test_a_non_object_entry_refuses(self):
        self._refuse(["[1, 2, 3]"])

    def test_a_message_without_a_message_object_refuses(self):
        self._refuse([{"type": "message", "id": "x1", "timestamp": _ts(0)}])

    def test_an_assistant_row_without_an_id_refuses(self):
        message = " ".join(self._refuse([
            {"type": "message", "timestamp": _ts(0),
             "message": {"role": "assistant", "usage": {"input": 1}}}]).split())
        self.assertIn("has no 'id'", message)

    def test_an_assistant_row_without_a_timestamp_refuses(self):
        message = " ".join(self._refuse([
            {"type": "message", "id": "x1",
             "message": {"role": "assistant", "usage": {"input": 1}}}]).split())
        self.assertIn("has no 'timestamp'", message)

    def test_a_message_usage_that_is_not_an_object_refuses(self):
        self._refuse([{"type": "message", "id": "x1", "timestamp": _ts(0),
                       "message": {"role": "assistant", "usage": "many"}}])

    def test_a_session_declaring_another_omp_version_refuses(self):
        message = self._refuse([
            {"type": "session_start", "id": "s0", "timestamp": _ts(0),
             "ompVersion": "16.0.0"},
            _assistant("e1", minutes=1, input_tokens=1, output_tokens=1,
                       cost={"input": 0.01, "total": 0.01})])
        self.assertIn("16.0.0", message)
        self.assertIn("refusing", message)

    def test_the_declared_pinned_version_is_accepted(self):
        _write(self.path, [
            {"type": "session_start", "id": "s0", "timestamp": _ts(0),
             "ompVersion": session_reader.OMP_VERSION},
            _assistant("e1", minutes=1, input_tokens=1, output_tokens=1,
                       cost={"input": 0.01, "total": 0.01})])
        tree = session_reader.read_session_tree(self.path)
        self.assertEqual(tree.turns, 1)
        self.assertEqual(tree.totals()["cost"]["total"], 0.01)

    def test_an_unsupported_pin_argument_refuses(self):
        _write(self.path, [{"type": "session_start", "id": "s0", "timestamp": _ts(0)}])
        with self.assertRaises(session_reader.SessionShapeError):
            session_reader.read_session_tree(self.path, omp_version="1.0.0")

    def test_the_refusal_names_the_offending_line(self):
        message = self._refuse([
            {"type": "session_start", "id": "s0", "timestamp": _ts(0)},
            {"type": "mystery", "id": "x1", "timestamp": _ts(0),
             "usage": {"input": 1}}])
        self.assertIn(f"{self.path}:2:", message)


class CanonicalIdentity(TreeTestCase):
    """One identity convention: ``otto.core.invocation_id``, re-exported."""

    def test_the_reader_uses_the_core_helper(self):
        from otto.core import invocation_id as core

        self.assertIs(session_reader.canonical_invocation_id, core.canonical_invocation_id)
        self.assertIs(schema.canonical_invocation_id, schema.canonical_invocation_id)

    def test_a_copy_in_another_file_keeps_one_identity(self):
        leaves = [leaf for leaf in self.tree.leaves if leaf.entry_id == "e2"]
        self.assertEqual(len(leaves), 1)
        self.assertEqual(leaves[0].file, str(self.fixture.root))
        self.assertEqual(leaves[0].invocation_id,
                         canonical_invocation_id(root_session_id=SESSION_UUID,
                                                 entry_id="e2",
                                                 session_timestamp=_ts(1)))


class IngestLocal(unittest.TestCase):
    """``otto accounting ingest-local``: one v2 leaf row per counted message."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.fixture = write_fixture(self.base)
        self.store = self.base / "accounting"

    def tearDown(self):
        self._tmp.cleanup()

    def _rows(self):
        text = (self.store / "usage.jsonl").read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]

    def test_ingest_appends_one_valid_v2_row_per_row_and_is_idempotent(self):
        first = session_reader.ingest_local(sessions_root=self.fixture.sessions,
                                            store=self.store)
        self.assertEqual((first["trees"], first["files"], first["leaves"]),
                         (1, len(self.fixture.files), EXPECTED_TURNS))
        self.assertEqual((first["created"], first["duplicate"]), (EXPECTED_TURNS, 0))
        self.assertEqual(first["basis"], session_reader.BASIS_OMP_WRITETIME)
        self.assertEqual(first["unpriced"], [])
        self.assertEqual(len(first["quarantined"]), 1)

        rows = self._rows()
        self.assertEqual(len(rows), EXPECTED_TURNS)
        for row in rows:
            self.assertEqual(schema.read_row(row)[0], schema.SCHEMA_V2)
            self.assertEqual(row["host_binding"], "local")
            self.assertEqual(row["run"], SESSION_UUID)
        self.assertEqual({row["role"] for row in rows},
                         {"root", "subagent", "advisor"})

        again = session_reader.ingest_local(sessions_root=self.fixture.sessions,
                                            store=self.store)
        self.assertEqual((again["created"], again["duplicate"]), (0, EXPECTED_TURNS))
        self.assertEqual(len(self._rows()), EXPECTED_TURNS)

    def test_the_ingested_rows_carry_the_reader_s_totals(self):
        session_reader.ingest_local(sessions_root=self.fixture.sessions, store=self.store)
        rows = self._rows()
        self.assertEqual(sum(row["tokens"]["input"] for row in rows),
                         EXPECTED_TOKENS["input"])
        self.assertEqual(sum(row["tokens"]["total"] for row in rows),
                         EXPECTED_TOKENS["total"])
        self.assertEqual({row["evidence"].split("#")[-1] for row in rows},
                         {"e2", "e3", "e4", "e5", "e6", "e7"})

    def test_a_missing_sessions_root_refuses(self):
        with self.assertRaises(session_reader.MissingReaderError):
            session_reader.ingest_local(sessions_root=self.base / "nope", store=self.store)
        self.assertFalse(self.store.exists())


class AccountingCli(TreeTestCase):
    """The stdlib/CLI boundary: ``otto accounting``, both verbs."""

    def _run(self, argv) -> tuple[int, str, str]:
        args = _parser().parse_args(argv)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = session_reader.run_command(args)
        return code, out.getvalue(), err.getvalue()

    def test_session_usage_prints_the_exact_tree_rollup(self):
        code, out, err = self._run(["accounting", "session-usage", str(self.fixture.root)])
        self.assertEqual((code, err), (0, ""))
        self.assertIn(f"{EXPECTED_TURNS} turn(s)", out)
        self.assertIn(f"{EXPECTED_TOKENS['total']} token(s)", out)
        self.assertIn(f"${EXPECTED_COST['total']:.4f}", out)
        self.assertIn(f"({len(self.fixture.files)} file(s))", out)
        self.assertIn("divergent collision(s) quarantined", out)
        self.assertNotIn("unpriced", out)

    def test_session_usage_json_is_the_lane_status_shape(self):
        code, out, _ = self._run(["accounting", "session-usage", str(self.fixture.root),
                                  "--json"])
        document = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(document["cost"]["total"], EXPECTED_COST["total"])
        self.assertEqual(document["tokens"], EXPECTED_TOKENS)
        self.assertEqual(len(document["leaves"]), EXPECTED_TURNS)

    def test_session_usage_refuses_a_missing_session_loudly(self):
        code, out, err = self._run(["accounting", "session-usage",
                                    str(self.base / "gone.jsonl")])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("does not exist", err)

    def test_session_usage_refuses_an_unknown_shape_loudly(self):
        broken = self.base / "broken.jsonl"
        _write(broken, [{"type": "brand_new", "id": "x1", "timestamp": _ts(0),
                         "usage": {"input": 1}}])
        code, _, err = self._run(["accounting", "session-usage", str(broken)])
        self.assertEqual(code, 1)
        self.assertIn("unknown OMP shape", err)

    def test_ingest_local_runs_and_reports_the_store(self):
        store = self.base / "store"
        code, out, err = self._run(["accounting", "ingest-local",
                                    "--sessions", str(self.fixture.sessions),
                                    "--store", str(store)])
        self.assertEqual((code, err), (0, ""))
        self.assertIn(f"{EXPECTED_TURNS} leaf row(s) from 1 session tree(s)", out)
        self.assertIn(str(store / "usage.jsonl"), out)

    def test_ingest_local_refuses_a_missing_sessions_root_loudly(self):
        code, _, err = self._run(["accounting", "ingest-local",
                                 "--sessions", str(self.base / "nope"),
                                 "--store", str(self.base / "store")])
        self.assertEqual(code, 1)
        self.assertIn("does not exist", err)


if __name__ == "__main__":
    unittest.main()
