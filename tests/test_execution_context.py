"""Scoped ``ExecutionContext`` + conditional ``when:`` policy composition.

Two properties are proved here on real, mixed-project cases rather than on a
single happy path:

* **Scope cardinality is preserved.** One ``ExecutionContext`` keeps the
  workspace, release, lane and every project distinct, so an orchestrator, a
  manager or a lead overseeing 2 programmatic projects and 1 manual ``loop``
  project renders each project's own policy under its own heading — and holds
  accumulate across scopes instead of being flattened away.
* **Conditional policy is boring and fails closed.** A ``when:`` predicate is a
  single ``scope.flag=value`` equality or a ``scope.flag=*`` presence test; an
  unknown scope, an unknown flag, a malformed predicate or an out-of-set
  ``dispatch_mode`` is rejected. A programmatic project or lane with no trusted
  dispatcher entrypoint refuses (``missing_dispatcher_command``) rather than
  handing Otto a shell string read from untrusted prose.

Every ``render_brief`` call is exercised back-to-back with its pre-context form
to prove the new ``context=``/``role_bindings=`` arguments are additive.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass
from pathlib import Path

from otto.runtime.brief import render_brief
from otto.runtime.context import (
    BRIEF_ROLES,
    CHECK_IN_QUESTIONS,
    CHECK_IN_SCOPE,
    CONTEXT_SCHEMA_VERSION,
    COORDINATING_ROLES,
    DEFAULT_CHECK_IN_CADENCE,
    DISPATCH_MODES,
    LANE_ROLES,
    PREDICATE_SCOPES,
    ROLE_ALIASES,
    SCOPE_KEYS,
    CheckInPolicy,
    ExecutionContext,
    LaneContext,
    ProjectContext,
    ReleaseContext,
    WhenPredicate,
    WorkspaceContext,
    canonical_role,
    match_predicate,
    parse_when_predicate,
    resolve_check_in_policy,
    validate_when_predicate,
)
from otto.skills.documents import AgentDocument, role_bindings

DISPATCHER = 'python3 scripts/task_dispatch.py --lane {lane} --otto {otto_dir} --detach'


# --------------------------------------------------------------------------- #
# duck-typed role bindings (brief.py reads bindings structurally, no policy)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class _Document:
    canonical_id: str


@dataclass(frozen=True)
class _Binding:
    """A minimal stand-in for ``otto.skills.documents.RoleBinding``."""

    roles: tuple[str, ...]
    title: str
    anchor: str
    when: str | None = None
    document: _Document = _Document("otto:settings")


PROGRAMMATIC_CLAUSE = _Binding(("orchestrator", "manager"),
                               "Programmatic dispatch", "programmatic-dispatch",
                               "lane.dispatch_mode=programmatic")
LOOP_CLAUSE = _Binding(("orchestrator", "manager"),
                       "Loop projects", "loop-projects", "project.template=loop")
HOLDS_CLAUSE = _Binding(("leader", "orchestrator", "manager"),
                        "Owner holds", "owner-holds", "workspace.holds=*")
UNCONDITIONAL = _Binding(("orchestrator",), "Precedence", "precedence", None)
UNRELATED_ROLE = _Binding(("worker",), "Worker stop", "worker-stop",
                          "lane.dispatch_mode=programmatic")
LEAD_LANE_CLAUSE = _Binding(("leader",), "Programmatic dispatch",
                            "programmatic-dispatch", "lane.dispatch_mode=programmatic")


def mixed_lane_context(*, dispatcher: str | None = DISPATCHER,
                       workspace_holds: tuple[str, ...] = ()) -> ExecutionContext:
    """A lane with 2 programmatic projects and 1 manual ``loop`` project."""
    return ExecutionContext(
        workspace=WorkspaceContext(name="otto-dev", holds=workspace_holds),
        release=ReleaseContext(name="r-1213", check_in_cadence=None),
        lane=LaneContext(name="core", dispatch_mode="programmatic",
                         check_in_cadence="1h"),
        projects={
            "p-alpha": ProjectContext(
                name="Alpha", dispatch_mode="programmatic", template="standard",
                branch_policy="project-branch", pr_base="project/p-alpha"),
            "p-beta": ProjectContext(
                name="Beta", dispatch_mode="programmatic", template="standard",
                branch_policy="project-branch", pr_base="project/p-beta",
                holds=("beta-hold",)),
            "b-loop": ProjectContext(
                name="Loop", dispatch_mode="manual", template="loop",
                branch_policy="direct-to-main", pr_base="main"),
        },
        assignment="#1213",
        dispatcher_command=dispatcher,
        schedule_verified=True,
    )


ALL_BINDINGS = (PROGRAMMATIC_CLAUSE, LOOP_CLAUSE, HOLDS_CLAUSE,
                LEAD_LANE_CLAUSE, UNCONDITIONAL, UNRELATED_ROLE)


def context_scope(result: dict) -> str:
    return result["layers"]["scope"]


# --------------------------------------------------------------------------- #
# predicate grammar
# --------------------------------------------------------------------------- #
class PredicateGrammarTests(unittest.TestCase):
    def test_single_equality_and_presence_parse(self):
        parsed = parse_when_predicate("lane.dispatch_mode=programmatic")
        self.assertEqual(parsed, WhenPredicate("lane", "dispatch_mode", "programmatic"))
        self.assertFalse(parsed.presence)
        presence = parse_when_predicate("project.branch_policy=*")
        self.assertTrue(presence.presence)
        self.assertEqual(presence.render(), "project.branch_policy=*")

    def test_every_scope_knows_its_own_flags(self):
        self.assertEqual(tuple(SCOPE_KEYS), PREDICATE_SCOPES)
        self.assertIn("dispatch_mode", SCOPE_KEYS["lane"])
        self.assertIn("template", SCOPE_KEYS["project"])
        self.assertIn("check_in_cadence", SCOPE_KEYS["workspace"])

    def test_malformed_and_unknown_predicates_are_rejected(self):
        rejected = (
            "lane.dispatch_mode",            # no operator
            "lane.dispatch_mode==programmatic",  # doubled operator
            "lane.dispatch_mode = programmatic",  # interior spaces
            "lane.dispatch_mode=programmatic=1",  # trailing expression
            "bogus.scope=1",                 # unknown scope
            "lane.no_such_flag=1",           # unknown flag
            "lane.dispatch_mode=weird",      # unknown closed value
            "1lane.dispatch_mode=1",         # malformed scope
            "",
        )
        for predicate in rejected:
            with self.subTest(predicate=predicate):
                with self.assertRaises(ValueError):
                    validate_when_predicate(predicate)

    def test_matching_is_structural_and_project_scoped(self):
        ctx = mixed_lane_context()
        self.assertTrue(match_predicate("lane.dispatch_mode=programmatic", ctx))
        self.assertFalse(match_predicate("release.name=nope", ctx))
        self.assertTrue(match_predicate("project.template=loop", ctx, "b-loop"))
        self.assertFalse(match_predicate("project.template=loop", ctx, "p-alpha"))
        # A project predicate with no project id cannot be attributed: no match.
        self.assertFalse(match_predicate("project.template=loop", ctx))
        # Presence: a non-empty flag matches, an unset one does not.
        self.assertTrue(match_predicate("project.holds=*", ctx, "p-beta"))
        self.assertFalse(match_predicate("project.holds=*", ctx, "b-loop"))
        # Accepts an already-parsed predicate too.
        self.assertTrue(match_predicate(parse_when_predicate("workspace.holds=*"),
                                       ExecutionContext(
                                           workspace=WorkspaceContext(holds=("h",)))))


# --------------------------------------------------------------------------- #
# the context itself
# --------------------------------------------------------------------------- #
class ExecutionContextTests(unittest.TestCase):
    def test_schema_and_role_taxonomy(self):
        self.assertEqual(CONTEXT_SCHEMA_VERSION, "execution-context/1")
        self.assertEqual(DISPATCH_MODES, ("manual", "programmatic"))
        self.assertEqual(BRIEF_ROLES,
                         ("lead", "orchestrator", "manager", "worker", "reviewer",
                          "chairman"))
        self.assertEqual(ROLE_ALIASES["lead"], "leader")
        self.assertEqual(canonical_role("lead"), "leader")
        self.assertEqual(LANE_ROLES, ("lead", "orchestrator", "manager"))
        self.assertEqual(COORDINATING_ROLES, ("leader", "orchestrator", "manager"))

    def test_projects_are_never_flattened(self):
        ctx = mixed_lane_context()
        self.assertEqual(ctx.project_ids(), ("b-loop", "p-alpha", "p-beta"))
        self.assertEqual(ctx.programmatic_projects(), ("p-alpha", "p-beta"))
        self.assertEqual(ctx.manual_projects(), ("b-loop",))
        self.assertEqual(ctx.projects["b-loop"].template, "loop")
        self.assertEqual(ctx.projects["p-beta"].holds, ("beta-hold",))

    def test_holds_accumulate_widest_first_and_deduplicate(self):
        ctx = ExecutionContext(
            workspace=WorkspaceContext(holds=("owner-hold", "shared")),
            release=ReleaseContext(holds=("shared",)),
            lane=LaneContext(holds=("lane-hold",)),
            projects={"p": ProjectContext(holds=("shared", "card-hold"))},
        )
        self.assertEqual(ctx.effective_holds(),
                         ("owner-hold", "shared", "lane-hold", "card-hold"))
        self.assertEqual(ctx.project_holds("p"),
                         ("owner-hold", "shared", "lane-hold", "card-hold"))

    def test_missing_dispatcher_names_every_programmatic_scope(self):
        self.assertEqual(mixed_lane_context().missing_dispatcher(), ())
        unbacked = mixed_lane_context(dispatcher=None)
        self.assertEqual(unbacked.missing_dispatcher(), ("lane", "p-alpha", "p-beta"))
        # No programmatic scope and no dispatcher is still safe.
        manual_only = ExecutionContext(
            workspace=WorkspaceContext(),
            lane=LaneContext(dispatch_mode="manual"),
            projects={"b-loop": ProjectContext(dispatch_mode="manual")},
            dispatcher_command=None,
        )
        self.assertEqual(manual_only.missing_dispatcher(), ())

    def test_an_unknown_dispatch_mode_fails_closed_at_construction(self):
        # A typo must never silently weaken the programmatic-dispatch gate.
        for bad in ("programmatic-ish", "PROGRAMMATIC", "Manual", ""):
            with self.subTest(mode=bad):
                with self.assertRaises(ValueError):
                    ProjectContext(dispatch_mode=bad)
                with self.assertRaises(ValueError):
                    LaneContext(dispatch_mode=bad)


# --------------------------------------------------------------------------- #
# per-project breakdown for coordinator roles
# --------------------------------------------------------------------------- #
class MixedProjectBreakdownTests(unittest.TestCase):
    def assert_breakdown(self, role: str):
        result = render_brief(role=role, lane="core", board="banodoco/otto#1213",
                              context=mixed_lane_context(),
                              role_bindings=ALL_BINDINGS)
        self.assertTrue(result["ok"], result.get("reasons"))
        scope = context_scope(result)

        # Each project has its OWN row, with its exact policy values.
        self.assertIn("| `p-alpha` | `programmatic` (trusted dispatcher) | "
                      "`standard` | `project-branch` | `project/p-alpha` | (none) |", scope)
        self.assertIn("| `p-beta` | `programmatic` (trusted dispatcher) | "
                      "`standard` | `project-branch` | `project/p-beta` | `beta-hold` |", scope)
        self.assertIn("| `b-loop` | `manual` | `loop` | `direct-to-main` "
                      "| `main` | (none) |", scope)

        # The trusted dispatcher entrypoint is named once, and only the two
        # programmatic projects ride it: the manual project never claims it.
        self.assertEqual(scope.count("(trusted dispatcher)"), 2)
        self.assertEqual(
            scope.count("python3 scripts/task_dispatch.py --lane core --otto otto"), 1)
        self.assertIn("- **Projects on the trusted dispatcher:** `p-alpha`, `p-beta`", scope)
        self.assertIn("- **Projects without a dispatcher (manual):** `b-loop`", scope)
        self.assertNotIn("| `b-loop` | `programmatic`", scope)

        # The loop clause lands on the loop project and on no sibling.
        self.assertIn("Project `b-loop`:\n  - **Loop projects**", scope)
        self.assertEqual(scope.count("**Loop projects**"), 1)
        self.assertNotIn("Project `p-alpha`:", scope)
        self.assertNotIn("Project `p-beta`:", scope)

        # The lane clause is context-wide, and the unconditional/foreign-role
        # bindings are never invented into the conditional section.
        self.assertIn("Context-wide:\n  - **Programmatic dispatch**", scope)
        self.assertNotIn("**Precedence**", scope)
        self.assertNotIn("**Worker stop**", scope)

        # Holds accumulate: the project hold survives into the shared list.
        self.assertIn("Accumulated holds — narrower scopes never weaken these:", scope)
        self.assertIn("  - `beta-hold`", scope)
        return scope

    def test_orchestrator_breakdown(self):
        self.assert_breakdown("orchestrator")

    def test_manager_breakdown(self):
        self.assert_breakdown("manager")


# --------------------------------------------------------------------------- #
# lead brief over a multi-project release
# --------------------------------------------------------------------------- #
class LeadBriefTests(unittest.TestCase):
    def test_lead_oversees_release_with_holds_and_cadence(self):
        ctx = mixed_lane_context(workspace_holds=("owner-hold",))
        result = render_brief(role="lead", lane="core", board="banodoco/otto#1213",
                              release="r-1213", context=ctx, role_bindings=ALL_BINDINGS)
        self.assertTrue(result["ok"], result.get("reasons"))
        scope = context_scope(result)

        self.assertIn("**Lane:** `core`", scope)
        self.assertIn("**Release:** `r-1213`", scope)
        self.assertIn("**Assignment:** `#1213`", scope)
        # Every project row carries the global owner hold (holds accumulate).
        self.assertIn("| `b-loop` | `manual` | `loop` | `direct-to-main` "
                      "| `main` | `owner-hold` |", scope)
        self.assertIn("| `p-alpha` | `programmatic` (trusted dispatcher) | "
                      "`standard` | `project-branch` | `project/p-alpha` | `owner-hold` |", scope)
        for project_id in ("p-alpha", "p-beta", "b-loop"):
            self.assertIn(f"| `{project_id}` |", scope)

        # The lead reads clauses by its guidance audience (leader), so the
        # hold clause and the lane clause both render for it.
        # Audience filtering is real: the orchestrator/manager loop clause is
        # not addressed to the lead and is never rendered into its brief.
        self.assertNotIn("**Loop projects**", scope)
        self.assertIn("**Owner holds**", scope)
        self.assertIn("**Programmatic dispatch**", scope)
        self.assertIn("  - `owner-hold`", scope)

        # The lane's declared cadence wins over the 3h lead default, and the
        # verification status is carried through.
        self.assertIn("Check-in — role `leader`, cadence `1h`.", scope)
        self.assertIn("Schedule verification: verified", scope)

        # The lead's own lane-scope line names the lead, not the orchestrator.
        self.assertIn("You are the lead for lane `core`.", scope)


# --------------------------------------------------------------------------- #
# check-in policy
# --------------------------------------------------------------------------- #
class CheckInPolicyTests(unittest.TestCase):
    def test_all_three_continuing_roles_get_their_exact_policy(self):
        expected = {
            "lead": ("leader", "3h"),
            "orchestrator": ("orchestrator", "1h"),
            "manager": ("manager", "1h"),
        }
        for role, (canonical, cadence) in expected.items():
            with self.subTest(role=role):
                policy = resolve_check_in_policy(role)
                self.assertIsInstance(policy, CheckInPolicy)
                self.assertEqual(policy.role, canonical)
                self.assertEqual(policy.cadence, cadence)
                self.assertEqual(policy.scope, CHECK_IN_SCOPE[canonical])
                self.assertEqual(policy.questions, CHECK_IN_QUESTIONS)
                self.assertFalse(policy.schedule_verified)
                rendered = policy.render()
                self.assertIn(f"role `{canonical}`, cadence `{cadence}`", rendered)
                self.assertIn("Schedule verification: UNVERIFIED", rendered)
                for question in CHECK_IN_QUESTIONS:
                    self.assertIn(question.format(window=cadence), rendered)

    def test_worker_and_reviewer_have_no_cadence_contract(self):
        self.assertIsNone(resolve_check_in_policy("worker"))
        self.assertIsNone(resolve_check_in_policy("reviewer"))

    def test_narrower_scope_cadence_wins_and_verification_is_reported(self):
        ctx = ExecutionContext(
            workspace=WorkspaceContext(check_in_cadence="6h"),
            lane=LaneContext(name="core", check_in_cadence="30m"),
        )
        # The narrowest declared cadence wins: lane (30m), then workspace (6h).
        self.assertEqual(ctx.check_in_cadence("lead"), "30m")
        self.assertEqual(resolve_check_in_policy("lead", ctx).cadence, "30m")
        self.assertFalse(resolve_check_in_policy("lead", ctx).schedule_verified)
        self.assertEqual(ExecutionContext(
            workspace=WorkspaceContext(check_in_cadence="6h")).check_in_cadence("lead"),
            "6h")
        # With nothing declared, the role default applies.
        self.assertEqual(ExecutionContext().check_in_cadence("manager"), "1h")
        # A verified schedule is reported as verified in the rendered contract.
        verified = resolve_check_in_policy("orchestrator", mixed_lane_context())
        self.assertTrue(verified.schedule_verified)
        self.assertIn("Schedule verification: verified", verified.render())

    def test_declared_cadence_reaches_the_brief_and_a_brief_without_one_has_none(self):
        with_context = render_brief(role="manager", lane="core", context=mixed_lane_context())
        self.assertIn("Check-in — role `manager`, cadence `1h`.", context_scope(with_context))
        without = render_brief(role="manager", lane="core")
        self.assertNotIn("Check-in contract", context_scope(without))


# --------------------------------------------------------------------------- #
# fail-closed and additive
# --------------------------------------------------------------------------- #
class FailClosedTests(unittest.TestCase):
    def test_programmatic_project_without_a_trusted_dispatcher_refuses(self):
        for role in ("lead", "orchestrator", "manager"):
            with self.subTest(role=role):
                result = render_brief(role=role, lane="core",
                                      context=mixed_lane_context(dispatcher=None))
                self.assertFalse(result["ok"])
                self.assertTrue(result["refused"])
                self.assertIn("missing_dispatcher_command", result["reasons"])
                self.assertIsNone(result["brief"])
                self.assertEqual(
                    result["execution_context"]["missing_dispatcher"],
                    ["lane", "p-alpha", "p-beta"])

    def test_manual_only_context_without_a_dispatcher_is_not_refused(self):
        ctx = ExecutionContext(
            workspace=WorkspaceContext(name="w"),
            lane=LaneContext(name="core", dispatch_mode="manual"),
            projects={"b-loop": ProjectContext(template="loop", dispatch_mode="manual")},
        )
        result = render_brief(role="orchestrator", lane="core", context=ctx)
        self.assertTrue(result["ok"], result.get("reasons"))

    def test_a_dogfood_predicate_must_be_valid_to_build(self):
        good = ("# Settings\n\n## Programmatic dispatch\n"
                "<!-- applies_to: orchestrator, manager; "
                "when: lane.dispatch_mode=programmatic -->\nProse.\n")
        bindings = role_bindings((_settings_document(good),))
        self.assertEqual(len(bindings), 1)
        self.assertEqual(bindings[0].roles, ("orchestrator", "manager"))
        self.assertEqual(bindings[0].when, "lane.dispatch_mode=programmatic")
        # An unconditional clause keeps its old meaning: when is None.
        plain = "# Settings\n\n## Check-in cadence\n<!-- applies_to: leader -->\nHourly.\n"
        self.assertIsNone(role_bindings((_settings_document(plain),))[0].when)

        for bad in ("lane.dispatch_mode", "bogus.x=1", "lane.nope=1",
                    "lane.dispatch_mode=weird"):
            with self.subTest(when=bad):
                body = ("# Settings\n\n## Broken\n"
                        f"<!-- applies_to: manager; when: {bad} -->\nProse.\n")
                with self.assertRaises(ValueError):
                    role_bindings((_settings_document(body),))


class AdditiveTests(unittest.TestCase):
    """The context is additive: no-context calls are unchanged."""

    def test_existing_calls_are_unchanged_and_carry_no_context(self):
        baseline = render_brief(role="orchestrator", lane="core",
                                board="banodoco/otto#1213")
        self.assertTrue(baseline["ok"])
        self.assertIsNone(baseline["execution_context"])
        self.assertNotIn("Execution context", baseline["layers"]["scope"])
        self.assertNotIn("Check-in contract", baseline["layers"]["scope"])
        self.assertIn("You are the orchestrator for lane `core`.", baseline["layers"]["scope"])

        # The worker/reviewer reference and card paths are untouched too.
        reference = render_brief(role="worker", reference_docs={"plan": "dev/plan.md"})
        self.assertTrue(reference["ok"])
        self.assertIsNone(reference["execution_context"])
        card = render_brief(role="worker", project="p-alpha", task="C1",
                            tasks_text="| Task | Route | Depends on | Scope | Proof | Progress |\n"
                                       "| --- | --- | --- | --- | --- | --- |\n"
                                       "| C1 | N | — | alpha | focused | todo |\n")
        self.assertTrue(card["ok"], card.get("reasons"))
        self.assertNotIn("Execution context", card["layers"]["scope"])

    def test_a_context_render_is_deterministic(self):
        first = render_brief(role="orchestrator", lane="core",
                             context=mixed_lane_context(), role_bindings=ALL_BINDINGS)
        second = render_brief(role="orchestrator", lane="core",
                              context=mixed_lane_context(), role_bindings=ALL_BINDINGS)
        self.assertEqual(first["brief_sha256"], second["brief_sha256"])
        self.assertEqual(first["brief"], second["brief"])


def _settings_document(body: str) -> AgentDocument:
    return AgentDocument(path=Path("/tmp/settings.md"), relative=Path("settings.md"),
                         title="Settings", description="", body=body, kind="reference",
                         skill=False, namespace="")


if __name__ == "__main__":
    unittest.main()
