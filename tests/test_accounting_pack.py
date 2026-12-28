"""PK-17: prove the accounting competence pack in a two-project Hub, offline.

The pack is ``packs/cost-accounting/`` — the contract's **required** example
(``dev/projects/interoperable-packs/contract.md`` §15). Everything here runs
against synthetic receipts in ``tests/fixtures/cost-accounting/``: no live
provider call, no credential, no timer and no publication is reached, and the
two unlike fixture workspaces are the *only* inputs to a true answer.

What the two fixtures are for:

* ``hub-monorepo`` — a monorepo-shaped multi-role Hub. It takes the whole pack
  *and* replaces the inherited check-in procedure with its own, which is the
  case the removable Chairman step has to survive.
* ``solo-repo`` — a solo repository selecting **only** ``capture-receipts``. It
  must schedule no second portfolio Accountant.

The two answer the same binding with different, true answers, and every claim
below is asserted against the installed mechanism rather than restated from the
contract.
"""
from __future__ import annotations

from contextlib import contextmanager, redirect_stderr, redirect_stdout
import io
import os
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from otto import adaptations, checks, pack_cli
from otto.cli import main
from otto.config import load_workspace
from otto.inventory import compose_workspace
from otto.pack_manifest import (declared_checks, declared_items, load_pack,
                                pack_digest)
from otto.skills.documents import discover_documents

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs" / "cost-accounting"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "cost-accounting"
HUB = "hub-monorepo"
SOLO = "solo-repo"

#: The minimal base pack the stacked accounting pack requires. It is *not* part
#: of this pack: ``requires.packs`` names it and never activates it.
DELIVERY = ('version = 1\nid = "delivery"\nname = "Delivery"\napplies_to = "*"\n'
            'bindings = []\n')

#: The one ordered extension point §10 fixes, and the one step §15 declares.
POINT = "chairman.check-in"
STEP = "accountant-review"

#: The declared check, and the score its own tool produces for the Hub fixture.
FLOOR = 80.0
STALE = 70.0


@contextmanager
def quiet_children():
    """Silence a granted child's inherited stdout, not the test's own writes."""
    saved = os.dup(1)
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    try:
        yield
    finally:
        os.dup2(saved, 1)
        os.close(saved)
        os.close(null)


