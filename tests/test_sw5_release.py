"""SW-5 source fixtures. No remote, publication, worker or consumer checkout."""
from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from otto import checks, transitions
from otto.config import load_workspace
from otto.declarations import DecisionEvidence, StateRead
from otto.delivery import RESOURCES, _new_records
from otto.delivery_guards import _graph
from otto.dispatch_types import TaskState
from otto.ids import RecordRef
from otto.records import load_records
from otto.templates import create_project


CONFIG = """version = 1
[workspace]
name = "fixture"
skill_namespace = "fixture-"
[kinds.project]
name = "projects"
folder = "projects"
[adapters]
module = "binding.py"
[transitions]
register = "commands"
[checks]
register = "checks"
"""

BINDING = '''
from otto.delivery import software_release_transitions
from otto.delivery_guards import publication_identity_errors, software_release_checks

def commands(workspace):
    return software_release_transitions(workspace, evidence="local:observe",
                                        publication="local:verify")

def checks(workspace):
    return software_release_checks(workspace, evidence="local:observe")

def observe(ref):
    return decisions[ref]

def verify(ref, cut, receipt):
    identity = published.get((ref, cut, receipt))
    if identity is None:
        return False
    return not publication_identity_errors(dict(expected, commit=cut), identity)

decisions = {}
published = {}
expected = {}
'''

# Otto's named publication binding: the exact tag, commit, artifact and installed
# identity the release record's cut must publish. The local `verify` above is the
# named checker the release transition invokes; a bare boolean is not enough.
REF = RecordRef("release", "winter")
CUT = "a" * 40
RECEIPT = "https://example.org/publications/winter"
DECISION = "https://example.org/decisions/owner-7"
VERSION = "0.4.0"
EXPECTED = {"version": VERSION, "commit": CUT, "artifact": "b" * 64, "installed": "c" * 64}
PUBLISHED = {"version": VERSION, "commit": CUT, "tag": "v" + VERSION,
             "artifact": EXPECTED["artifact"], "installed": EXPECTED["installed"],
             "receipt": RECEIPT, "decision": DECISION}

CARRY = ("| task:client/T-2 | release:winter | release:17 | decision-7 | proof-8 | "
         "Finish import | branch@abc123 | 1 of 1 | accepted-9 |")
BAR = "| source | export | lead | pass |\n| installed | journey | receiver | pass |"
PASSING_BAR = ("| source | candidate-build | lead | pass |\n"
               "| source | installed-package | receiver | pass |")
