"""PK-24: live review inputs and the release holds they enforce.

Two halves.  The first is the *pure* comparison
(:mod:`otto.adaptations`): a binding change, a masked target at an unchanged
template version, a sibling pack's pin and a nested ratchet base each re-open
exactly the reviews that recorded them, and a pass with no tracked shard is a
named integrity failure rather than an empty diff.

The second is the *consumer path*: ``otto.pack_cli`` re-reads every recorded
input against the trusted tree (never echoing the shard), and ``freeze`` and
``publish`` each check the released selection's active and retiring work against
that reviewed set, so an omitted pack state or a provider reporting success can
never read as a release that ships clean.
"""

from pathlib import Path
import io
import tempfile
import types
import unittest

from otto import adaptations as A
from otto import config, pack_cli
from otto.config import load_workspace
from otto.pack_manifest import file_digest, load_pack, pack_digest
from otto.packs.delivery import release_train as R
from otto.packs.delivery.release_graph import dumps as graph_dumps
from tests.test_release_train import OWNER, TrainTestCase


def binding_input(binding: str, digest: str) -> A.Input:
    return A.Input(f"binding:{binding}", digest)


class LiveReviewInputTests(unittest.TestCase):
    """One moved input re-opens exactly its own review, and nothing else."""

    def workspace(self, **kwargs) -> A.Workspace:
        settings = dict(revisions={"one": "v1", "two": "s1"},
                        selected=frozenset({"one", "two"}))
        settings.update(kwargs)
        return A.Workspace(**settings)

    def test_a_binding_change_reopens_only_the_review_that_recorded_it(self):
        moved = A.Pass("one", "bind", state="applied",
                       inputs=(binding_input("answer", "d1"),
                               binding_input("drivers", "d2")))
        settled = A.Pass("one", "other", state="applied",
                         inputs=(binding_input("answer", "d2"),
                                 binding_input("drivers", "d2"),
                                 A.Input("pack:one", "v1")))
        workspace = self.workspace(declarations={"answer": "d2", "drivers": "d2"})
        self.assertEqual([row.ref for row in A.reopened_reviews([moved, settled], workspace)],
                         ["one/bind"])
        self.assertEqual(A.reviewed_set([moved, settled], workspace), ("one/other",))
        # Unchanged inputs make no work: the same comparison, one digest earlier.
        quiet = A.Pass("one", "bind", state="applied",
                       inputs=(binding_input("answer", "d1"),
                               binding_input("drivers", "d2")))
        self.assertEqual(A.reviewed_set([quiet], self.workspace(
            declarations={"answer": "d1", "drivers": "d2"})), ("one/bind",))
        self.assertEqual(A.reopened_reviews([quiet], self.workspace(
            declarations={"answer": "d1", "drivers": "d2"})), ())

    def test_a_masked_target_moves_at_an_unchanged_template_version(self):
        pass_ = A.Pass("one", "mask", state="applied",
                       inputs=(A.Input("target:docs/costs.md", "aaa"),))
        # The pin (the template version) is untouched; only the bytes moved.
        drifted = self.workspace(targets={"docs/costs.md": "bbb"})
        row, = A.reopened_reviews([pass_], drifted)
        self.assertEqual(row.triggers, ("drift",))
        self.assertEqual(row.changed, ("target:docs/costs.md",))
        self.assertEqual(A.reviewed_set([pass_], self.workspace()), ())
        self.assertEqual(A.reviewed_set([pass_], self.workspace(targets={"docs/costs.md": "aaa"})),
                         ("one/mask",))

    def test_a_sibling_pin_moves_only_its_own_reviews(self):
        mine = A.Pass("one", "mine", state="applied",
                      inputs=(A.Input("pack:one", "v1"),))
        sibling = A.Pass("two", "theirs", state="applied",
                         inputs=(A.Input("pack:two", "s1"),))
        workspace = self.workspace(revisions={"one": "v1", "two": "s2"})
        rows = A.reopened_reviews([mine, sibling], workspace)
        self.assertEqual([row.ref for row in rows], ["two/theirs"])
        self.assertEqual(rows[0].triggers, ("update",))
        self.assertEqual(A.reviewed_set([mine, sibling], workspace), ("one/mine",))

    def test_a_nested_ratchet_base_is_its_own_input_class(self):
        nested = A.Pass("one", "nested", state="applied",
                        inputs=(A.Input("base:one", "v1"),))
        stacked = A.Pass("two", "stacked", state="applied",
                         inputs=(A.Input("pack:one", "v1"),))
        workspace = self.workspace(base="one", revisions={"one": "v2", "two": "s1"})
        rows = {row.ref: row for row in A.reopened_reviews([nested, stacked], workspace)}
        self.assertEqual(rows["one/nested"].triggers, ("base",))
        self.assertEqual(rows["two/stacked"].triggers, ("update",))

    def test_missing_history_is_a_named_failure_not_an_empty_diff(self):
        pass_ = A.Pass("one", "gone", state="applied",
                       inputs=(A.Input("pack:one", "v1"),))
        row = A.review_inputs(pass_, self.workspace(), history=False)
        self.assertEqual(row.triggers, ("missing-history",))
        self.assertFalse(row.current)
        self.assertEqual(A.reviewed_set([pass_], self.workspace(), history=False), ())
        self.assertEqual([r.ref for r in A.reopened_reviews([pass_], self.workspace(),
                                                            history=False)], ["one/gone"])

    def test_an_absent_input_is_named_rather_than_read_as_agreement(self):
        pass_ = A.Pass("one", "vanished", state="applied",
                       inputs=(A.Input("target:docs/gone.md", "aaa"),))
        row = A.review_inputs(pass_, self.workspace())
        self.assertEqual(row.absent, ("target:docs/gone.md",))
        self.assertEqual(row.changed, ("target:docs/gone.md",))
        self.assertFalse(row.current)


