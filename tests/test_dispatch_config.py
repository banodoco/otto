"""Located dispatch opt-in/config errors and actual DT registration."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import tomllib

from otto.config import load_workspace, DeclarationSourceMap
from otto.declarations import discover, load_rule_registry, Invocation, StateRead
from otto.packs.delivery.dispatch_config import parse_manifest, parse_decision_kinds, parse_known_red, parse_health_thresholds, parse_obligations, parse_signals, parse_views, parse_routes, parse_pools, parse_cadence_reference, missing_signal_routes
from otto.ids import LocatedError
from test_dispatch_events import manifest_raw, SRC, World, CASES


MANIFEST = (Path(__file__).parent / "fixtures/task_dispatch/td-7/manifest.toml").read_text()
BASE = """version = 1
[workspace]
name = "fixture"
skill_namespace = "fixture-"

[adapters]
module = "reader.py"

[transitions]
directory = "transitions"
rules = "rules"

[boards.types]
RESERVE = "Reserve an attempt.\\n@body-fields: payload"
"""
OPT_IN = '\n[dispatch]\nmanifest = "transitions/dispatch/manifest.toml"\n'
ADAPTER = """from otto.declarations import RuleRegistry
from otto.packs.delivery.dispatch_ports import bind_dispatch_rules

def rules(workspace):
    readers = {f"fixture.{name}": lambda invocation: None
               for name in ("cards", "actors", "authority", "boards", "proofs", "owner")}
    return bind_dispatch_rules(workspace, RuleRegistry(readers=readers))
