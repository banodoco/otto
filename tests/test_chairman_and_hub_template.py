"""The Chairman role and the Hub organisation template land with proof.

Four blocking fixes this file proves:

1. ``hub`` is registered in the shipped catalogue, so ``otto new --template``
   ``hub`` composes a portfolio control plane — workspace, channel, schedule
   and protocol declarations — and the created workspace passes ``otto check``;
2. the ``Chairman`` role and its operational guide resolve through the same
   guidance reader every other role uses, and keep host-local authority (owner
   login, inbox identity, alert destinations, fleet ceilings) out of the
   agent-writable Git tree;
3. the packaged Lead role carries the escalation link, so an Otto, AWS or
   shared-machinery bug is reported upward instead of patched locally.
4. the ``Chairman`` role carries the communication funnel and triage rubric —
   three upward tiers, a closed-loop downward relay, skip-level ground truth
   and a measurable altitude guardrail — written in generic role language, so
   the packaged page names no owner, workspace or private host.
"""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

import json
import re
from pathlib import Path
import tempfile
import tomllib
import unittest

from otto import cli, templates
from otto.config import load_workspace
from otto.markdown import section
from otto.records import load_records
from otto.skills import SkillConfig
from otto.skills.documents import discover_documents

CHAIRMAN_ROLE = "otto:roles/chairman"
CHAIRMAN_GUIDE = "otto:workstreams/chairman-meta-checkin"
LEADER_ROLE = "otto:roles/leader"
HUB_FRAGMENT = "templates/hub/declarations.toml"
HUB_KINDS = ("workspace", "channel", "schedule", "protocol", "role")
# The eight facts one hub workspace record carries about one repository.
WORKSPACE_FIELDS = ("Repository", "Otto root", "Otto pin", "Lead board",
                    "Lead host", "Active releases", "Lanes", "Projects")
WORKSPACE_TEMPLATE = "workspaces/templates/workspace.md"
# The hub's role list, and the one guidance identity each roster record reads.
HUB_ROLES = {"chairman": "otto:roles/chairman", "leader": "otto:roles/leader",
             "orchestrator": "otto:roles/orchestrator", "manager": "otto:roles/manager",
             "worker": "otto:roles/worker"}
# Host-local authority may never be declared in the agent-writable tree.
HOST_AUTHORITY = ("owner_login", "inbox", "alert", "ceiling", "credential")
FUNNEL_SECTION = "Communication funnel and triage rubric"
# The three upward postures, as the rubric names them.
FUNNEL_TIERS = ("`ACT SILENTLY`", "`BATCH IN DIGEST`", "`INTERRUPT NOW`")
# Package guidance is generic: it names no owner, workspace or private host.
PRIVATE_NOUNS = ("peteromallet", "astrid", "2nd-renaissance-man", "runpod",
                 "modal", "otto-hub", "3h")


def package_config():
    return SkillConfig("otto-", Path("guidance"), Path(".generated/skills"))