def digest_of(path: Path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def all_contributions(inventory) -> list[tuple[str, str, str, str]]:
    """Every active contribution, in the contract's own capability order."""
    return [(c.pack, c.kind, c.id, c.source)
            for kind in ("roles", "workstreams", "obligations", "tools", "checks",
                         "extensions")
            for c in inventory.contributions(kind)]


def tree(root: Path) -> dict[str, str]:
    """Every file under ``root`` as ``relative posix path -> content digest``."""
    return {path.relative_to(root).as_posix(): digest_of(path)
            for path in sorted(root.rglob("*")) if path.is_file()}


class FixtureCase(unittest.TestCase):
    """One fixture workspace, its vendored packs and its git trust ref."""

    fixture = HUB

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "workspace"
        shutil.copytree(FIXTURES / self.fixture, self.root)
        self.vendor()
        self.git("init", "-q")

    def vendor(self) -> None:
        """Vendor the two packs the fixture selects (the pack's own bytes)."""
        packs = self.root / ".otto" / "packs"
        shutil.copytree(PACK, packs / "cost-accounting")
        (packs / "delivery").mkdir(parents=True)
        (packs / "delivery" / "pack.toml").write_text(DELIVERY, encoding="utf-8")

    # -- git: the trust read and the commit boundary both need it ----------- #
    def git(self, *argv: str) -> str:
        return subprocess.run(
            ("git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t",
             *argv), check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message: str = "fixture") -> None:
        self.git("add", "-f", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        self.git("update-ref", "refs/remotes/origin/main", self.git("rev-parse", "HEAD"))

    # -- the composed workspace -------------------------------------------- #
    def workspace(self):
        return load_workspace(self.root, validate_registrations=False)

    def composed(self):
        workspace = self.workspace()
        return workspace, compose_workspace(self.root, workspace)

    def documents(self, workspace, composed):
        return discover_documents(self.root, workspace.config.skills, composed=composed)

    def invoke(self, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), quiet_children():
            status = main(["--root", str(self.root), *argv])
        return status, out.getvalue(), err.getvalue()


class PackSurfaceTests(unittest.TestCase):
    """The manifest is exactly contract §15's closed example, read by name."""

    def setUp(self) -> None:
        self.manifest = load_pack(PACK)

    def test_the_manifest_matches_the_contract_example(self) -> None:
        manifest = self.manifest
        self.assertEqual(manifest.version, 1)
        self.assertEqual(manifest.id, "cost-accounting")
        self.assertEqual(manifest.applies_to, ("software", "hub"))
        self.assertEqual(manifest.requires_capabilities,
                         ("releases", "checks", "boards"))
        self.assertEqual(manifest.requires_packs, ("delivery",))

    def test_one_accountant_role_and_one_declared_extension_step(self) -> None:
        items = declared_items(self.manifest)
        roles = [item for item in items if item["kind"] == "roles"]
        self.assertEqual(roles, [{"kind": "roles", "id": "accountant"}])
        extensions = self.manifest.contributes["extensions"]
        self.assertEqual(extensions, [{"point": POINT, "step": STEP, "order": 500}])
        self.assertEqual([item["id"] for item in items if item["kind"] == "extensions"],
                         [STEP])

    def test_one_obligation_per_due_period(self) -> None:
        obligations = self.manifest.contributes["obligations"]
        self.assertEqual([(o["id"], o["role"], o["due"]) for o in obligations],
                         [("reconcile-daily", "accountant", "daily"),
                          ("review-weekly", "accountant", "weekly")])
        self.assertEqual(sorted(o["due"] for o in obligations), ["daily", "weekly"])

    def test_the_declared_tool_check_and_binding(self) -> None:
        (tool,) = self.manifest.contributes["tools"]
        self.assertEqual(tool["id"], "reconcile")
        self.assertEqual(tool["operations"], ["compare-windows", "import-snapshot"])
        (check,) = self.manifest.contributes["checks"]
        self.assertEqual((check["id"], check["kind"], check["operation"]),
                         ("freshness", "provider_call", "compare-windows"))
        (binding,) = self.manifest.bindings
        self.assertEqual((binding.id, binding.instructions, binding.schema,
                          binding.proof),
                         ("cost-drivers", "adapt/find-cost-drivers.md",
                          "schemas/drivers.json", "reconciles-to-source"))

    def test_the_declared_command_is_shipped_and_executable(self) -> None:
        tool = PACK / "tools" / "reconcile"
        self.assertTrue(tool.is_file())
        self.assertTrue(tool.stat().st_mode & 0o111, "the declared command is not executable")


class HubTests(FixtureCase):
    """A monorepo-shaped multi-role Hub: one role, one step, one per period."""

    fixture = HUB

    def test_exactly_one_accountant_is_composed(self) -> None:
        _, composed = self.composed()
        self.assertEqual(composed.inventory.refusals(), ())
        roles = [c for c in composed.inventory.contributions("roles")]
        self.assertEqual([(c.pack, c.id) for c in roles], [("cost-accounting", "accountant")])

        workspace, composed = self.composed()
        documents = self.documents(workspace, composed)
        accountants = [d for d in documents if d.kind == "role"
                       and d.relative.stem == "accountant"]
        self.assertEqual(len(accountants), 1, "more than one Accountant definition")
        self.assertEqual(accountants[0].canonical_id,
                         "pack:cost-accounting:roles/accountant")

    def test_exactly_one_removable_chairman_check_in_step(self) -> None:
        workspace, composed = self.composed()
        steps = composed.inventory.contributions("extensions")
        self.assertEqual([(c.pack, c.id) for c in steps], [("cost-accounting", STEP)])
        declaration = load_pack(self.root / ".otto/packs/cost-accounting")
        self.assertEqual(declaration.contributes["extensions"],
                         [{"point": POINT, "step": STEP, "order": 500}])

        # The Hub replaces the inherited check-in *procedure* with its own; the
        # step is contributed at a point, so the replacement cannot move, drop
        # or duplicate it.
        everything = discover_documents(self.root, workspace.config.skills,
                                        composed=composed, include_replaced=True)
        replaced = [d for d in everything
                    if d.canonical_id == "otto:workstreams/check-in"]
        (check_in,) = replaced
        self.assertEqual(check_in.replaced_by,
                         "workspace:acme-digital-hub:workstreams/check-in")
        self.assertEqual([(c.pack, c.id)
                          for c in composed.inventory.contributions("extensions")],
                         [("cost-accounting", STEP)])

    def test_one_obligation_per_due_period_owned_by_the_accountant(self) -> None:
        _, composed = self.composed()
        obligations = composed.inventory.contributions("obligations")
        self.assertEqual([(c.id, c.pack) for c in obligations],
                         [("reconcile-daily", "cost-accounting"),
                          ("review-weekly", "cost-accounting")])
        declaration = load_pack(self.root / ".otto/packs/cost-accounting")
        by_id = {entry["id"]: entry for entry in declaration.contributes["obligations"]}
        self.assertEqual(sorted(entry["due"] for entry in by_id.values()),
                         ["daily", "weekly"])
        for entry in by_id.values():
            self.assertEqual(entry["role"], "accountant")
            self.assertTrue(entry["clear"])

    def test_the_raised_queue_carries_both_obligations_to_the_accountant(self) -> None:
        """The inventory is not the proof: the *queue* is what schedules work.

        §15's claim is about what ``otto packs status`` raises and routes, so the
        Hub asserts on that queue — the same one ``release_train.pack_states``
        reads — and not only on the composed contributions.
        """
        workspace = self.workspace()
        raised = pack_cli._raised_obligations(self.root, workspace.config.packs,
                                              workspace.config)
        self.assertEqual([(item.semantic, item.role, item.state) for item in raised],
                         [("reconcile-daily", "accountant", "selected"),
                          ("review-weekly", "accountant", "selected")])
        status, out, err = self.invoke("packs", "status", "--json")
        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual(sorted(entry["obligation_id"] for entry in payload["entries"]),
                         ["obligation:cost-accounting:reconcile-daily:daily",
                          "obligation:cost-accounting:review-weekly:weekly"])
        self.assertEqual([entry["owner_role"] for entry in payload["entries"]],
                         ["accountant", "accountant"])
        self.assertEqual(payload["held"], [])

    def test_a_period_aware_due_rule_is_declared_and_never_installed(self) -> None:
        """The declared periods are period-aware; the host planner is not.

        §15 forbids substituting hourly work: the declared rule is ``daily`` /
        ``weekly``, the installed planner refuses any recurrence but ``hourly``,
        and composing the pack writes no schedule of its own. This is the
        installed gap PK-17 must name rather than paper over.
        """
        declaration = load_pack(self.root / ".otto/packs/cost-accounting")
        declared = {entry["id"]: entry["due"]
                    for entry in declaration.contributes["obligations"]}
        self.assertEqual(declared, {"reconcile-daily": "daily",
                                    "review-weekly": "weekly"})

        from types import SimpleNamespace
        from otto.hosts import schedule

        binding = SimpleNamespace(actor="accountant", run="run-1",
                                  binding_id="portfolio", generation=1,
                                  session="session-1",
                                  created_at="2026-12-28T00:00:00Z")
        def row(recurrence: str) -> dict:
            return {"role": "accountant", "run": "run-1", "binding_id": "portfolio",
                    "generation": 1, "session": "session-1", "timezone": "UTC",
                    "recurrence": recurrence, "due_minutes": [0], "scope": "portfolio",
                    "check_in": "check-in: ok | slot=portfolio | did=0 | blocked=0",
                    "resource_policy": "declared"}

        # The planner serves exactly one declared hourly slot per binding...
        self.assertEqual(schedule.plan_schedule(binding, {"slots": [row("hourly")]})
                         .recurrence, "hourly")
        # ...and refuses period work by name rather than quietly becoming hourly.
        for period in (declared["reconcile-daily"], declared["review-weekly"]):
            with self.assertRaises(ValueError) as refusal:
                schedule.plan_schedule(binding, {"slots": [row(period)]})
            self.assertIn("only declared hourly due minutes", str(refusal.exception))
        plan = schedule.plan_schedule(binding, {"slots": [row("hourly")]})
        self.assertEqual(plan.to_dict()["native_installation"], "unsupported",
                         "the planner must claim no installation of its own")

        before = tree(self.root)
        self.composed()
        self.assertEqual(tree(self.root), before,
                         "composition wrote state of its own")
        self.assertFalse((self.root / ".otto" / "schedules").exists())
        self.assertFalse((self.root / ".otto" / "schedule.toml").exists())


class SoloRepoTests(FixtureCase):
    """A participating project never schedules a second portfolio Accountant."""

    fixture = SOLO

    def test_receipt_capture_only_activates_the_one_contribution(self) -> None:
        _, composed = self.composed()
        self.assertEqual(composed.inventory.refusals(), ())
        activated = composed.contributions("cost-accounting")
        self.assertEqual([(c.kind, c.id) for c in activated],
                         [("workstreams", "capture-receipts")])
        self.assertEqual([c.kind for c in activated
                          if c.kind in ("roles", "obligations", "extensions")], [])

    def test_no_second_accountant_role_or_obligation_exists(self) -> None:
        workspace, composed = self.composed()
        self.assertEqual(composed.inventory.contributions("roles"), ())
        self.assertEqual(composed.inventory.contributions("obligations"), ())
        self.assertEqual(composed.inventory.contributions("extensions"), ())
        documents = self.documents(workspace, composed)
        self.assertEqual([d.canonical_id for d in documents
                          if d.origin.startswith("pack:")],
                         ["pack:cost-accounting:workstreams/capture-receipts"])

    def test_the_raised_queue_schedules_no_second_portfolio_accountant(self) -> None:
        """§15 on the queue itself: the solo selection raises *nothing*.

        The inventory proof above is not enough — ``_declared_obligations`` read
        every row of the manifest and the declared schedule reached ``otto packs
        status`` anyway, so the queue is what has to be asserted.
        """
        workspace = self.workspace()
        raised = pack_cli._raised_obligations(self.root, workspace.config.packs,
                                              workspace.config)
        self.assertEqual([(item.semantic, item.role, item.state) for item in raised], [])
        status, out, err = self.invoke("packs", "status", "--json")
        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["entries"], [])
        self.assertEqual(payload["held"], [])
        self.assertEqual(payload["escalated"], [])
        self.assertNotIn("reconcile-daily", out)
        self.assertNotIn("review-weekly", out)

    def test_the_pack_is_vendored_but_unselected_is_a_different_thing(self) -> None:
        """Adding the pack without selecting it changes nothing at all."""
        text = (self.root / "otto.toml").read_text(encoding="utf-8")
        without = text.replace(
            '[[packs]]\nid = "cost-accounting"\norigin = "local"\n'
            'path = ".otto/packs/cost-accounting"\nselect = ["capture-receipts"]\n', "")
        self.assertNotEqual(without, text)
        (self.root / "otto.toml").write_text(without, encoding="utf-8")
        workspace, composed = self.composed()
        self.assertEqual(composed.contributions("cost-accounting"), ())
        self.assertFalse([d for d in self.documents(workspace, composed)
                          if d.origin.startswith("pack:")])


#: A pack that declares an obligation whose owner role no contribution provides:
#: the RA's own negative case ("an obligation naming role ``auditor``, never
#: contributed"). It declares no ``contributes.roles`` at all.
AUDIT_ONLY = """version = 1
id = "audit-only"
name = "Audit only"
applies_to = "*"
bindings = []

[[contributes.obligations]]
id = "audit-daily"
role = "auditor"
due = "daily"
clear = "audit-recorded"
"""


class UnboundRoleTests(FixtureCase):
    """Contract §14 ("absent role binding") on the queue: an obligation nobody
    provides a role for is parked ``held`` by name, never routed to nobody."""

    fixture = HUB

    def setUp(self) -> None:
        super().setUp()
        pack = self.root / ".otto" / "packs" / "audit-only"
        pack.mkdir(parents=True)
        (pack / "pack.toml").write_text(AUDIT_ONLY, encoding="utf-8")
        with (self.root / "otto.toml").open("a", encoding="utf-8") as handle:
            handle.write('\n[[packs]]\nid = "audit-only"\norigin = "local"\n'
                         'path = ".otto/packs/audit-only"\n')

    def test_an_uncontributed_role_is_raised_held_by_name(self) -> None:
        workspace = self.workspace()
        raised = pack_cli._raised_obligations(self.root, workspace.config.packs,
                                              workspace.config)
        held = [item for item in raised if item.state == adaptations.HELD]
        self.assertEqual([(item.pack, item.semantic, item.role) for item in held],
                         [("audit-only", "audit-daily", "auditor")])
        # Only the unbound route moves: the packs whose roles *are* contributed
        # raise exactly what they raised before.
        self.assertEqual(sorted((item.pack, item.semantic) for item in raised
                                if item.state != adaptations.HELD),
                         [("cost-accounting", "reconcile-daily"),
                          ("cost-accounting", "review-weekly")])

    def test_the_status_ledger_shows_the_held_route_and_routes_it_to_nobody(self) -> None:
        status, out, err = self.invoke("packs", "status", "--json")
        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["held"],
                         [{"pack": "audit-only", "obligation": "audit-daily",
                           "role": "auditor"}])
        self.assertEqual(sorted(entry["obligation_id"] for entry in payload["entries"]),
                         ["obligation:cost-accounting:reconcile-daily:daily",
                          "obligation:cost-accounting:review-weekly:weekly"])
        self.assertNotIn("audit-daily", json.dumps(payload["entries"]))
        status, out, err = self.invoke("packs", "status")
        self.assertEqual(status, 0, err)
        self.assertIn("held (no contribution provides the named role):", out)
        self.assertIn("audit-only/audit-daily names role 'auditor': not routed", out)


