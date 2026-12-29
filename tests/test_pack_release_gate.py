"""PK-9b: the ``packs-adapted`` release gate, the ``gates=`` override and the
delivery ``Milestone`` rows.

The join is proved two ways.  The gate itself is exercised over explicit
:class:`otto.packs.delivery.release_train.PackState` values, so every refusal is pinned to the
pack it names; and :func:`otto.packs.delivery.release_train.pack_states` is exercised over a
real disposable workspace carrying tracked provenance shards and a declared tool,
with the application layer's own readers injected (the module's stratum may not
import ``application``: §2), so the due verdict is the one due queue
(``otto/pack_cli.py`` over ``otto/adaptations.py``), the retiring verdict is the
one pass state machine and the trust verdict is the one trust step
(``otto/tool_runner.py``) -- no second queue, scheduler or trust model.
"""

from pathlib import Path
import tempfile
import time
import unittest

from otto import adaptations as A
from otto import config, pack_cli, templates, tool_runner, wake
from otto.packs.delivery import release_train as R
from otto.config import load_workspace
from otto.packs.delivery.delivery_guards import MILESTONES, _qualification_policy
from otto.pack_manifest import load_pack, pack_digest
from otto.packs.delivery.release_graph import dumps as graph_dumps
from otto.packs.delivery.release_train import CORE_GATES, DEFAULT_GATES, GRAPH_GATE, MILESTONE_HEADERS, PACK_GATE, RETIRING, SCOPE_GATE, InvalidTrainError, PackState, adapted_packs, insert_milestones, milestone_rows, pack_states, packs_adapted_gate, publish
from tests.test_release_train import OWNER, TrainTestCase

RELEASE_RECORD = templates.PACKAGE_ROOT / "templates" / "delivery" / "release.md"


class MilestoneJoinTests(unittest.TestCase):
    """The delivery ``Milestone`` table lists exactly the adapted packs."""

    def rows(self, packs):
        """The release bar: its two required claims, then one per adapted pack."""
        return [("release-ready", "candidate-build", "manager-one", "pass"),
                ("release-ready", "installed-package", "manager-one", "pass"),
                *milestone_rows(packs, milestone="release-ready", receiver="release-lead")]

    def test_the_milestone_header_is_the_one_the_qualification_reader_spells(self):
        # One bar, two spellings: ``templates/delivery/release.md`` authors
        # ``Milestone``; the packaged preflight authors ``Gate``. Pinning them
        # here means the generated record can never drift from the reader.
        self.assertEqual(MILESTONE_HEADERS, MILESTONES)

    def test_the_release_qualification_table_names_exactly_the_adapted_packs(self):
        packs = [PackState("alpha"), PackState("beta", due=("fact",)),
                 PackState("gamma")]
        updated = insert_milestones(RELEASE_RECORD.read_text(encoding="utf-8"),
                                    self.rows(packs))
        claims = _qualification_policy(updated)["release-ready"]
        self.assertEqual(sorted(claims), ["alpha", "candidate-build", "gamma",
                                          "installed-package"])
        self.assertNotIn("beta", claims)
        self.assertEqual({receiver for receiver, _ in claims.values()},
                         {"manager-one", "release-lead"})

    def test_a_refused_pack_is_never_named_adapted(self):
        packs = [PackState("alpha"), PackState("beta", state=RETIRING, semantic=True)]
        self.assertEqual(adapted_packs(packs), ("alpha",))
        self.assertEqual([row[1] for row in
                          milestone_rows(packs, milestone="release-ready",
                                         receiver="release-lead")],
                         ["alpha"])

    def test_insertion_is_mechanical_idempotent_and_keeps_one_table(self):
        record = RELEASE_RECORD.read_text(encoding="utf-8")
        rows = self.rows([PackState("alpha"), PackState("gamma")])
        once = insert_milestones(record, rows)
        self.assertEqual(insert_milestones(once, rows), once)
        self.assertEqual(once.count("| Milestone | Claim | Receiver | Requirement |"), 1)
        # A pack added later lands beside the existing claims, in claim order,
        # never duplicating or reordering the rows already authored.
        again = insert_milestones(once, self.rows([PackState("alpha"), PackState("beta"),
                                                   PackState("gamma")]))
        self.assertEqual([row.split("|")[2].strip()
                          for row in again.splitlines() if row.startswith("| release-ready")],
                         ["alpha", "beta", "candidate-build", "gamma",
                          "installed-package"])

    def test_a_record_without_exactly_one_milestone_table_is_refused(self):
        record = RELEASE_RECORD.read_text(encoding="utf-8")
        self.assertIn("| Milestone | Claim | Receiver | Requirement |", record)
        with self.assertRaisesRegex(InvalidTrainError, "expected one 'Milestone' table"):
            insert_milestones("## Nothing here\n", [])
        with self.assertRaisesRegex(InvalidTrainError, "found 2"):
            insert_milestones(record + "\n" + record, [])