class ChairmanAndHubTemplateTests(unittest.TestCase):
    def command(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(map(str, args)))
        self.assertEqual(code, status, (args, err.getvalue(), out.getvalue()[:800]))
        return err.getvalue() or out.getvalue()

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outer = Path(scratch.name).resolve()
        self.package = Path(templates.PACKAGE_ROOT)

    def hub(self, name="hub"):
        root = self.outer / name
        self.command("new", root, "--template", "hub")
        return root

    def inventory(self):
        config = package_config()
        return {document.canonical_id: document
                for document in discover_documents(self.package, config)}

    def test_catalogue_registers_hub_and_refuses_an_unknown_name(self):
        self.assertIn("hub", templates.ORGANISATION_CATALOGUE)
        selection = templates.organisation_selection("hub")
        self.assertEqual(selection.version, "1")
        self.assertRegex(selection.sha256, "^[0-9a-f]{64}$")
        # An earlier pin resolves against the shipped description, never
        # against arbitrary package bytes.
        self.assertEqual(templates.organisation_bundle("hub", version="1").entry,
                         templates.organisation_templates()["hub"])
        # The shipped choices are named back to the caller, so a typo is not a
        # silent fall back to no organisation.
        error = self.command("new", self.outer / "ghost", "--template", "absent", status=1)
        self.assertIn("hub", error)

    def test_new_hub_workspace_passes_check_and_declares_its_records(self):
        root = self.hub()
        self.command("--root", root, "check")
        workspace = load_workspace(root)
        self.assertEqual(workspace.config.organisation, templates.organisation_selection("hub"))

        # The declared control plane is written, never dropped to a skeleton.
        kinds = {kind.name for kind in workspace.record_kinds}
        self.assertLessEqual({"vision", "gap", "project", *HUB_KINDS}, kinds)
        declaration = tomllib.loads((root / "otto.toml").read_text(encoding="utf-8"))
        for kind in HUB_KINDS:
            self.assertEqual(declaration["kinds"][kind]["name"], kind + "s")
            self.assertEqual(declaration["kinds"][kind]["files"], [f"{kind}s/*.md"])

        # A Hub reads declarations; it does not carry a release train.
        self.assertFalse((root / "pipelines").exists())
        self.command("--root", root, "skills", "build")
        self.command("--root", root, "check")

    def test_workspace_record_template_is_accepted_and_incomplete_records_refused(self):
        root = self.hub("records")
        template = root / WORKSPACE_TEMPLATE
        self.assertTrue(template.is_file(), WORKSPACE_TEMPLATE)
        declaration = tomllib.loads((root / "otto.toml").read_text(encoding="utf-8"))
        fields = declaration["kinds"]["workspace"]["fields"]
        self.assertEqual(tuple(fields), WORKSPACE_FIELDS)
        for name, field in fields.items():
            self.assertEqual(field["type"], "text", name)
            self.assertTrue(field["required"], name)

        # The authored template becomes a real record once it is given a
        # repository name, and every declared field is read back from it.
        record = root / "workspaces/otto-hub.md"
        record.write_text(template.read_text(encoding="utf-8").replace(
            "# Repository name", "# otto-hub"), encoding="utf-8")
        self.command("--root", root, "check")
        captured = {str(item.ref): item for item in load_records(load_workspace(root)).records}
        self.assertIn("workspace:otto-hub", captured)
        self.assertEqual(set(captured["workspace:otto-hub"].fields), set(WORKSPACE_FIELDS))

        # A dropped field is refused, never silently treated as absent.
        record.write_text(record.read_text(encoding="utf-8").replace(
            "**Otto pin:** v0.0.0\n\n", ""), encoding="utf-8")
        refusal = self.command("--root", root, "check", status=1)
        self.assertIn("Otto pin", refusal)

    def test_hub_role_list_includes_the_chairman_and_every_guidance_resolves(self):
        root = self.hub("roster")
        declaration = tomllib.loads((root / "otto.toml").read_text(encoding="utf-8"))
        self.assertEqual(declaration["kinds"]["role"]["files"], ["roles/*.md"])
        self.assertEqual(declaration["kinds"]["role"]["fields"]["Scope"]["one_of"],
                         ["workspace", "release", "lane", "project"])

        roster = {path.stem: path for path in (root / "roles").glob("*.md")}
        self.assertEqual(sorted(roster), sorted(HUB_ROLES))
        # Chairman is a first-class entry in the hub's role list, not an
        # undocumented extra, and it names the package role as its one home.
        chairman = roster["chairman"].read_text(encoding="utf-8")
        self.assertIn("**Role:** Chairman", chairman)
        self.assertIn("**Scope:** workspace", chairman)
        self.assertIn(f"**Guidance:** {HUB_ROLES['chairman']}", chairman)

        # Every roster entry names its guidance identity and resolves through
        # the same reader as any other role.
        for role, identity in HUB_ROLES.items():
            self.assertIn(f"**Guidance:** {identity}", roster[role].read_text(encoding="utf-8"))
            self.assertIn(identity.rsplit("/", 1)[-1].capitalize(),
                          self.command("--root", root, "guidance", "show", identity))
        self.command("--root", root, "check")

    def test_hub_declaration_keeps_host_authority_out_of_the_git_tree(self):
        text = (self.package / HUB_FRAGMENT).read_text(encoding="utf-8")
        declaration = tomllib.loads(text)
        self.assertEqual(sorted(declaration), ["kinds"])
        self.assertEqual(sorted(declaration["kinds"]), sorted(HUB_KINDS))
        for name, kind in declaration["kinds"].items():
            self.assertRegex(name, r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
            # A workspace-relative Git glob, never a host path or a bound
            # identity: the declaration may not reach outside its own tree.
            expected = ["fields", "files", "name"] if "fields" in kind else ["files", "name"]
            self.assertEqual(sorted(kind), expected)
            for pattern in kind["files"]:
                self.assertFalse(pattern.startswith(("/", "~")) or ".." in pattern)
        # Exactly the two record shapes carry declared fields.
        self.assertEqual(sorted(name for name, kind in declaration["kinds"].items()
                                if "fields" in kind), ["role", "workspace"])
        # Host-local authority is named only to record that it is excluded; no
        # declaration key or value may carry it.
        declared = json.dumps(declaration, sort_keys=True).casefold()
        for forbidden in HOST_AUTHORITY:
            self.assertNotIn(forbidden, declared)
        self.assertIn("outside the agent-writable Git tree", text)

    def test_chairman_role_and_guide_resolve_through_guidance(self):
        root = self.hub("resolve")
        role = self.command("--root", root, "guidance", "show", CHAIRMAN_ROLE)
        self.assertIn("Chairman", role)
        guide = self.command("--root", root, "guidance", "show", CHAIRMAN_GUIDE)
        self.assertIn("Chairman meta check-in", guide)

        documents = self.inventory()
        role_document = documents[CHAIRMAN_ROLE]
        self.assertEqual((role_document.kind, role_document.owner, role_document.skill),
                         ("role", "chairman", True))
        guide_document = documents[CHAIRMAN_GUIDE]
        self.assertEqual(guide_document.kind, "workstream")
        self.assertEqual(guide_document.applies_to, ("chairman",))
        self.assertEqual(guide_document.parent_id, "otto:workstreams/coordination")

    def test_chairman_role_keeps_its_non_owner_boundary_and_machine_evidence(self):
        documents = self.inventory()
        role = documents[CHAIRMAN_ROLE]
        self.assertIn("not the owner", role.body)
        authority = section(role.body, "Authority")
        for withheld in ("spend", "publish", "hold", "mandate"):
            self.assertIn(withheld, authority)
        guide = documents[CHAIRMAN_GUIDE]
        self.assertIn("machine", guide.body.casefold())
        self.assertIn("dispatcher", guide.body.casefold())

    def test_leader_role_reports_machinery_bugs_to_the_chairman(self):
        text = (self.package / "guidance/roles/leader.md").read_text(encoding="utf-8")
        self.assertIn("## Machinery and shared bugs", text)
        self.assertIn("Chairman", text)
        self.assertIn("(../workstreams/chairman-meta-checkin.md#intake)", text)
        # The escalation resolves as authored, not as a dangling reference.
        self.assertTrue((self.package / "guidance/workstreams/chairman-meta-checkin.md").is_file())
        self.assertIn("Machinery and shared bugs", self.inventory()[LEADER_ROLE].body)

    def test_chairman_funnel_rubric_states_every_tier_and_trigger(self):
        rubric = section(self.inventory()[CHAIRMAN_ROLE].body, FUNNEL_SECTION)
        for tier in FUNNEL_TIERS:
            self.assertIn(tier, rubric)
        # Tier 1 is an enumerated ledger, never a general permission, and the
        # fix still notifies the Lead whose repository behaviour it changes.
        self.assertIn("standing-permission ledger", rubric)
        self.assertIn("an act that is not written there is not Tier 1", rubric)
        self.assertIn("changes a Lead's repository behaviour", rubric)
        # Tier 2 is pulled on the declared cadence and never blocks the run.
        self.assertIn("clear default", rubric)
        self.assertIn("declared cadence", rubric)
        self.assertIn("never blocks the portfolio", rubric)
        # Tier 3 lists exactly six triggers, and every interrupt carries the
        # four parts that let the owner answer in one read.
        self.assertEqual(re.findall(r"(?m)^ {4}(\d)\. ", rubric),
                         [str(number) for number in range(1, 7)])
        for trigger in ("new spend, capacity or a fleet ceiling",
                        "a release freeze, cut or publication",
                        "irreversible security, data or external-visible action",
                        "changes a user-visible highlight",
                        "deadlocked tie between two Leads",
                        "contradicts earlier owner direction"):
            self.assertIn(trigger, rubric)
        for part in ("**options**", "**Chairman's recommendation**",
                     "**response deadline**",
                     "**default that takes effect if the owner stays silent**"):
            self.assertIn(part, rubric)
        # A Lead's own escalation is never suppressed, only annotated.
        self.assertIn("never downgrades", rubric)
        self.assertIn("annotate one with a recommendation", rubric)

    def test_chairman_relay_is_closed_loop_and_altitude_stays_measurable(self):
        rubric = section(self.inventory()[CHAIRMAN_ROLE].body, FUNNEL_SECTION)
        # Downward: verbatim words, a separate interpretation, a read-back.
        for part in ("verbatim original text, with a source link",
                     "operational interpretation",
                     "Lead read-back"):
            self.assertIn(part, rubric)
        self.assertIn("checks against the instruction's intent", rubric)
        # Skip-level decisions are ground truth, and a collision is surfaced
        # without re-opening the product call.
        self.assertIn("skip-level", rubric)
        self.assertIn("never re-litigates them", rubric)
        self.assertIn("spend ceiling, a security invariant", rubric)
        self.assertIn("Tier 3 item", rubric)
        # Altitude: a pull-down signal becomes one seam to fix, not a habit.
        self.assertIn("merge-bot", rubric)
        self.assertIn("Lead-merge or repository-mediation pulls in a week", rubric)
        self.assertIn("role seam to fix once", rubric)

    def test_chairman_role_page_names_no_owner_or_private_noun(self):
        page = (self.package / "guidance/roles/chairman.md").read_text(encoding="utf-8")
        for noun in PRIVATE_NOUNS:
            self.assertNotIn(noun, page.casefold())
        # The rubric reads its slots from the hub declaration instead of
        # naming a workspace, a host or a cadence of its own.
        rubric = section(self.inventory()[CHAIRMAN_ROLE].body, FUNNEL_SECTION)
        for slot in ("standing-permission ledger", "notification protocol",
                     "declared cadence",
                     "../../templates/hub/declarations.toml"):
            self.assertIn(slot, rubric)
        self.assertIn("never hardcoded here", rubric)


if __name__ == "__main__":
    unittest.main()