class CommandAndCheckTests(FixtureCase):
    """The declared command runs offline; the declared check reads its result."""

    fixture = HUB

    def setUp(self) -> None:
        super().setUp()
        self.vendored = self.root / ".otto" / "packs" / "cost-accounting"
        (self.root / ".otto" / "trust.toml").write_text(
            "schema = 1\n\n[[grant]]\n"
            'tool = "reconcile"\npack = "cost-accounting"\norigin = "local"\n'
            f'sha256 = "{pack_digest(self.vendored)}"\n'
            f'executable = "{self.vendored / "tools" / "reconcile"}"\n'
            'operations = ["compare-windows", "import-snapshot"]\n', encoding="utf-8")
        self.commit("trust grant")

    def declared_check(self):
        declaration = load_pack(self.vendored)
        (check,) = declared_checks(declaration.contributes, pack=declaration.id)
        return check

    def test_the_command_runs_offline_and_the_check_passes_on_its_result(self) -> None:
        record = ".otto/checks/cost-accounting/freshness.json"
        status, out, err = self.invoke("tool", "reconcile", "compare-windows",
                                       "--input-root", ".", "--out", record, "--json")
        self.assertEqual((status, err), (0, ""), out + err)

        document = json.loads((self.root / record).read_text(encoding="utf-8"))
        self.assertEqual(document["operation"], "compare-windows")
        self.assertEqual(document["counts"],
                         {"receipts": 4, "duplicates_dropped": 1,
                          "separately_billed_retries": 1})
        # The idle estimate is retained as its own visible line, never folded in.
        self.assertEqual(document["totals"]["unmatched_internal_estimates"], "24.00")
        lines = {(line["class"]): line for line in document["lines"]}
        self.assertEqual(lines["gpu-a100-80gb"]["difference"], "0.00")
        self.assertEqual(lines["cpu-fleet"]["difference"], "37.25")
        self.assertEqual(document["totals"]["difference"], "13.25")
        self.assertEqual(document["totals"]["provider_usage"], "599.75")
        # 562.50 of 599.75 explained: the coverage figure the floor reads.
        self.assertEqual(document["score"], 93.8)
        self.assertGreaterEqual(document["score"], FLOOR)

        check = self.declared_check()
        self.assertEqual((check.kind, check.operation, check.floor, check.direction),
                         ("provider_call", "compare-windows", FLOOR, "raise"))
        self.assertEqual(checks.evaluate_document(check, json.dumps(document)), [])

    def test_a_stale_result_fails_the_declared_check(self) -> None:
        check = self.declared_check()
        self.assertEqual(checks.evaluate_document(check, json.dumps({"score": STALE})), [
            f"cost-accounting.freshness: objective_score 70 is below the floor 80 "
            f"[{checks.BELOW_FLOOR}]"])
        self.assertEqual(checks.evaluate_document(check, json.dumps({"timed_out": True})), [
            "cost-accounting.freshness: provider call timed out [timeout]"])