class PackGateTests(TrainTestCase):
    """The gate refuses by name, and the ``gates=`` override can never drop a core gate."""

    def test_each_outstanding_state_refuses_and_names_the_pack(self):
        for state, message in (
            (PackState("demo", due=("update",)), "demo: is due (update)"),
            (PackState("demo", held=True), "demo: is held by a live runtime lease"),
            (PackState("demo", state=RETIRING, semantic=True),
             "demo: is retiring and still owes Semantic adaptation; a pack whose "
             "spans are not unwound is refused until PK-4b-semantic exists"),
            (PackState("demo", trusted=False),
             "demo: its declared tool is not trusted "
             "(no ref-only .otto/trust.toml grant)"),
        ):
            problems = packs_adapted_gate({}, {}, packs=[state],
                                          reviewed=(state.pack,))
            self.assertEqual(problems, [message])

    def test_a_semantic_pack_is_refused_rather_than_silently_passed(self):
        # PK-4b-semantic is not shipped, so a retiring pack whose spans are not
        # unwound is refused by name -- never cleared.
        problems = packs_adapted_gate({}, {}, packs=[PackState("demo", semantic=True)],
                                      reviewed=("demo",))
        self.assertEqual(len(problems), 1)
        self.assertIn("PK-4b-semantic", problems[0])
        self.assertIn("demo", problems[0])

    def test_an_adapted_pack_clears_the_gate(self):
        self.assertEqual(packs_adapted_gate({}, {}, packs=[PackState("demo")],
                                            reviewed=("demo",)), [])
        self.assertEqual(adapted_packs([PackState("demo")]), ("demo",))

    def test_a_plain_mapping_is_accepted_like_the_dataclass(self):
        self.assertEqual(packs_adapted_gate({}, {}, packs=[{"pack": "demo"}],
                                            reviewed=("demo",)),
                         packs_adapted_gate({}, {}, packs=[PackState("demo")],
                                            reviewed=("demo",)))

    def test_a_core_only_train_publishes_with_no_default_provider(self):
        # MR-4: the core gates are built here, so a train that declares only
        # them resolves and publishes with no `otto.packs.delivery.landing_scope` /
        # `otto.packs.delivery.consumer_contract` provider installed at all.
        graph, _ = self.graph()
        text = graph_dumps(graph)
        manifest = self.frozen(graph=graph, gates=CORE_GATES,
                               packs=[PackState("demo")], reviewed=("demo",))[0]
        self.assertEqual(manifest["gates"], [GRAPH_GATE, PACK_GATE])
        result = publish(R.dumps(manifest), graph_text=text,
                         approval=self.approval(manifest),
                         done=self.everything_done(),
                         packs=[PackState("demo")], reviewed=("demo",))
        self.assertTrue(result["published"], result["problems"])
        self.assertEqual([gate["name"] for gate in result["gates"]],
                         [GRAPH_GATE, PACK_GATE, "owner-approval"])

    def test_publish_refuses_a_due_pack_and_the_override_replaces_the_provider(self):
        graph, _ = self.graph()
        text = graph_dumps(graph)
        manifest = self.frozen(graph=graph, gates=CORE_GATES,
                               packs=[PackState("demo")], reviewed=("demo",))[0]
        due = [PackState("demo", due=("base",))]
        refused = publish(R.dumps(manifest), graph_text=text,
                          approval=self.approval(manifest),
                          done=self.everything_done(), packs=due,
                          reviewed=("demo",))
        self.assertFalse(refused["published"])
        self.assertIn(f"{PACK_GATE}: demo: is due (base)", refused["problems"])
        # The `gates=` override may replace the pack gate's provider ...
        overridden = publish(R.dumps(manifest), graph_text=text,
                             gates={PACK_GATE: lambda manifest, graph: []},
                             approval=self.approval(manifest),
                             done=self.everything_done(), packs=due,
                             reviewed=("demo",))
        self.assertTrue(overridden["published"], overridden["problems"])
        # ... but it can never drop a declared gate: the graph gate still ran.
        self.assertEqual([gate["name"] for gate in overridden["gates"]],
                         [GRAPH_GATE, PACK_GATE, "owner-approval"])

    def test_the_core_gates_cannot_be_dropped_by_the_gates_argument(self):
        graph, _ = self.graph()
        text = graph_dumps(graph)
        # A caller naming only a provider gate still carries both core gates,
        # and the pack gate covers the released selection.
        manifest = R.freeze("release-2", text, steps=self.steps(), owner=OWNER,
                            gates=(SCOPE_GATE,), packs=[PackState("demo")],
                            reviewed=("demo",))
        self.assertEqual(manifest["gates"], [SCOPE_GATE, GRAPH_GATE, PACK_GATE])
        self.assertTrue(set(CORE_GATES) <= set(manifest["gates"]))
        # Naming *only* the pack gate still retains the graph gate, and vice versa.
        for declared in ((PACK_GATE,), (GRAPH_GATE,)):
            with self.subTest(declared=declared):
                kept = R.freeze("release-2", text, steps=self.steps(), owner=OWNER,
                                gates=declared, packs=[PackState("demo")],
                                reviewed=("demo",))
                self.assertTrue(set(CORE_GATES) <= set(kept["gates"]))
                self.assertEqual(kept["gates"], list(declared) + [
                    gate for gate in CORE_GATES if gate not in declared])