TASKS = ("| T-1 Export | N | — | client | export | [x] [MERGED](https://example.org/1) |\n"
         "| T-2 Import | S | T-1 | client | import | [ ] |")


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.repo / "nested"
        self.git("init", "-q")
        (self.root / "projects").mkdir(parents=True)
        (self.root / "pipelines").mkdir()
        (self.root / "pipelines/delivery.toml").write_bytes((RESOURCES / "delivery.toml").read_bytes())
        (self.root / "otto.toml").write_text(CONFIG + (RESOURCES / "declarations.toml").read_text())
        (self.root / "binding.py").write_text(BINDING)
        create_project(load_workspace(self.root), "client")
        self.tasks = self.root / "projects/client/tasks.md"
        self.tasks.write_text(self.tasks.read_text().replace("| | | | | | |", TASKS))
        workspace = load_workspace(self.root)
        _, files = _new_records(workspace, load_records(workspace), self.repo / "stage",
                                REF, RecordRef("lane", "apps"), (RecordRef("project", "client"),),
                                software_release=True)
        self.release = self.root / "releases/winter.md"
        self.next = self.root / "releases/17.md"
        for path, content in files.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(content.replace(b"**Status:** queued", b"**Status:** closed"))
        draft = self.release.read_text()
        for field, value in (("Commitment", "Export documents"), ("Cut line", "Owner defers import"),
                             ("Cut", CUT), ("Decision", "owner-7"), ("Publication receipt", RECEIPT)):
            draft = draft.replace(f"**{field}:** pending", f"**{field}:** {value}")
        self.draft = (draft.replace("\n\n## Carried work", "\n" + BAR + "\n\n## Carried work")
                      .replace("\n\n## Final record", "\n" + CARRY + "\n\n## Final record"))
        self.release.write_text(self.draft)
        self.next.write_text("# Next\n\n**Status:** queued\n\n**Record state:** Draft\n\n"
                             "## Carried work\n" + self.draft.split("## Carried work\n")[1]
                             .split("## Final record")[0])
        self.base = self.snapshot()
        self.workspace = load_workspace(self.root)
        self.final = self.draft.replace("**Record state:** Draft", "**Record state:** Final")
        self.values = dict(
            subject=REF, purpose="release-final", decision=DecisionEvidence("owner-7"),
            actor="owner:alice", allowed=["owner:alice"],
            approved_sha256=sha256(self.final.encode()).hexdigest(),
            allocation={"project:client": ("lane:apps", {"task:client/T-1", "task:client/T-2"})},
            tasks={"task:client/T-1": TaskState("task:client/T-1", lifecycle="done",
                                               terminal_evidence="https://example.org/1"),
                   "task:client/T-2": TaskState("task:client/T-2")},
            bar={}, identities={}, packets={})
        for gate, claim, receiver in (("source", "export", "lead"), ("installed", "journey", "receiver")):
            identity = dict(release=str(REF), gate=gate, cut=CUT)
            proof = dict(claim=claim, receiver=receiver, identity=identity, verdict="pass",
                         result="one pass", proof_kind="command", proof="run " + claim,
                         observations=1, exit=0, receipt="https://example.org/run/" + gate)
            self.values["bar"][gate] = {claim: (receiver, "pass")}
            self.values["identities"][gate] = identity
            self.values["packets"][gate] = dict(identity=identity, claims=[proof])
        self.workspace._module.decisions[REF] = StateRead(self.values)
        # The release's own declared identity; the named checker verifies the
        # independently supplied receipt against it, not against itself.
        self.workspace._module.expected.update(EXPECTED)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def snapshot(self):
        # Only unreferenced base objects in the disposable fixture, no branch updates.
        self.git("add", "nested")
        return self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                        "commit-tree", self.git("write-tree"), "-m", "base")

    def invoke(self, name="release-finalize", dry_run=False, ref=REF):
        return transitions.invoke(self.workspace, name, ["--base", self.base, "--release", str(ref)],
                                  dry_run=dry_run)

    def check(self, workspace=None):
        workspace = workspace or self.workspace
        registry = checks.workspace_registry(workspace)
        entry = next(c for c in registry if c.id == "release-final")
        return entry.run(checks.Context(self.root, base=self.base))

    def finalize(self):
        receipt = self.invoke()
        self.assertTrue(receipt.ok, receipt)
        self.assertEqual(receipt.changed, ("releases/winter.md",))
        self.assertEqual(self.release.read_text(), self.final)

    def test_final_and_later_publication_preserve_carry_and_custody(self):
        before = self.tasks.read_bytes()
        preview = self.invoke(dry_run=True)
        self.assertTrue(preview.ok, preview)
        self.assertEqual(len(preview.planned_changes), 1)
        self.assertEqual(self.release.read_text(), self.draft)
        self.finalize()
        self.assertEqual(self.check(), [])
        self.assertFalse(self.invoke("release-publication").ok)
        self.base = self.snapshot()
        self.assertFalse(self.invoke().ok)
        self.assertFalse(self.invoke("release-publication").ok)
        self.workspace._module.published[REF, CUT, RECEIPT] = dict(PUBLISHED)
        receipt = self.invoke("release-publication")
        self.assertTrue(receipt.ok, receipt)
        self.assertEqual(receipt.changed, ())
        self.assertEqual(self.release.read_text(), self.final)
        self.assertIn(CARRY, self.final)
        self.assertIn(CARRY, self.next.read_text())
        self.assertEqual(before, self.tasks.read_bytes())
        self.assertEqual(self.check(), [])
        self.next.write_text(self.next.read_text().replace(CARRY, ""))
        self.assertIn("incoming carry", str(self.check()))

    def test_publication_identity_refuses_a_mismatched_receipt(self):
        """The named checker refuses a mismatched tag, artifact and installation."""
        self.finalize()
        self.base = self.snapshot()
        key = (REF, CUT, RECEIPT)
        for field, wrong in (("tag", "v9.9.9"),
                             ("artifact", "d" * 64),
                             ("installed", "e" * 64),
                             ("commit", "f" * 40),
                             ("receipt", "http://insecure.example.org/pub"),
                             ("decision", "not-a-receipt")):
            self.workspace._module.published[key] = dict(PUBLISHED, **{field: wrong})
            refused = self.invoke("release-publication")
            self.assertFalse(refused.ok, field)
            self.assertIn("verify the publication receipt", str(refused))
        self.workspace._module.published[key] = dict(PUBLISHED)
        self.assertTrue(self.invoke("release-publication").ok)

    def test_numbered_release_binds_independently_pinned_components(self):
        ref = RecordRef("release", "16")
        pins = {"app": "a" * 40, "agent": "b" * 40, "runtime": "c" * 40}
        cut = " ".join(f"{name}@{pin}" for name, pin in pins.items())
        release = self.release.with_name("16.md")
        self.release.rename(release)
        draft = self.draft.replace("winter", "16").replace(CUT, cut)
        release.write_text(draft)
        self.next.write_text(self.next.read_text().replace("release:winter", "release:16"))
        self.base = self.snapshot()
        self.workspace = load_workspace(self.root)
        final = draft.replace("**Record state:** Draft", "**Record state:** Final")
        self.values.update(subject=ref, approved_sha256=sha256(final.encode()).hexdigest())
        for identity in self.values["identities"].values():
            identity.update(release=str(ref), cut=cut)
        self.workspace._module.decisions[ref] = StateRead(self.values)
        self.assertTrue(self.invoke(ref=ref).ok)
        self.assertEqual(release.read_text(), final)
        self.assertEqual(self.check(), [])

    def test_base_refuses_edits_demotions_deletion_and_rename(self):
        self.finalize()
        self.base = self.snapshot()
        for content in (self.final + " ", self.draft, self.final.replace("\n", "\r\n")):
            self.release.write_bytes(content.encode())
            self.assertIn("immutable Final", str(self.check()))
        self.release.unlink()
        self.assertIn("immutable Final", str(self.check(load_workspace(self.root))))
        (self.root / "releases/renamed.md").write_text(self.final)
        self.assertIn("immutable Final", str(self.check(load_workspace(self.root))))

    def test_hand_written_final_and_stale_authority(self):
        self.release.write_text(self.final + "Changed after approval\n")
        self.assertIn("approval", str(self.check()))
        self.release.write_text(self.draft)
        self.values["actor"] = "lead:bob"
        self.assertIn("approval", str(self.invoke()))
        self.values["actor"] = "owner:alice"
        self.values["decision"] = DecisionEvidence("owner-7", found=False)
        self.assertIn("approval", str(self.invoke()))
        self.assertEqual(self.release.read_text(), self.draft)

    def test_stale_cut_missing_claim_and_wrong_allocation(self):
        identity = self.values["identities"]["source"]
        identity["cut"] = "b" * 40
        self.assertIn("stale cut", str(self.invoke()))
        identity["cut"] = CUT
        self.values["packets"]["installed"]["claims"].clear()
        self.assertIn("missing qualification evidence", str(self.invoke()))
        self.values["allocation"].clear()
        self.assertIn("approved allocation", str(self.invoke()))
        self.assertEqual(self.release.read_text(), self.draft)

    def test_carry_requires_receiving_evidence_and_unexplained_work_blocks(self):
        incoming = self.next.read_text()
        self.next.write_text(incoming.replace("1 of 1", "0 of 1"))
        self.assertIn("incoming carry", str(self.invoke()))
        self.next.write_text(incoming.replace(CARRY, ""))
        self.assertIn("incoming carry", str(self.invoke()))
        self.release.write_text(self.draft.replace(CARRY, ""))
        self.values["approved_sha256"] = sha256(self.final.replace(CARRY, "").encode()).hexdigest()
        self.assertIn("missing terminal evidence or carry", str(self.invoke()))

    def test_base_enumeration_survives_candidate_discovery_change(self):
        self.finalize()
        self.base = self.snapshot()
        config = self.root / "otto.toml"
        config.write_text(config.read_text().replace("releases/[a-z0-9]*.md", "releases/17.md"))
        self.assertIn("immutable Final", str(self.check(load_workspace(self.root))))

    def test_delivery_selection_and_required_package_checks(self):
        names = {entry.name for entry in transitions.workspace_registry(self.workspace)}
        self.assertTrue({"delivery-ready", "delivery-completion", "delivery-qualification",
                         "release-finalize", "release-publication"} <= names)
        entries = checks.workspace_registry(self.workspace)
        policy = next(c for c in entries if c.id == "delivery-qualification-policy")
        # The generated release authors `Milestone`; the packaged preflight reads
        # the unchanged record directly and refuses the missing mandatory claims.
        self.assertIn("| Milestone | Claim | Receiver | Requirement |", self.draft)
        self.assertIn("missing required candidate-build", str(policy.run(checks.Context(self.root))))
        # The `Gate` spelling the packaged header names is read the same way.
        self.release.write_text(self.draft.replace("Milestone | Claim", "Gate | Claim"))
        self.assertIn("missing required candidate-build", str(policy.run(checks.Context(self.root))))
        # A complete bar under either spelling passes, so the shared mapping
        # never refuses a well-formed qualification table.
        self.release.write_text(self.draft.replace(BAR, PASSING_BAR))
        self.assertEqual(policy.run(checks.Context(self.root)), [])
        self.release.write_text(self.draft)
        (self.root / "pipelines/delivery.toml").unlink()
        self.assertIn("packaged delivery guards", str(self.invoke()))
        self.assertEqual(self.release.read_text(), self.draft)

    def test_whole_project_to_backlog_has_no_receiving_release(self):
        backlog = CARRY.replace("task:client/T-2", "project:client").replace("release:17", "backlog")
        self.next.write_text(self.next.read_text().replace(CARRY, ""))
        self.release.write_text(self.draft.replace(CARRY, backlog))
        self.final = self.final.replace(CARRY, backlog)
        self.values["approved_sha256"] = sha256(self.final.encode()).hexdigest()
        self.finalize()
        self.assertEqual(self.check(), [])

    def test_writer_refuses_an_intervening_edit(self):
        def observe(ref):
            self.release.write_text(self.draft + "Late edit\n")
            return StateRead(self.values)

        self.workspace._module.observe = observe
        result = self.invoke()
        self.assertFalse(result.ok)
        self.assertIn("expected previous content", str(result))
        self.assertEqual(self.release.read_text(), self.draft + "Late edit\n")

    def graph(self):
        return _graph(load_workspace(self.root))

    def test_one_sided_carry_fails_the_default_invariants(self):
        """The atomic carry PR must move both releases in the same change."""
        from otto.delivery_guards import _carry_invariants

        # Drop the receiving release's incoming row, leaving the sending side
        # alone exactly as a half-applied carry would.
        self.next.write_text(self.next.read_text().replace(CARRY, ""))
        workspace = load_workspace(self.root)
        with self.assertRaisesRegex(ValueError, "reconcile outgoing and incoming carry"):
            _carry_invariants(workspace, *self.graph())
        # Restoring both sides reconciles cleanly, with no residue.
        header = ("| Item | From | To | Decision | Evidence | Remaining | Continuation |"
                  " Reviews used | Received |\n"
                  "| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n")
        self.next.write_text("# Next\n\n**Status:** queued\n\n**Record state:** Draft\n\n"
                             "## Carried work\n\n" + header + CARRY + "\n")
        self.assertEqual(_carry_invariants(workspace, *self.graph()), [])

    def test_open_uncarried_names_only_the_releases_own_unmoved_work(self):
        """A carried task leaves the release; nothing else stays open here."""
        from otto.delivery_guards import open_uncarried

        workspace = load_workspace(self.root)
        records, index = self.graph()
        # ``T-2`` is carried outright and ``T-1`` is terminal with evidence,
        # so the release's own books are clear.
        self.assertEqual(open_uncarried(workspace, records, index, REF), ())

    def test_freeze_is_refused_while_a_release_item_is_uncarried(self):
        """Qualification refuses the Freeze until every item is carried."""
        from otto.delivery_guards import _carry_invariants, open_uncarried

        # Remove the carry entirely: ``T-2`` is still open on this release, so
        # its own books are not clear and the Freeze is refused.
        self.release.write_text(self.draft.replace(CARRY, ""))
        self.next.write_text(self.next.read_text().replace(CARRY, ""))
        workspace = load_workspace(self.root)
        records, index = self.graph()
        # ``T-2`` is still open and its project is not done, so both the task
        # and the project remain on this release's books.
        self.assertEqual(open_uncarried(workspace, records, index, REF),
                         ("project:client", "task:client/T-2"))
        self.assertEqual(_carry_invariants(workspace, *self.graph()), [])
        # With both sides carried again, nothing is left open on this release.
        header = ("| Item | From | To | Decision | Evidence | Remaining | Continuation |"
                  " Reviews used | Received |\n"
                  "| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n")
        self.release.write_text(self.draft)
        self.next.write_text("# Next\n\n**Status:** queued\n\n**Record state:** Draft\n\n"
                             "## Carried work\n\n" + header + CARRY + "\n")
        workspace = load_workspace(self.root)
        records, index = self.graph()
        self.assertEqual(open_uncarried(workspace, records, index, REF), ())

    def test_live_carry_resolves_both_directions(self):
        """A carry out of a still-running lane resolves both directions."""
        from otto.delivery_guards import _carry_rows

        workspace = load_workspace(self.root)
        records, index = self.graph()
        self.assertEqual(_carry_rows(workspace, records, index),
                         {(REF, "task:client/T-2"): {
                             "Item": "task:client/T-2", "From": "release:winter",
                             "To": "release:17", "Decision": "decision-7",
                             "Evidence": "proof-8", "Remaining": "Finish import",
                             "Continuation": "branch@abc123", "Reviews used": "1 of 1",
                             "Received": "accepted-9"}})