class TwoAnswersTests(FixtureCase):
    """One pack, two unlike workspaces, two different true answers."""

    def answer(self, fixture: str) -> dict:
        return json.loads((FIXTURES / fixture / "bindings" / "cost-accounting"
                           / "answer.json").read_text(encoding="utf-8"))

    def test_both_fixtures_answer_the_same_binding(self) -> None:
        hub, solo = self.answer(HUB), self.answer(SOLO)
        self.assertNotEqual(hub, solo)
        self.assertEqual([d["name"] for d in hub["drivers"]],
                         ["gpu-runpod-hours", "cpu-fleet-hours",
                          "shared-endpoint-capacity"])
        self.assertEqual([d["name"] for d in solo["drivers"]], ["api-calls"])
        self.assertEqual(hub["allocation"]["idle-policy"], "retain-visible")
        self.assertEqual(solo["allocation"]["idle-policy"], "absorb")

    def test_both_answers_satisfy_the_pack_declared_schema(self) -> None:
        (binding,) = load_pack(PACK).bindings
        schema = json.loads((PACK / binding.schema).read_text(encoding="utf-8"))
        for fixture in (HUB, SOLO):
            self.assertEqual(adaptations.validate(self.answer(fixture), schema), (),
                             f"{fixture} does not satisfy {binding.schema}")

    def test_a_false_answer_is_refused_by_the_declared_schema(self) -> None:
        (binding,) = load_pack(PACK).bindings
        schema = json.loads((PACK / binding.schema).read_text(encoding="utf-8"))
        for broken in (
            {k: v for k, v in self.answer(HUB).items() if k != "currency"},
            {**self.answer(HUB),
             "drivers": [{"name": "gpu-runpod-hours", "basis": "guessed"}]},
            {**self.answer(HUB), "currency": "us dollars"},
            {**self.answer(HUB), "period-cap-minutes": 0},
        ):
            self.assertNotEqual(adaptations.validate(broken, schema), (),
                                f"a false answer passed: {broken}")

    def test_the_two_answers_are_byte_distinct_and_workspace_owned(self) -> None:
        hub = FIXTURES / HUB / "bindings" / "cost-accounting" / "answer.json"
        solo = FIXTURES / SOLO / "bindings" / "cost-accounting" / "answer.json"
        self.assertNotEqual(digest_of(hub), digest_of(solo))
        self.assertFalse((PACK / "bindings").exists(),
                         "the pack must not ship an answer of its own")