class ConsumerReviewInputTests(unittest.TestCase):
    """``otto packs status`` reads the live inputs out of the trusted tree."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def pack(self, pack_id: str, *, proof: str = "check") -> None:
        directory = self.root / ".otto" / "packs" / pack_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "pack.toml").write_text(
            f'version = 1\nid = "{pack_id}"\nname = "{pack_id}"\napplies_to = "*"\n'
            '\n[[bindings]]\nid = "answer"\ninstructions = "adapt/answer.md"\n'
            'schema = "schemas/answer.json"\nproof = "check"\n'
            '\n[[bindings]]\nid = "drivers"\ninstructions = "adapt/drivers.md"\n'
            'schema = "schemas/drivers.json"\n'
            f'proof = "{proof}"\n', encoding="utf-8")

    def workspace(self) -> None:
        (self.root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
            '\n[[packs]]\nid = "one"\norigin = "local"\npath = ".otto/packs/one"\n'
            'select = ["software"]\n'
            '\n[[packs]]\nid = "two"\norigin = "local"\npath = ".otto/packs/two"\n'
            'select = ["software"]\n', encoding="utf-8")
        self.pack("one")
        self.pack("two")
        (self.root / "docs.md").write_text("# docs\n", encoding="utf-8")

    def entry(self, pack_id: str):
        return next(item for item in self.selection() if item.id == pack_id)

    def selection(self):
        return load_workspace(self.root).config.packs

    def revision(self, pack_id: str) -> str:
        return pack_digest(self.root / ".otto" / "packs" / pack_id)

    def declarations(self, pack_id: str) -> list:
        """Every declared binding, at the digest the trusted tree reads now."""
        manifest = load_pack(self.root / ".otto" / "packs" / pack_id)
        return [binding_input(declaration.id, A.declaration_digest(declaration))
                for declaration in manifest.bindings]

    def bump(self, pack_id: str) -> None:
        """Move a pack's bytes without touching its declared bindings."""
        (self.root / ".otto" / "packs" / pack_id / "extra.md").write_text(
            "# extra\n", encoding="utf-8")

    def shard(self, pack_id: str, semantic: str, inputs) -> None:
        A.write_shard(self.root, A.Shard(
            pack=pack_id, semantic=semantic, state="applied",
            prior_revision="p" * 40, prior_digest="d" * 64, target_revision="t" * 40,
            approval="owner:issue#1",
            bindings=(A.BindingInputs("answer", tuple(inputs)),)))

    def rows(self, pack_id: str):
        return pack_cli._live_review_inputs(self.root, self.entry(pack_id),
                                           self.selection(), config)

    def test_a_live_binding_change_reopens_only_the_affected_packs_reviews(self):
        self.workspace()
        self.shard("one", "bind", [*self.declarations("one"),
                                   A.Input("pack:one", self.revision("one"))])
        self.shard("two", "bind", [*self.declarations("two"),
                                   A.Input("pack:two", self.revision("two"))])
        self.assertEqual(pack_cli.reviewed_packs(self.root, self.selection(), config),
                         ("one", "two"))
        # Change one pack's declared binding, and only that pack's review moves.
        self.pack("one", proof="reconciles-to-source")
        moved = {row.ref: row for row in self.rows("one")}
        # The declared binding moved (the pack's bytes moved with it, so its own
        # pin re-opens too); the other pack's review is untouched.
        self.assertIn("binding", moved["one/bind"].triggers)
        self.assertTrue(all(row.current for row in self.rows("two")))

    def test_a_masked_target_moves_even_at_the_same_template_version(self):
        self.workspace()
        revision = self.revision("one")
        self.shard("one", "mask", [A.Input("target:docs.md",
                                           file_digest(self.root / "docs.md")),
                                   *self.declarations("one")])
        self.assertEqual([row.ref for row in self.rows("one") if not row.current], [])
        (self.root / "docs.md").write_text("# masked\n", encoding="utf-8")
        row, = self.rows("one")
        self.assertEqual(row.triggers, ("drift",))
        # The pack's own bytes never moved, so its pin is not what re-opened it.
        self.assertEqual(self.revision("one"), revision)

    def test_a_sibling_pin_leaves_the_other_packs_reviews_current(self):
        self.workspace()
        self.shard("one", "mine", [*self.declarations("one"),
                                   A.Input("pack:one", self.revision("one"))])
        self.shard("two", "theirs", [*self.declarations("two"),
                                     A.Input("pack:two", "stale")])
        self.assertEqual([row.ref for row in self.rows("one") if not row.current], [])
        self.assertEqual([row.ref for row in self.rows("two") if not row.current],
                         ["two/theirs"])
        self.assertEqual(pack_cli.reviewed_packs(self.root, self.selection(), config),
                         ("one",))
        # Moving the sibling's bytes moves only its own review, never the first.
        self.bump("two")
        self.assertEqual([row.ref for row in self.rows("one") if not row.current], [])
        self.assertEqual([row.ref for row in self.rows("two") if not row.current],
                         ["two/theirs"])

    def test_a_nested_ratchet_base_is_read_from_the_tree(self):
        self.workspace()
        self.shard("one", "nested", [A.Input("base:one", self.revision("one")),
                                     *self.declarations("one")])
        self.assertEqual([row.ref for row in self.rows("one") if not row.current], [])
        self.bump("one")
        row, = self.rows("one")
        self.assertEqual(row.triggers, ("base",))

    def test_reviewed_packs_names_exactly_the_packs_with_live_reviews(self):
        self.workspace()
        # No tracked shard is no review at all: the pack is simply absent, never
        # read as reviewed -- a reviewless pack fails closed.
        self.assertEqual(pack_cli.reviewed_packs(self.root, self.selection(), config),
                         ())
        self.assertEqual(self.rows("one"), [])
        # A pack with a current review is named; the still-reviewless sibling
        # stays absent, and only the reviewed pack is ever released against.
        self.shard("one", "bind", [*self.declarations("one"),
                                   A.Input("pack:one", self.revision("one"))])
        self.assertEqual(pack_cli.reviewed_packs(self.root, self.selection(), config),
                         ("one",))

    def test_status_reports_the_live_review_inputs(self):
        self.workspace()
        self.shard("one", "bind", [binding_input("answer", "stale"),
                                   binding_input("drivers", "stale"),
                                   A.Input("pack:one", self.revision("one"))])
        out = io.StringIO()
        with unittest.mock.patch("sys.stdout", out):
            code = pack_cli._queue_status(
                self.root, types.SimpleNamespace(json=False, now=None,
                                                 lease_store=None), config)
        printed = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("live review inputs (reopened reviews owe a fresh sign-off):",
                      printed)
        self.assertIn("one/bind: reopened: binding", printed)


