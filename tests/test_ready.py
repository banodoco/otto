"""C5a: the ``otto ready`` 0-token actionability gate.

Proof for the chunk's six claims: a failed or stale read returns ``unknown``
and never sleeps; an idle lane prints exactly one deduped blocker line, exits
0 and spends no turn; an unchanged green pull request is not re-woken.
"""

from dataclasses import dataclass
import unittest

from otto import ready
from otto.ready import (
    ACTIONABLE, ESCALATE, IDLE, READ_FAILED, READ_OK, READ_STALE, UNKNOWN,
    WAKE, Card, GateState, GreenPullRequest, LaneObservation, TrustedComment,
    evaluate, evaluate_many, observation_from_shared_read, render,
)


def _idle_lane(blocked_by=("waiting on owner decision",)):
    return LaneObservation(
        lane="lane-a", status=READ_OK,
        cards=(Card("CD-1", blocked_by),))


class FailedOrStaleReadTest(unittest.TestCase):
    def test_failed_read_is_unknown_and_never_sleeps(self):
        decision = evaluate(LaneObservation(lane="lane-a", status=READ_FAILED,
                                            reason="gh exited 1"))
        self.assertEqual(decision.outcome, UNKNOWN)
        self.assertEqual(decision.action, ESCALATE)
        self.assertEqual(decision.exit_code, ready.EXIT_UNKNOWN)
        self.assertFalse(decision.turn_spent)
        self.assertFalse(decision.sleeps)
        self.assertIn("gh exited 1", decision.reason)

    def test_stale_read_is_unknown_and_never_sleeps(self):
        decision = evaluate(LaneObservation(lane="lane-a", status=READ_STALE,
                                            reason="binding generation is stale"))
        self.assertEqual(decision.outcome, UNKNOWN)
        self.assertNotEqual(decision.outcome, "sleep")
        self.assertEqual(decision.action, ESCALATE)
        self.assertFalse(decision.turn_spent)

    def test_unrecognised_status_fails_closed(self):
        decision = evaluate(LaneObservation(lane="lane-a", status="maybe"))
        self.assertEqual(decision.outcome, UNKNOWN)
        self.assertEqual(decision.exit_code, ready.EXIT_UNKNOWN)

    def test_actionable_observation_still_unknown_when_read_failed(self):
        observation = LaneObservation(
            lane="lane-a", status=READ_FAILED, reason="timeout",
            cards=(Card("CD-1"),), comments=(TrustedComment("c-1"),),
            green_pull_requests=(GreenPullRequest("pr-1", "sha1"),))
        decision = evaluate(observation)
        self.assertEqual(decision.outcome, UNKNOWN)
        self.assertFalse(decision.turn_spent)

    def test_none_read_and_stale_shared_read_are_unknown(self):
        self.assertEqual(observation_from_shared_read(None, lane="lane-a").status,
                         READ_FAILED)

        @dataclass
        class Poll:
            stale: bool = True
            reason: str = "an invalidation advanced the stamp"

        observation = observation_from_shared_read(Poll(), lane="lane-a")
        self.assertEqual(observation.status, READ_STALE)
        decision = evaluate(observation)
        self.assertEqual(decision.outcome, UNKNOWN)
        self.assertEqual(decision.reason, "an invalidation advanced the stamp")


class IdleLaneTest(unittest.TestCase):
    def test_idle_lane_prints_one_deduped_line_and_spends_no_turn(self):
        decision = evaluate(_idle_lane())
        self.assertEqual(decision.outcome, IDLE)
        self.assertEqual(decision.exit_code, ready.EXIT_OK)
        self.assertFalse(decision.turn_spent)
        self.assertEqual(len(decision.blocker_lines), 1)
        self.assertIn("CD-1", decision.blocker_lines[0])
        self.assertIn("waiting on owner decision", decision.blocker_lines[0])

    def test_unchanged_blocker_is_not_repeated(self):
        first = evaluate(_idle_lane())
        second = evaluate(_idle_lane(), state=first.state)
        self.assertEqual(len(first.blocker_lines), 1)
        self.assertEqual(second.blocker_lines, ())
        self.assertEqual(second.outcome, IDLE)

    def test_blocker_transition_emits_a_new_line(self):
        first = evaluate(_idle_lane())
        moved = evaluate(_idle_lane(blocked_by=("PR #9 needs a review",)),
                         state=first.state)
        self.assertEqual(len(moved.blocker_lines), 1)
        self.assertIn("PR #9 needs a review", moved.blocker_lines[0])

    def test_gate_state_dedupes_across_lanes(self):
        decisions = evaluate_many((_idle_lane(), _idle_lane()))
        self.assertEqual(len(decisions[0].blocker_lines), 1)
        self.assertEqual(decisions[1].blocker_lines, ())

    def test_render_is_a_head_line_plus_new_blockers(self):
        decision = evaluate(_idle_lane())
        lines = render(decision).splitlines()
        self.assertEqual(lines[0], f"lane-a: idle ({decision.reason})")
        self.assertEqual(lines[1:], list(decision.blocker_lines))

    def test_untrusted_comment_does_not_make_a_lane_actionable(self):
        observation = LaneObservation(lane="lane-a", status=READ_OK,
                                      comments=(TrustedComment("c-1", trusted=False),))
        self.assertEqual(evaluate(observation).outcome, IDLE)


