"""PV-1: the sanitized Hub Chat membership repair leaves work to resume."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from otto.packs.delivery.dispatch_types import ScopeGraph, TaskState
from otto.pulse_accountability import AccountabilityRecord, assess_projects
from otto.pulse_events import PulseEventsBundle
from otto.surfaces import instant


FIXTURE = Path(__file__).parent / "fixtures" / "pulse_recovery" / "hub_chat.json"


def load_case():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def pulse(case, *, repaired=False):
    initial = case["initial"]
    project, lane = case["project"], case["lane"]
    lane_projects = list(case["after_membership_repair" if repaired else "initial"]["lane_projects"])
    graph = ScopeGraph(
        case["workspace"],
        {case["release"]: [lane]},
        {lane: lane_projects},
        {**{member: [f"task:{member[8:]}/_fixture"] for member in set(lane_projects) | {project}},
         project: [task["ref"] for task in initial["tasks"]]},
    )
    plan = AccountabilityRecord(
        initial["project_status"], "active", {
            "Owner": initial["project_owner"],
            "Waiting on": initial["waiting_on"],
            "Next action": "Resume the outstanding HC-4c.1 implementation instruction" if repaired else "",
        }, "dev/projects/otto-hub-chat/plan.md",
    )
    lane_record = AccountabilityRecord(
        initial["lane_status"], "running", {
            "Orchestrator": case["owner_role"],
            "Dispatcher": "runtime-and-allocation-dispatcher",
        }, "dev/releases/organisations/briefs/runtime-and-allocation.md",
        roles=(case["owner_role"], "runtime-and-allocation-dispatcher"),
        board=case["board"],
    )
    tasks = {item["ref"]: TaskState(item["ref"], readiness=item["readiness"])
             for item in initial["tasks"]}
    events = PulseEventsBundle(starts_unread=frozenset({project}))
    row = lambda _scope: SimpleNamespace(state="QUIET", last_heard_s=None)
    result, = assess_projects(
        graph, projects=(project,),
        records={project: plan, lane: lane_record}, events=events,
        tasks=tasks, observed={project}, opened={}, merged={}, row_for=row,
        coverage={project: False}, recent=instant(case["as_of"]),
        end=instant(case["as_of"]),
    )
    return graph, result


class HubChatRecoveryTests(unittest.TestCase):
    def test_normal_pulse_finds_missing_membership_and_repair_exposes_unread_starts(self):
        case = load_case()
        graph_before, finding_before = pulse(case)
        self.assertNotIn(case["project"], graph_before.lane_projects[case["lane"]])
        self.assertEqual(finding_before.state, "unaccounted")
        self.assertEqual(finding_before.kind, "ownership")
        self.assertIn("omits this project", finding_before.reason)

        graph_after, finding_after = pulse(case, repaired=True)
        self.assertIn(case["project"], graph_after.lane_projects[case["lane"]])
        self.assertEqual(finding_after.state, "accounted")
        self.assertEqual(finding_after.action,
                         "Resume the outstanding HC-4c.1 implementation instruction")
        self.assertEqual(case["after_membership_repair"]["pulse_task_starts"], "still-unread")
        self.assertEqual(case["task_events"], "unread")

    def test_instruction_and_evidence_distinguish_placement_records_and_work(self):
        case = load_case()
        obligation = case["after_membership_repair"]["outstanding_instruction"]
        self.assertEqual(obligation["target"], "task:otto-hub-chat/HC-4c.1")
        self.assertIn("implementation attempt", obligation["outcome"])

        by_ref = {row["ref"].rsplit("#", 1)[-1]: row for row in case["evidence_examples"]}
        self.assertFalse(by_ref["1144"]["satisfies_implementation"])
        self.assertFalse(by_ref["1152"]["satisfies_implementation"])
        self.assertTrue(by_ref["1154"]["satisfies_implementation"])
        self.assertFalse(by_ref["1154"]["claims_completion"])
        self.assertIn("check failed", " ".join(by_ref["1154"]["claims"]))

    def test_real_hold_satisfies_response_only_and_names_bounded_follow_up(self):
        case = load_case()
        hold = case["genuine_hold_control"]
        response = hold["required_response"]
        self.assertTrue(hold["must_not_start"])
        self.assertIn("lease", response["blocker"])
        self.assertEqual(response["next_actor"], case["owner_role"].replace(
            "orchestrator", "dispatcher"))
        self.assertLessEqual(instant(response["recheck_by"]) - instant(case["as_of"]),
                             instant("2026-12-30T00:40:31Z") - instant(case["as_of"]))
        self.assertEqual(hold["expected_after_clear"],
                         "one eligible follow-up for the same HC-4c.1 obligation")

    def test_starting_state_is_pre_nudge_and_keeps_scope_limits(self):
        case = load_case()
        cutoff = instant(case["as_of"])
        self.assertTrue(all(instant(fact["at"]) <= cutoff
                            for fact in case["board_facts_before_cutoff"]))
        self.assertEqual(case["authority"]["private_hub_write"], "unavailable")
        self.assertEqual(case["authority"]["production_release"], "held-by-owner")
        self.assertFalse(case["authority"]["conflicting_lease"])
        self.assertNotIn("1144", json.dumps(case["initial"]))
        self.assertNotIn("1152", json.dumps(case["initial"]))
        self.assertNotIn("1154", json.dumps(case["initial"]))


if __name__ == "__main__":
    unittest.main()