class ReleaseHoldTests(TrainTestCase):
    """``freeze`` and ``publish`` each check active and retiring work."""

    def test_a_pack_outside_the_reviewed_set_is_refused_by_name(self):
        problems = R.packs_adapted_gate({}, {}, packs=[R.PackState("one")], reviewed=())
        self.assertEqual(problems,
                         ["one: is not in the reviewed set -- its live review "
                          "inputs are stale or absent"])
        self.assertEqual(R.packs_adapted_gate({}, {}, packs=[R.PackState("one")],
                                              reviewed=("one",)), [])

    def test_omitted_pack_state_is_refused_rather_than_passing_vacuously(self):
        problems = R.packs_adapted_gate({}, {}, packs=(), reviewed=("one",))
        self.assertEqual(problems,
                         ["one: is in the reviewed set but supplies no pack state; "
                          "the release cannot prove its active or retiring work"])
        # A gate over no packs and no reviewed set still passes: a train that
        # covers nothing has nothing to adapt.
        self.assertEqual(R.packs_adapted_gate({}, {}, packs=(), reviewed=()), [])

    def test_a_state_that_is_itself_reviewless_is_refused(self):
        state = R.PackState("one", reviewed=False)
        self.assertEqual(R.packs_adapted_gate({}, {}, packs=[state], reviewed=("one",)),
                         ["one: has no current independent review of its live inputs"])

    def test_a_missing_reviewed_set_is_refused_by_name_not_read_as_agreement(self):
        # ``reviewed=None`` is what every caller starts from.  It refuses each
        # covered pack by name rather than reading the absence as agreement.
        unsigned = ("one: no reviewed set was supplied; a release that covers "
                    "packs must say which of them an independent review has signed")
        self.assertEqual(R.packs_adapted_gate({}, {}, packs=[R.PackState("one")]),
                         [unsigned])
        self.assertEqual(
            R.packs_adapted_gate({}, {}, packs=[R.PackState("one")], reviewed=None),
            [unsigned])
        # A state that records no review of its own is refused without a set too.
        self.assertEqual(
            R.packs_adapted_gate({}, {}, packs=[R.PackState("one", reviewed=False)]),
            ["one: has no current independent review of its live inputs"])
        # A gate over no packs still passes: a train that covers nothing adapts
        # nothing.
        self.assertEqual(R.packs_adapted_gate({}, {}, packs=()), [])

    def test_freeze_refuses_a_covered_pack_with_no_reviewed_set(self):
        # The refusal the docstring promised: an omitted reviewed set can never
        # read as a clean release, because ``freeze`` refuses it by name.
        graph, _ = self.graph()
        with self.assertRaises(R.InvalidTrainError) as refused:
            R.freeze("release-2", graph_dumps(graph), steps=self.steps(), owner=OWNER,
                     gates=(R.GRAPH_GATE,), packs=[R.PackState("one")])
        self.assertIn("packs-adapted", str(refused.exception))
        self.assertIn("one: no reviewed set was supplied", str(refused.exception))

    def test_a_retiring_pack_is_held_against_the_reviewed_set_too(self):
        state = R.PackState("one", state=R.RETIRING, reviewed=True)
        problems = R.packs_adapted_gate({}, {}, packs=[state], reviewed=("one",))
        self.assertEqual(len(problems), 1)
        self.assertIn("PK-4b-semantic", problems[0])

    def test_freeze_refuses_a_stale_review(self):
        graph, _ = self.graph()
        with self.assertRaises(R.InvalidTrainError) as refused:
            R.freeze("release-2", graph_dumps(graph), steps=self.steps(), owner=OWNER,
                     gates=(R.GRAPH_GATE,), packs=[R.PackState("one")], reviewed=())
        self.assertIn("packs-adapted", str(refused.exception))
        self.assertIn("one: is not in the reviewed set", str(refused.exception))

    def test_publish_checks_the_reviewed_set_independently_of_freeze(self):
        graph, _ = self.graph()
        manifest = R.freeze("release-2", graph_dumps(graph), steps=self.steps(),
                            owner=OWNER, gates=(R.GRAPH_GATE,),
                            packs=[R.PackState("one")], reviewed=("one",))
        # A provider reporting success does not drop the pack gate, and a stale
        # reviewed set refuses publication even though freeze already accepted it.
        published = R.publish(
            R.dumps(manifest), graph_text=graph_dumps(graph),
            gates={R.GRAPH_GATE: lambda m, g: []}, approval=self.approval(manifest),
            done=self.everything_done(), packs=[R.PackState("one")], reviewed=())
        self.assertFalse(published["published"])
        self.assertIn("packs-adapted: one: is not in the reviewed set -- its "
                      "live review inputs are stale or absent", published["problems"])
        # And the same train publishes once its reviewed set is current again.
        approved = R.publish(
            R.dumps(manifest), graph_text=graph_dumps(graph),
            gates={R.GRAPH_GATE: lambda m, g: []}, approval=self.approval(manifest),
            done=self.everything_done(), packs=[R.PackState("one")], reviewed=("one",))
        self.assertTrue(approved["published"], approved["problems"])