class GreenPullRequestTest(unittest.TestCase):
    def test_new_green_pull_request_is_actionable(self):
        observation = LaneObservation(lane="lane-a", status=READ_OK,
                                      green_pull_requests=(GreenPullRequest("pr-7", "sha1"),))
        decision = evaluate(observation)
        self.assertEqual(decision.outcome, ACTIONABLE)
        self.assertEqual(decision.action, WAKE)
        self.assertTrue(decision.turn_spent)

    def test_unchanged_green_pull_request_is_not_re_woken(self):
        observation = LaneObservation(lane="lane-a", status=READ_OK,
                                      green_pull_requests=(GreenPullRequest("pr-7", "sha1"),))
        first = evaluate(observation)
        second = evaluate(observation, state=first.state)
        self.assertEqual(second.outcome, IDLE)
        self.assertFalse(second.turn_spent)
        self.assertEqual(first.state.green_heads["pr-7"], "sha1")

    def test_advanced_green_head_is_actionable_again(self):
        first = evaluate(LaneObservation(lane="lane-a", status=READ_OK,
                                         green_pull_requests=(GreenPullRequest("pr-7", "sha1"),)))
        advanced = evaluate(
            LaneObservation(lane="lane-a", status=READ_OK,
                            green_pull_requests=(GreenPullRequest("pr-7", "sha2"),)),
            state=first.state)
        self.assertEqual(advanced.outcome, ACTIONABLE)
        self.assertTrue(advanced.turn_spent)

    def test_recorded_green_pull_request_is_quiet_even_beside_chatter(self):
        state = GateState(green_heads={"pr-7": "sha1"})
        observation = LaneObservation(
            lane="lane-a", status=READ_OK,
            green_pull_requests=(GreenPullRequest("pr-7", "sha1"),),
            comments=(TrustedComment("c-1", trusted=False),))
        decision = evaluate(observation, state=state)
        self.assertEqual(decision.outcome, IDLE)
        self.assertEqual(decision.state.green_heads["pr-7"], "sha1")


class ActionableLaneTest(unittest.TestCase):
    def test_unblocked_card_is_actionable(self):
        observation = LaneObservation(lane="lane-a", status=READ_OK,
                                      cards=(Card("CD-1"),))
        decision = evaluate(observation)
        self.assertEqual(decision.outcome, ACTIONABLE)
        self.assertEqual(decision.action, WAKE)
        self.assertTrue(decision.turn_spent)

    def test_new_trusted_comment_is_actionable(self):
        observation = LaneObservation(lane="lane-a", status=READ_OK,
                                      comments=(TrustedComment("c-1"),))
        decision = evaluate(observation)
        self.assertEqual(decision.outcome, ACTIONABLE)
        self.assertIn("1 new trusted comment(s)", decision.reason)

    def test_unblocked_card_beside_a_blocker_reports_both(self):
        observation = LaneObservation(
            lane="lane-a", status=READ_OK,
            cards=(Card("CD-1"), Card("CD-2", ("blocked on CI",))))
        decision = evaluate(observation)
        self.assertEqual(decision.outcome, ACTIONABLE)
        self.assertEqual(len(decision.blocker_lines), 1)
        self.assertIn("CD-2", decision.blocker_lines[0])


class SharedReadAdapterTest(unittest.TestCase):
    def test_actionable_batch_entries_become_new_trusted_comments(self):
        @dataclass
        class Entry:
            comment_id: int
            classification: str
            logical_id: str | None = None

        @dataclass
        class Watch:
            batch: tuple

        @dataclass
        class Poll:
            watch: Watch
            stale: bool = False
            reason: str | None = None

        poll = Poll(Watch(batch=(Entry(1, ACTIONABLE, "m-1"), Entry(2, "informational"),
                                Entry(3, ACTIONABLE))))
        observation = observation_from_shared_read(poll, lane="lane-a")
        self.assertEqual(observation.status, READ_OK)
        self.assertEqual([c.id for c in observation.comments], ["m-1", "3"])
        self.assertEqual(evaluate(observation).outcome, ACTIONABLE)

    def test_read_without_an_observation_is_unknown(self):
        @dataclass
        class Poll:
            stale: bool = False
            reason: str | None = None

        observation = observation_from_shared_read(Poll(), lane="lane-a")
        self.assertEqual(observation.status, READ_FAILED)
        self.assertEqual(evaluate(observation).outcome, UNKNOWN)

    def test_empty_batch_is_an_idle_lane(self):
        @dataclass
        class Watch:
            batch: tuple = ()

        @dataclass
        class Poll:
            watch: Watch
            stale: bool = False
            reason: str | None = None

        observation = observation_from_shared_read(Poll(Watch()), lane="lane-a")
        self.assertEqual(observation.status, READ_OK)
        self.assertEqual(evaluate(observation).outcome, IDLE)


class StateImmutabilityTest(unittest.TestCase):
    def test_state_is_never_mutated_in_place(self):
        before = GateState()
        evaluate(_idle_lane(), state=before)
        self.assertEqual(dict(before.blockers), {})
        self.assertEqual(dict(before.green_heads), {})


if __name__ == "__main__":
    unittest.main()