class FreshCloneTests(FixtureCase):
    """The same bytes compose the same way from a different path."""

    def test_a_fresh_clone_composes_identically(self) -> None:
        _, composed = self.composed()
        first = composed.inventory.digest()
        first_contributions = all_contributions(composed.inventory)

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        clone = Path(temporary.name).resolve() / "b" / "c" / "clone"
        shutil.copytree(self.root, clone)
        shutil.rmtree(clone / ".git", ignore_errors=True)
        workspace = load_workspace(clone, validate_registrations=False)
        again = compose_workspace(clone, workspace)
        self.assertEqual(again.inventory.digest(), first)
        self.assertEqual(all_contributions(again.inventory), first_contributions)
        documents = discover_documents(clone, workspace.config.skills, composed=again)
        self.assertEqual([d.canonical_id for d in documents],
                         [d.canonical_id for d in
                          self.documents(*self.composed())])

    def test_repeated_composition_is_identical(self) -> None:
        first = self.composed()[1].inventory.digest()
        self.assertEqual(self.composed()[1].inventory.digest(), first)




HUB_HEADER = """\
version = 1

[workspace]
name = "acme-digital-hub"
skill_namespace = "acme-hub-"

"""

SELECTION = """\
[[packs]]
id = "delivery"
origin = "git"
repo = "{delivery_repo}"
commit = "{delivery_commit}"
vendor = ".otto/packs/delivery"
sha256 = "{delivery_digest}"

[[packs]]
id = "cost-accounting"
origin = "git"
repo = "{accounting_repo}"
commit = "{accounting_commit}"
vendor = ".otto/packs/cost-accounting"
sha256 = "{accounting_digest}"

[guidance.replacements]
"otto:workstreams/check-in" = "workspace:acme-digital-hub:workstreams/check-in"
"""