class PackStateReaderTests(unittest.TestCase):
    """``pack_states`` reads the one state machine, lease model and (injected) trust step.

    ``pack_states`` may not import the ``application`` stratum (§2: ``otto`` packs
    never reach ``application``), so the due queue and the trust step are supplied
    here exactly as a production caller must: the real
    :func:`otto.pack_cli._raised_obligations` and the real trust step over the
    pack's declared tools, so the verdicts feeding the gate are the shipped ones.
    """

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def workspace(self, tool: bool = False) -> None:
        contributes = ('[[contributes.tools]]\nid = "scan"\noperations = ["run"]\n'
                       if tool else "")
        (self.root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
            '[[packs]]\nid = "one"\norigin = "local"\n'
            'path = ".otto/packs/one"\nselect = ["software"]\n',
            encoding="utf-8")
        pack = self.root / ".otto" / "packs" / "one"
        pack.mkdir(parents=True)
        (pack / "pack.toml").write_text(
            'version = 1\nid = "one"\nname = "one"\napplies_to = "*"\nbindings = []\n'
            + contributes, encoding="utf-8")
        (pack / "notes.md").write_text("# one\n", encoding="utf-8")

    def selection(self):
        return load_workspace(self.root).config.packs

    def trust(self, entry) -> bool:
        """The application layer's own verdict: ``otto packs``' trust step, verbatim."""
        directory = pack_cli._pack_bytes_root(self.root, entry, config)
        manifest = load_pack(directory)
        tools = [{"pack": entry.id, "tool": declaration.id,
                  "operations": list(declaration.operations),
                  "sha256": pack_digest(directory)}
                 for declaration in tool_runner.declared_tools(
                     manifest.contributes, pack=entry.id)]
        return pack_cli._trust_step(self.root, tools)["granted"]

    def states(self) -> tuple:
        selection = self.selection()
        return pack_states(self.root, selection,
                           raised=pack_cli._raised_obligations(self.root, selection, config),
                           trust=self.trust)

    def shard(self, semantic: str, *, state: str, revision: str) -> None:
        A.write_shard(self.root, A.Shard(
            pack="one", semantic=semantic, state=state, prior_revision="p" * 40,
            prior_digest="d" * 64, target_revision="t" * 40, approval="owner:issue#1",
            bindings=(A.BindingInputs("answer", (A.Input("pack:one", revision),)),)))

    def test_a_workspace_with_no_selected_pack_yields_no_state(self):
        self.workspace()
        self.assertEqual(pack_states(self.root, (), raised=(), trust=lambda entry: True), ())

    def test_a_moved_pack_revision_is_due_and_a_settled_one_is_adapted(self):
        self.workspace()
        self.shard("adapt-one", state="applied", revision="moved")
        moved = self.states()
        self.assertEqual([state.due for state in moved], [("update",)])
        self.assertEqual(packs_adapted_gate({}, {}, packs=moved, reviewed=("one",)),
                         ["one: is due (update)"])
        pack = self.root / ".otto" / "packs" / "one"
        self.shard("adapt-one", state="applied", revision=pack_digest(pack))
        settled = self.states()
        self.assertEqual(settled[0].due, ())
        self.assertEqual(adapted_packs(settled), ("one",))

    def test_a_retiring_pass_is_refused_by_the_state_machine(self):
        self.workspace()
        pack = self.root / ".otto" / "packs" / "one"
        self.shard("adapt-one", state=RETIRING, revision=pack_digest(pack))
        state = self.states()[0]
        self.assertEqual((state.state, state.semantic, state.due), (RETIRING, True, ()))
        problems = packs_adapted_gate({}, {}, packs=[state], reviewed=("one",))
        self.assertEqual(len(problems), 1)
        self.assertIn("PK-4b-semantic", problems[0])

    def test_a_declared_tool_without_a_grant_is_untrusted(self):
        self.workspace(tool=True)
        state = self.states()[0]
        self.assertFalse(state.trusted)
        self.assertEqual(packs_adapted_gate({}, {}, packs=[state], reviewed=("one",)),
                         ["one: its declared tool is not trusted "
                          "(no ref-only .otto/trust.toml grant)"])

    def test_a_remove_row_is_not_a_release_wait(self):
        # A retiring pass's own trigger is not one a release waits on: only the
        # remaining due-matrix rows make a state due (``RELEASE_TRIGGERS``).
        self.workspace()
        raised = [A.QueueItem(pack="one", semantic="adapt-one", role="manager",
                              causes=("remove", "update"))]
        state = pack_states(self.root, self.selection(), raised=raised,
                            trust=lambda entry: True)[0]
        self.assertEqual(state.due, ("update",))

    def test_a_pass_whose_owner_holds_a_live_lease_is_held(self):
        self.workspace()
        store = self.root / "leases.json"
        wake.LeaseStore(store).acquire(role="manager", session="session-1",
                                       account="acct-1", wake_id="wake-1",
                                       now=time.time())
        raised = [A.QueueItem(pack="one", semantic="adapt-one", role="manager")]
        held = pack_states(self.root, self.selection(), raised=raised,
                           trust=lambda entry: True, lease_store=store)[0]
        self.assertTrue(held.held)
        self.assertEqual(packs_adapted_gate({}, {}, packs=[held], reviewed=("one",)),
                         ["one: is held by a live runtime lease"])
        # No store reads no hold, and invents none.
        idle = pack_states(self.root, self.selection(), raised=raised,
                           trust=lambda entry: True)[0]
        self.assertFalse(idle.held)

    def test_a_pack_with_no_declared_tool_needs_no_grant(self):
        self.workspace()
        self.assertTrue(self.states()[0].trusted)


class TriggerVocabularyTests(unittest.TestCase):
    def test_the_release_triggers_are_the_one_due_matrix(self):
        self.assertLessEqual(set(R.RELEASE_TRIGGERS), set(A.TRIGGERS))
        # ``remove`` is the retiring branch's own trigger, never a release wait.
        self.assertNotIn("remove", R.RELEASE_TRIGGERS)
        self.assertEqual(set(A.TRIGGERS) - set(R.RELEASE_TRIGGERS), {"remove"})


if __name__ == "__main__":
    unittest.main()