"""


class ConfigFixtures(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.manifest = self.root / "transitions/dispatch/manifest.toml"
        self.manifest.parent.mkdir(parents=True)
        self.manifest.write_text(MANIFEST)
        (self.root / "reader.py").write_text(ADAPTER)

    def workspace(self, text=BASE + OPT_IN):
        (self.root / "otto.toml").write_text(text)
        return load_workspace(self.root)

    def test_manifest_opt_in_and_unknown_keys(self):
        self.assertIsNone(self.workspace(BASE).config.dispatch)
        workspace = self.workspace()
        self.assertEqual(workspace.config.dispatch.manifest, "transitions/dispatch/manifest.toml")
        with self.assertRaises(LocatedError) as err:
            self.workspace(BASE + OPT_IN + "foreign = true\n")
        self.assertIn("otto.toml:", str(err.exception))
        self.assertIn("foreign", str(err.exception))
        for bad in (MANIFEST.replace("version = 1", "version = 2", 1),
                    MANIFEST.replace("version = 1", 'version = "1"', 1),
                    MANIFEST.replace("version = 1", "version = 1\nforeign = true", 1),
                    MANIFEST.replace('terminal = false', 'terminal = "false"', 1)):
            self.manifest.write_text(bad)
            with self.assertRaises(LocatedError) as err:
                self.workspace()
            self.assertIn("transitions/dispatch/manifest.toml:", str(err.exception))

    def test_manifest_not_discovered_as_transition_command(self):
        workspace = self.workspace()
        declarations, errors = discover(workspace)
        self.assertEqual(declarations, ())
        self.assertEqual(errors, ())
        (self.root / "transitions/manifest.toml").write_text(MANIFEST)
        with self.assertRaises(LocatedError):
            self.workspace(BASE + OPT_IN.replace("transitions/dispatch/manifest.toml", "transitions/manifest.toml"))
        with self.assertRaises(LocatedError):
            self.workspace(BASE + OPT_IN.replace("transitions/dispatch/manifest.toml", "../manifest.toml"))

    def test_duplicate_moves_and_unresolved_form_registrations(self):
        raw = manifest_raw()
        raw["moves"].append({**raw["moves"][0], "id": "different-id"})
        with self.assertRaises(LocatedError) as err:
            parse_manifest(raw, DeclarationSourceMap(SRC, {}))
        self.assertIn("conflicting duplicate move", str(err.exception))
        self.manifest.write_text(MANIFEST.replace("dispatch.reserved-form", "unknown.form"))
        with self.assertRaises(LocatedError) as err:
            self.workspace()
        self.assertIn("unregistered dispatch schema", str(err.exception))
        self.manifest.write_text(MANIFEST.replace('board_type = "RESERVE"', 'board_type = "UNREGISTERED"'))
        with self.assertRaises(LocatedError) as err:
            self.workspace()
        self.assertIn("not registered", str(err.exception))
        self.manifest.write_text(MANIFEST.replace("dispatch.move-authorized", "unknown.guard"))
        with self.assertRaises(LocatedError) as err:
            load_rule_registry(self.workspace())
        self.assertIn("unresolved registration", str(err.exception))

    def test_D05_closed_registration_and_gate_binding(self):
        raw = manifest_raw()
        source = DeclarationSourceMap(SRC, {})
        valid = parse_decision_kinds(raw["decision_kinds"], source)
        self.assertEqual(valid["condition-confirmed"].allowed_gate_ids, ("readiness/manual-1",))
        for key, value in (("resolver", "fixture.other"), ("allowed_gate_ids", []),
                           ("attempt", "invented"), ("authority", "import/path.py")):
            candidate = {**raw["decision_kinds"][0], key: value}
            with self.assertRaises(LocatedError):
                parse_decision_kinds([candidate], source)
        raw["readiness"]["condition_decision"] = "holder-chain"
        with self.assertRaises(LocatedError):
            parse_manifest(raw, source)
        self.manifest.write_text(MANIFEST.replace("dispatch.condition-authority", "unregistered.authority"))
        with self.assertRaises(LocatedError):
            load_rule_registry(self.workspace())

    def test_command_decision_kinds_are_located_and_command_bindings_complete(self):
        from otto.packs.delivery.dispatch_decisions import GATE_PREFIX
        from otto.packs.delivery.dispatch_config import parse_command_decision_kinds
        raw = manifest_raw()
        source = DeclarationSourceMap(SRC, {})
        for kind, prefix in GATE_PREFIX.items():
            raw["decision_kinds"].append({"id": kind, "source": SRC,
                "resolver": "dispatch." + kind, "allowed_gate_ids": [prefix + "fixture/one"],
                "authority": "fixture.command-authority"})
        parsed = parse_command_decision_kinds(parse_decision_kinds(raw["decision_kinds"], source), source)
        self.assertEqual(set(GATE_PREFIX) - set(parsed), set())
        for field, value in (("resolver", "fixture.other"), ("allowed_gate_ids", ["unrelated/gate"])):
            changed = __import__("copy").deepcopy(raw)
            changed["decision_kinds"][1][field] = value
            with self.assertRaises(LocatedError) as err:
                parse_manifest(changed, source)
            self.assertIn(field, str(err.exception))
        raw["bindings"]["command_inputs"] = "fixture.command-inputs"
        with self.assertRaises(LocatedError) as err:
            parse_manifest(raw, source)
        self.assertIn("missing command binding", str(err.exception))
        raw["bindings"].update({key: "fixture." + key for key in
            ("command_store", "projection", "promotion", "decision_authority")})
        self.assertEqual(parse_manifest(raw, source).bindings["promotion"], "fixture.promotion")
        raw["bindings"]["projection"] = raw["bindings"]["promotion"]
        with self.assertRaises(LocatedError):
            parse_manifest(raw, source)

    def test_known_red_binding_and_steward(self):
        source = DeclarationSourceMap(SRC, {})
        raw = {"source": SRC, "record_binding": "fixture.known-red",
               "steward": "actor:alpha/orchestrator/session-orch-a/g1",
               "matcher": "dispatch.known-red"}
        declaration = parse_known_red(raw, source)
        self.assertEqual(declaration.steward, "actor:alpha/orchestrator/session-orch-a/g1")
        self.assertEqual(declaration.matcher, "dispatch.known-red")
        for changes in ({"steward": "unknown-role"}, {"steward": ""},
                        {"matcher": "import/path.py"}, {"record_binding": "Not A Rule"},
                        {"foreign": True}):
            with self.assertRaises(LocatedError, msg=str(changes)):
                parse_known_red({**raw, **changes}, source)
        for missing in ("source", "record_binding", "steward", "matcher"):
            candidate = {**raw}
            del candidate[missing]
            with self.assertRaises(LocatedError, msg=missing):
                parse_known_red(candidate, source)

    def test_known_red_manifest_binding(self):
        raw = manifest_raw()
        source = DeclarationSourceMap(SRC, {})
        self.assertIsNone(parse_manifest(raw, source).known_red)
        raw["known_red"] = {"source": SRC, "record_binding": "fixture.known-red",
                            "steward": "role:register-steward",
                            "matcher": "fixture.known-red-match"}
        raw["decision_kinds"].append({
            "id": "known-red", "source": SRC, "resolver": "fixture.known-red-match",
            "allowed_gate_ids": ["proof/windows"], "authority": "fixture.known-red-authority"})
        manifest = parse_manifest(raw, source)
        self.assertEqual(manifest.known_red.steward, "role:register-steward")
        self.assertNotIn("known_red", manifest.other)
        raw["known_red"]["matcher"] = "dispatch.other"
        with self.assertRaises(LocatedError) as err:
            parse_manifest(raw, source)
        self.assertIn("known-red matcher", str(err.exception))

    def test_registered_DT_reader_does_not_observe_during_registration(self):
        with patch("otto.packs.boards.boards.default_board_reader") as hb:
            registry = load_rule_registry(self.workspace())
            hb.assert_not_called()
        self.assertIn("dispatch.snapshot", registry.readers)
        self.assertIn("dispatch.task-ready", registry.predicates)
        self.assertIn("dispatch.actor-matches", registry.predicates)
        self.assertIn("dispatch.capacity-known", registry.predicates)
        self.assertIn("dispatch.condition-confirmed", registry.decisions)
        self.assertNotIn("dispatch.snapshot", load_rule_registry(self.workspace(BASE)).readers)

    def test_registered_reader_returns_one_snapshot(self):
        from otto.packs.delivery.dispatch_ports import bind_dispatch_rules
        from otto.declarations import RuleRegistry
        world = World(CASES["E02"]["input"]["events"][:1])
        workspace = self.workspace()
        ports = world.make_ports()
        raw = RuleRegistry(readers={f"fixture.{name}": func for name, func in (
            ("cards", ports.read_cards), ("actors", ports.read_actors),
            ("authority", ports.read_authority), ("boards", ports.read_boards),
            ("proofs", ports.read_proofs), ("owner", lambda invocation: None))})
        from otto.packs.boards import boards
        def hb_factory():
            return boards.ConditionalBoardReader(world.transport, scope="fixture")
        registry = bind_dispatch_rules(workspace, raw, hb_reader=hb_factory)
        result = registry.readers["dispatch.snapshot"].func(Invocation("fixture", self.root, {}, workspace=workspace))
        self.assertIsInstance(result, StateRead)
        self.assertIs(result.values["snapshot"], result.values["dispatch"])
        self.assertEqual(world.counts, {n: 1 for n in ("cards", "actors", "boards", "authority", "proofs")})
        self.assertEqual(len(world.transport.calls), 2)
        self.assertEqual(len(result.values["snapshot"].events), 1)


class ViewConfigCases(unittest.TestCase):
    """TD-4 parse_views / parse_signals / health-threshold references."""

    def views_raw(self):
        return [{"id": "pulse", "source": SRC, "scope": "lane:alpha",
                 "window_seconds": 10800, "metrics": ["starts", "proofs"],
                 "signals": ["proof-waiting"], "owed_by": "orchestrator"}]

    def signals_raw(self):
        return [{"id": "proof-waiting", "source": SRC, "predicate": "dispatch.proof-waiting",
                 "subject_key": "dispatch.task-subject", "owner": "orchestrator",
                 "clear": "dispatch.proof-disposed", "action": "task-accept",
                 "due": {"seconds": 3600}},
                {"id": "silent-chats", "source": SRC, "predicate": "dispatch.silent-chats",
                 "subject_key": "dispatch.task-subject", "owner": "orchestrator",
                 "clear": "dispatch.holder-active", "action": "task-release",
                 "due": {"elapsed_opportunities": 2, "role": "orchestrator"},
                 "threshold_ref": "health.quiet"}]

    def test_parse_views_and_signals_typed(self):
        source = DeclarationSourceMap(SRC, {})
        views = parse_views(self.views_raw(), source)
        self.assertEqual(views["pulse"].scope, "lane:alpha")
        self.assertEqual(views["pulse"].window_seconds, 10800)
        self.assertEqual(views["pulse"].owed_by, "orchestrator")
        signals = parse_signals(self.signals_raw(), source)
        self.assertEqual(signals["silent-chats"].threshold_ref, "health.quiet")
        self.assertEqual(dict(signals["proof-waiting"].due), {"seconds": 3600})

    def test_parse_views_and_signals_refusals(self):
        source = DeclarationSourceMap(SRC, {})
        bad_views = [
            [{**self.views_raw()[0], "window_seconds": 0}],
            [{**self.views_raw()[0], "window_seconds": "10800"}],
            [{**self.views_raw()[0], "scope": "alpha"}],
            [{**self.views_raw()[0], "foreign": True}],
            [{k: v for k, v in self.views_raw()[0].items() if k != "metrics"}],
            [*self.views_raw(), dict(self.views_raw()[0])],
        ]
        for raw in bad_views:
            with self.assertRaises(LocatedError, msg=str(raw)):
                parse_views(raw, source)
        bad_signals = [
            [{**self.signals_raw()[0], "due": {"seconds": 0}}],
            [{**self.signals_raw()[0], "due": {"seconds": 5, "elapsed_opportunities": 2}}],
            [{**self.signals_raw()[0], "predicate": "import/path.py"}],
            [{**self.signals_raw()[0], "threshold_ref": "Not A Rule"}],
            [{**self.signals_raw()[0], "foreign": True}],
        ]
        for raw in bad_signals:
            with self.assertRaises(LocatedError, msg=str(raw)):
                parse_signals(raw, source)

    def test_manifest_wires_views_signals_and_health(self):
        source = DeclarationSourceMap(SRC, {})
        raw = manifest_raw()
        raw["views"] = self.views_raw()
        raw["signals"] = self.signals_raw()
        raw["health"] = {"source": SRC, "thresholds": "health.defaults"}
        manifest = parse_manifest(raw, source)
        self.assertEqual(manifest.other["views"]["pulse"].signals, ("proof-waiting",))
        self.assertEqual(manifest.other["health"]["thresholds"], "health.defaults")
        self.assertEqual(parse_health_thresholds(raw["health"], source)["thresholds"],
                         "health.defaults")
        # A view naming an undeclared signal refuses at the view.
        raw["views"][0]["signals"] = ["missing-signal"]
        with self.assertRaises(LocatedError) as err:
            parse_manifest(raw, source)
        self.assertIn("undeclared signal", str(err.exception))
        # An obligation must agree with the typed signal it routes.
        raw["views"] = self.views_raw()
        raw["obligations"] = [{"id": "proof-waiting-duty", "source": SRC,
                               "signal": "proof-waiting", "owner": "orchestrator",
                               "clear": "dispatch.proof-disposed", "action": "task-accept",
                               "due": {"seconds": 3600}, "escalation": ["lead"]}]
        manifest = parse_manifest(raw, source)
        self.assertEqual(manifest.other["obligations"]["proof-waiting-duty"]["signal"],
                         "proof-waiting")
        raw["obligations"][0]["owner"] = "lead"
        with self.assertRaises(LocatedError):
            parse_manifest(raw, source)
        # Health thresholds must be a registered rule reference, not a path.
        raw["obligations"] = []
        raw["health"] = {"source": SRC, "thresholds": "health/defaults.py"}
        with self.assertRaises(LocatedError):
            parse_manifest(raw, source)


class ObligationConfigCases(unittest.TestCase):
    """TD-6b parse_obligations and signal-to-obligation validation."""

    def signals(self):
        source = DeclarationSourceMap(SRC, {})
        return parse_signals([
            {"id": "proof-waiting", "source": SRC, "predicate": "dispatch.proof-waiting",
             "subject_key": "dispatch.task-subject", "owner": "orchestrator",
             "clear": "dispatch.proof-disposed", "action": "task-accept",
             "due": {"seconds": 3600}},
            {"id": "next-mover", "source": SRC, "predicate": "dispatch.next-mover",
             "subject_key": "dispatch.task-subject", "owner": "orchestrator",
             "clear": "dispatch.next-mover-moved", "action": "task-release",
             "due": {"elapsed_opportunities": 2, "role": "orchestrator"}},
        ], source)

    def duty(self, **changes):
        row = {"id": "proof-duty", "source": SRC, "signal": "proof-waiting",
               "owner": "orchestrator", "clear": "dispatch.proof-disposed",
               "action": "task-accept", "due": {"seconds": 3600},
               "escalation": ["orchestrator", "lead"]}
        row.update(changes)
        return row

    def test_parse_obligations_typed_and_manifest_wiring(self):
        source = DeclarationSourceMap(SRC, {})
        signals = self.signals()
        parsed = parse_obligations([self.duty()], source, signals)
        decl = parsed["proof-duty"]
        self.assertEqual((decl.signal, decl.owner, decl.escalation),
                         ("proof-waiting", "orchestrator", ("orchestrator", "lead")))
        self.assertEqual(decl["signal"], "proof-waiting")  # mapping-style access preserved
        self.assertEqual(missing_signal_routes(signals, parsed), ("next-mover",))
        raw = manifest_raw()
        raw["signals"] = [
            {"id": "proof-waiting", "source": SRC, "predicate": "dispatch.proof-waiting",
             "subject_key": "dispatch.task-subject", "owner": "orchestrator",
             "clear": "dispatch.proof-disposed", "action": "task-accept",
             "due": {"seconds": 3600}}]
        raw["obligations"] = [self.duty()]
        manifest = parse_manifest(raw, source)
        self.assertEqual(manifest.other["obligations"]["proof-duty"].signal, "proof-waiting")

    def test_parse_obligations_refusals(self):
        source = DeclarationSourceMap(SRC, {})
        signals = self.signals()
        bad = [
            [self.duty(signal="undeclared-signal")],
            [self.duty(owner="lead")],
            [self.duty(action="task-release")],
            [self.duty(clear="dispatch.other-clear")],
            [self.duty(due={"seconds": 60})],
            [self.duty(due={"elapsed_opportunities": 2})],
            [self.duty(foreign=True)],
            [self.duty(escalation=["lead", "lead"])],
            [self.duty(), self.duty(id="second-duty")],
            [self.duty(), self.duty()],
            [{k: v for k, v in self.duty().items() if k != "escalation"}],
        ]
        for raw in bad:
            with self.assertRaises(LocatedError, msg=str(raw)):
                parse_obligations(raw, source, signals)
        with self.assertRaises(LocatedError) as err:
            parse_obligations([self.duty(signal="undeclared-signal")], source, signals)
        self.assertIn("signal-obligation-missing", str(err.exception))


class RoutePoolCadenceConfigCases(unittest.TestCase):
    """TD-2a closed route/pool schemas, RS1.5 topology validator, cadence reference."""

    def setUp(self):
        import json as _json
        self.fixture = _json.loads(
            (Path(__file__).parent / "fixtures/task_dispatch/td-2a/holders.json").read_text())
        self.source = DeclarationSourceMap(SRC, {})

    def routes(self):
        return parse_routes(self.fixture["routes"], self.source)

    def test_parse_routes_pools_and_cadence_typed(self):
        routes = self.routes()
        self.assertEqual(routes["web"].account, "fixture-account")
        self.assertEqual(routes["web"]["fallback"], "review-alt")
        self.assertEqual(routes["held-route"].until, "2026-12-10T12:00:00Z")
        pools = parse_pools(self.fixture["pools"], self.source, routes)
        self.assertEqual(pools["pool:p1"].routes, ("web", "review-alt"))
        self.assertEqual(pools["pool:p1"]["lane_limits"]["lane:alpha"], 3)
        self.assertEqual(pools["pool:p2"].new_starts_per_slot["lane:alpha"], 1)
        cadence = parse_cadence_reference(self.fixture["cadence"], self.source)
        self.assertEqual((cadence.slot_table, cadence["source"]),
                         ("fixture.slots", SRC))

    def test_manifest_wires_routes_pools_cadence(self):
        raw = manifest_raw(pool=False)
        raw["routes"] = self.fixture["routes"]
        raw["pools"] = self.fixture["pools"]
        raw["cadence"] = self.fixture["cadence"]
        manifest = parse_manifest(raw, self.source)
        self.assertEqual(manifest.routes["web"].limit, 1)
        self.assertEqual(manifest.pools["pool:p1"].limit, 3)
        self.assertEqual(manifest.other["cadence"].slot_table, "fixture.slots")

    def test_topology_validator_refusals(self):
        import copy
        routes = self.routes()
        pools = copy.deepcopy(self.fixture["pools"])
        # One route in two pools refuses, even with separate stores.
        pools[1]["routes"] = ["web"]
        with self.assertRaises(LocatedError) as err:
            parse_pools(pools, self.source, routes)
        self.assertIn("overlapping-capacity-pools", str(err.exception))
        # Same canonical account split across independent pools refuses.
        pools = copy.deepcopy(self.fixture["pools"])
        pools[1]["routes"] = ["review-alt"]
        pools[0]["routes"] = ["web"]
        with self.assertRaises(LocatedError) as err:
            parse_pools(pools, self.source, routes)
        self.assertIn("overlapping-capacity-pools", str(err.exception))
        # A dispatchable route in no pool refuses.
        pools = copy.deepcopy(self.fixture["pools"])
        pools[0]["routes"] = ["web"]
        with self.assertRaises(LocatedError):
            parse_pools(pools, self.source, routes)
        # A pool naming an undeclared route refuses.
        pools = copy.deepcopy(self.fixture["pools"])
        pools[0]["routes"] = ["web", "review-alt", "ghost"]
        with self.assertRaises(LocatedError):
            parse_pools(pools, self.source, routes)

    def test_pool_local_maps_and_shared_constraint_refusals(self):
        import copy
        routes = self.routes()
        pools = copy.deepcopy(self.fixture["pools"])
        pools[0]["new_starts_per_slot"] = {}
        with self.assertRaises(LocatedError):
            parse_pools(pools, self.source, routes)
        pools = copy.deepcopy(self.fixture["pools"])
        pools[0]["lane_limits"] = {"alpha": 3, "lane:alpha": 3}
        with self.assertRaises(LocatedError):
            parse_pools(pools, self.source, routes)
        pools = copy.deepcopy(self.fixture["pools"])
        pools[0]["global_limit"] = 9
        with self.assertRaises(LocatedError):
            parse_pools(pools, self.source, routes)
        pools = copy.deepcopy(self.fixture["pools"])
        pools[1]["store"] = pools[0]["store"]
        with self.assertRaises(LocatedError):
            parse_pools(pools, self.source, routes)
        pools = copy.deepcopy(self.fixture["pools"])
        pools[1]["custody_lock_dir"] = "state/other-custody"
        with self.assertRaises(LocatedError):
            parse_pools(pools, self.source, routes)

    def test_route_and_cadence_schema_refusals(self):
        import copy
        bad_routes = copy.deepcopy(self.fixture["routes"])
        del bad_routes[2]["until"]
        with self.assertRaises(LocatedError):
            parse_routes(bad_routes, self.source)
        bad_routes = copy.deepcopy(self.fixture["routes"])
        bad_routes[0]["until"] = "2026-12-10T12:00:00Z"
        with self.assertRaises(LocatedError):
            parse_routes(bad_routes, self.source)
        bad_routes = copy.deepcopy(self.fixture["routes"])
        bad_routes[0]["fallback"] = "undeclared-route"
        with self.assertRaises(LocatedError):
            parse_routes(bad_routes, self.source)
        bad_routes = copy.deepcopy(self.fixture["routes"])
        bad_routes[0]["limit"] = -1
        with self.assertRaises(LocatedError):
            parse_routes(bad_routes, self.source)
        for changes in ({"slot_table": "slots/table.toml"}, {"foreign": True}):
            with self.assertRaises(LocatedError, msg=str(changes)):
                parse_cadence_reference({**self.fixture["cadence"], **changes}, self.source)
        candidate = dict(self.fixture["cadence"])
        del candidate["slot_table"]
        with self.assertRaises(LocatedError):
            parse_cadence_reference(candidate, self.source)

class AdmissionCoordinatorConfigCases(unittest.TestCase):
    def test_shared_pool_requires_one_coordinator(self):
        from copy import deepcopy
        from dataclasses import replace
        from tempfile import TemporaryDirectory
        from otto.packs.delivery.dispatch_capacity import CapacityStore, CapacityRefusal
        from otto.packs.delivery.dispatch_config import parse_admission
        from test_dispatch_admission import raw_manifest, verified_binding, POOL, OTHER_POOL

        source = DeclarationSourceMap(SRC, {})
        valid = raw_manifest(disjoint=True)
        for key, value in (("coordinator_binding", "different-coordinator"),
                           ("custody_lock_dir", "state/other-custody"),
                           ("store", valid["pools"][0]["store"]),
                           ("new_starts_per_slot", {})):
            raw = deepcopy(valid)
            raw["pools"][1][key] = value
            with self.subTest(key=key), self.assertRaises(LocatedError):
                parse_manifest(raw, source)
        raw = deepcopy(valid)
        raw["pools"][1]["routes"] = ["web", "ember"]
        with self.assertRaises(LocatedError) as err:
            parse_manifest(raw, source)
        self.assertIn("overlapping-capacity-pools", str(err.exception))
        raw = deepcopy(valid)
        raw["pools"][0]["global_start_limit"] = 1
        with self.assertRaises(LocatedError):
            parse_manifest(raw, source)

        manifest = parse_manifest(valid, source)
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            binding = verified_binding(root, manifest)
            paths = parse_admission(manifest, binding)
            self.assertNotEqual(paths[POOL], paths[OTHER_POOL])
            variants = (
                replace(binding, account_ids={"fixture-account": "same", "ember-account": "same"}),
                replace(binding, route_ids={"web": "same", "ember": "same"}),
                replace(binding, store_ids={POOL: "same", OTHER_POOL: "same"}),
                replace(binding, custody_identity=(0, 0)),
                replace(binding, generation=0),
            )
            for invalid in variants:
                with self.subTest(binding=invalid), self.assertRaises(CapacityRefusal):
                    CapacityStore(manifest, invalid).provision()
                self.assertFalse(any(path.exists() for path in paths.values()))
                self.assertFalse((binding.custody_dir / "task-operations.sqlite3").exists())

            # A filesystem alias must not become an independent lock or store.
            paths[POOL].write_text("not a provisioned store")
            paths[OTHER_POOL].symlink_to(paths[POOL])
            with self.assertRaises(CapacityRefusal):
                CapacityStore(manifest, binding)
            self.assertEqual(paths[POOL].read_text(), "not a provisioned store")

    def test_admission_binding_registers_without_store_io_and_fails_closed(self):
        from otto.declarations import RuleRegistry
        from otto.packs.delivery.dispatch_ports import bind_capacity_store
        from pathlib import Path
        calls = []
        def unavailable(inv):
            calls.append(inv)
            raise OSError("fixture coordinator unavailable")
        reg = bind_capacity_store(RuleRegistry(), unavailable, name="fixture.capacity")
        self.assertEqual(calls, [])
        inv = Invocation("fixture", Path("."), {})
        observer = reg.readers["fixture.capacity"].func(inv)
        self.assertEqual(calls, [])
        obs = observer.observe_capacity(inv, "pool:p1", {})
        self.assertFalse(obs.verified)
        self.assertEqual(obs.coverage, "unavailable")
        self.assertEqual(calls, [inv])
        self.assertFalse(observer.observe_capacity(inv, "pool:p2", {}).verified)
        self.assertEqual(calls, [inv])
        with self.assertRaises(ValueError):
            bind_capacity_store(reg, unavailable, name="fixture.capacity")