#: An unrelated open investigation the workspace owns. No pack transaction may
#: touch it: PK-17 proves a removal keeps evidence and open investigations.
OPEN_FINDINGS = {"findings": [
    {"id": "late-invoice-2026-12-20", "owner": "portfolio-lead", "state": "open",
     "detail": "provider invoiced 2026-12-20 after the period closed"},
]}


class UpgradeAndRemovalTests(unittest.TestCase):
    """A pin bump and a removal touch exactly what they own, in order.

    The two packs are real git repositories, so ``otto packs update`` fetches
    and re-vendors real bytes: no assertion here is made against a rehearsal of
    the transaction. A bump moves the base pack, then the stacked pack, then
    both; a removal releases the stacked pack's bytes and nothing else.
    """

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / "hub"
        shutil.copytree(FIXTURES / HUB, self.root)
        shutil.rmtree(self.root / ".otto" / "packs", ignore_errors=True)
        self.repos = self.base / "repos"
        self.delivery = self.repository("delivery", None)
        self.accounting = self.repository("cost-accounting", PACK)
        self.vendor("delivery", self.delivery.commit)
        self.vendor("cost-accounting", self.accounting.commit)
        self.select(self.delivery.commit, self.accounting.commit)
        (self.root / "bindings" / "delivery").mkdir(parents=True, exist_ok=True)
        (self.root / "bindings" / "delivery" / "answer.json").write_text(
            json.dumps({"pipeline": "delivery"}), encoding="utf-8")
        (self.root / ".otto" / "state").mkdir(parents=True, exist_ok=True)
        (self.root / ".otto" / "state" / "open-findings.json").write_text(
            json.dumps(OPEN_FINDINGS, indent=2) + "\n", encoding="utf-8")
        self.git(self.root, "init", "-q")
        self.commit("fixture")

    # -- fixtures ---------------------------------------------------------- #
    class Repo:
        def __init__(self, path: Path, commit: str) -> None:
            self.path, self.commit = path, commit

    def repository(self, pack_id: str, source: Path | None) -> "UpgradeAndRemovalTests.Repo":
        repo = self.repos / pack_id
        if source is None:
            repo.mkdir(parents=True)
            (repo / "pack.toml").write_text(DELIVERY, encoding="utf-8")
        else:
            shutil.copytree(source, repo)
        self.git(repo, "init", "-q")
        return self.Repo(repo, self.commit_repo(repo, "v1"))

    def commit_repo(self, repo: Path, message: str) -> str:
        self.git(repo, "add", "-f", "-A")
        self.git(repo, "commit", "-q", "--allow-empty", "-m", message)
        return self.git(repo, "rev-parse", "HEAD")

    def bump(self, repo: "UpgradeAndRemovalTests.Repo", message: str) -> str:
        """A real candidate commit: the tree the next pin moves to."""
        readme = repo.path / "README.md"
        if not readme.exists():
            readme.write_text("---\ndescription: The delivery base pack this "
                              "repository pins, and what it holds.\n---\n\n"
                              "# Delivery\n", encoding="utf-8")
        readme.write_text(readme.read_text(encoding="utf-8")
                          + f"\nBumped: {message}\n", encoding="utf-8")
        notes = repo.path / "notes"
        notes.mkdir(exist_ok=True)
        (notes / "changelog.md").write_text(
            "---\ndescription: Why this pack moved and what the pin now "
            "names.\n---\n\n# Changelog\n\n%s\n" % message, encoding="utf-8")
        repo.commit = self.commit_repo(repo.path, message)
        return repo.commit

    def vendor(self, pack_id: str, commit: str) -> None:
        target = self.root / ".otto" / "packs" / pack_id
        shutil.copytree(self.repos / pack_id, target,
                        ignore=shutil.ignore_patterns(".git"))

    def vendored_digest(self, pack_id: str) -> str:
        return pack_digest(self.root / ".otto" / "packs" / pack_id)

    def select(self, delivery: str, accounting: str) -> None:
        text = (HUB_HEADER
                + SELECTION.format(
                    delivery_repo=self.repos / "delivery", delivery_commit=delivery,
                    delivery_digest=self.vendored_digest("delivery"),
                    accounting_repo=self.repos / "cost-accounting",
                    accounting_commit=accounting,
                    accounting_digest=self.vendored_digest("cost-accounting")))
        (self.root / "otto.toml").write_text(text, encoding="utf-8")

    # -- git --------------------------------------------------------------- #
    def git(self, root: Path, *argv: str) -> str:
        return subprocess.run(
            ("git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t",
             *argv), check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message: str) -> None:
        self.git(self.root, "add", "-f", "-A")
        self.git(self.root, "commit", "-q", "--allow-empty", "-m", message)
        self.git(self.root, "update-ref", "refs/remotes/origin/main",
                 self.git(self.root, "rev-parse", "HEAD"))

    # -- assertions -------------------------------------------------------- #
    def invoke(self, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), quiet_children():
            status = main(["--root", str(self.root), *argv])
        return status, out.getvalue(), err.getvalue()

    def pinned(self, pack_id: str) -> str:
        workspace = load_workspace(self.root, validate_registrations=False)
        (selection,) = [p for p in workspace.config.packs if p.id == pack_id]
        return selection.commit

    def test_a_bump_moves_the_base_then_the_stacked_pack_then_both(self) -> None:
        survivors = {path: digest for path, digest in tree(self.root).items()
                     if path.startswith(("bindings/", "cost/", "agent/", ".otto/state/"))}
        delivery_digest = pack_digest(self.root / ".otto" / "packs" / "delivery")

        # 1. the base pack moves; the stacked pack does not.
        second = self.bump(self.delivery, "delivery v2")
        status, out, err = self.invoke("packs", "update", "delivery",
                                       "--commit", second, "--apply", "--json")
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(self.pinned("delivery"), second)
        self.assertNotEqual(pack_digest(self.root / ".otto" / "packs" / "delivery"),
                            delivery_digest)
        self.assertEqual(self.pinned("cost-accounting"), self.accounting.commit)

        # 2. the stacked pack moves; the base pack does not.
        base_digest = pack_digest(self.root / ".otto" / "packs" / "delivery")
        third = self.bump(self.accounting, "cost-accounting v2")
        status, out, err = self.invoke("packs", "update", "cost-accounting",
                                       "--commit", third, "--apply", "--json")
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(self.pinned("cost-accounting"), third)
        self.assertEqual(pack_digest(self.root / ".otto" / "packs" / "delivery"),
                         base_digest)

        # 3. both move, one pack per run, and nothing the workspace owns moves.
        fourth = self.bump(self.delivery, "delivery v3")
        fifth = self.bump(self.accounting, "cost-accounting v3")
        for pack_id, commit in (("delivery", fourth), ("cost-accounting", fifth)):
            status, out, err = self.invoke("packs", "update", pack_id,
                                           "--commit", commit, "--apply", "--json")
            self.assertEqual((status, err), (0, ""), out + err)
            self.assertEqual(self.pinned(pack_id), commit)
        self.assertEqual({path: digest for path, digest in tree(self.root).items()
                          if path in survivors}, survivors,
                         "a pin bump moved bytes the workspace owns")

    def test_only_the_affected_binding_becomes_due(self) -> None:
        before = {pack_id: pack_digest(self.root / ".otto" / "packs" / pack_id)
                  for pack_id in ("delivery", "cost-accounting")}
        recorded = [adaptations.Input(name=f"pack:{pack_id}", digest=digest)
                    for pack_id, digest in before.items()]
        self.bump(self.accounting, "cost-accounting v2")
        status, out, err = self.invoke("packs", "update", "cost-accounting",
                                       "--commit", self.accounting.commit,
                                       "--apply", "--json")
        self.assertEqual((status, err), (0, ""), out + err)
        # The recorded input names carry their class (contract §6), so the
        # detector is fed the same keys the pass recorded.
        current = {f"pack:{pack_id}": pack_digest(self.root / ".otto" / "packs" / pack_id)
                   for pack_id in before}
        self.assertEqual(current["pack:delivery"], before["delivery"])
        self.assertEqual(adaptations.changed_inputs(recorded, current),
                         ("pack:cost-accounting",))
        # The unselected pack still contributes nothing, before or after.
        workspace = load_workspace(self.root, validate_registrations=False)
        composed = compose_workspace(self.root, workspace)
        self.assertEqual(composed.inventory.refusals(), ())

    def test_removal_releases_only_the_packs_own_bytes(self) -> None:
        survivors = {path: digest for path, digest in tree(self.root).items()
                     if path.startswith(("bindings/", "cost/", "agent/", ".otto/state/"))}
        delivery_digest = pack_digest(self.root / ".otto" / "packs" / "delivery")

        status, out, err = self.invoke("packs", "remove", "cost-accounting",
                                       "--apply", "--json")
        self.assertEqual((status, err), (0, ""), out + err)

        workspace = load_workspace(self.root, validate_registrations=False)
        self.assertNotIn("cost-accounting", [p.id for p in workspace.config.packs])
        self.assertFalse((self.root / ".otto" / "packs" / "cost-accounting").exists())
        self.assertEqual(pack_digest(self.root / ".otto" / "packs" / "delivery"),
                         delivery_digest)
        self.assertEqual({path: digest for path, digest in tree(self.root).items()
                          if path in survivors}, survivors,
                         "a removal deleted or rewrote workspace-owned bytes")
        self.assertEqual(json.loads((self.root / ".otto" / "state"
                                     / "open-findings.json").read_text()), OPEN_FINDINGS)
        # The workspace's own check-in procedure is still the effective one.
        composed = compose_workspace(self.root, workspace)
        documents = discover_documents(self.root, workspace.config.skills,
                                       composed=composed)
        (check_in,) = [d for d in documents
                       if d.canonical_id == "workspace:acme-digital-hub:workstreams/check-in"]
        self.assertEqual(check_in.replaces, "otto:workstreams/check-in")
        self.assertEqual([c for c in composed.inventory.contributions("extensions")
                          if c.pack == "cost-accounting"], [])


if __name__ == "__main__":
    unittest.main()
