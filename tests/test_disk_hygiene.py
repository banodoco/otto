"""Check-in disk hygiene: the durable rule, its thresholds and the layer-3 block.

Behavioural fixtures, not implementation tests: the 70/90 thresholds, the
byte-identical runtime envelope when no host-disk facts are supplied, the warn
block carrying the observed ``df -h``/top/worktree summary, the refuse-new-work
safety floor, and the durable rule reaching the rendered check-in contract.
"""
from pathlib import Path
import unittest

from otto.runtime.brief import _render_layer_envelope, render_brief
from otto.runtime.context import (
    DISK_HYGIENE_CRITICAL_PERCENT,
    DISK_HYGIENE_STEPS,
    DISK_HYGIENE_WARN_PERCENT,
    HostDisk,
    resolve_check_in_policy,
)

ROOT = Path(__file__).resolve().parents[1]

ENVELOPE_KWARGS = dict(
    role="worker", route="N", worktree="/tmp/wt", branch="task/x", repo_dir=ROOT,
    base_sha="0" * 40, standing_grant=None, lead_board="banodoco/otto#174", rulings=(),
    board="banodoco/otto#176", lane=None, model="m", directory_rows=(),
    delivery_state=None, held=(), inbox_block=None)


class ThresholdTests(unittest.TestCase):
    def test_the_defaults_are_seventy_and_ninety_percent(self):
        self.assertEqual(DISK_HYGIENE_WARN_PERCENT, 70)
        self.assertEqual(DISK_HYGIENE_CRITICAL_PERCENT, 90)

    def test_the_verdict_flags_track_the_thresholds(self):
        below = HostDisk(used_percent=42)
        warn = HostDisk(used_percent=70)
        refuse = HostDisk(used_percent=90)
        self.assertFalse(below.warns)
        self.assertFalse(below.critical)
        self.assertTrue(warn.warns)
        self.assertFalse(warn.critical)
        self.assertTrue(refuse.warns)
        self.assertTrue(refuse.critical)


class EnvelopeBlockTests(unittest.TestCase):
    def test_the_envelope_is_byte_identical_when_no_facts_are_passed(self):
        without = _render_layer_envelope(**ENVELOPE_KWARGS)
        explicit_none = _render_layer_envelope(**ENVELOPE_KWARGS, host_disk=None)
        self.assertEqual(without, explicit_none)
        self.assertNotIn("Host disk", without)

    def test_the_warn_block_carries_the_observed_summary(self):
        disk = HostDisk(
            used_percent=78, df="/dev/nvme0n1p1  100G   78G   22G  78% /",
            top=("/work/wt-a  31G", "/work/wt-b  22G"),
            worktrees=("wt-a  clean, merged", "wt-b  dirty, unpushed 3"),
        )
        envelope = _render_layer_envelope(**ENVELOPE_KWARGS, host_disk=disk)
        self.assertIn("**Host disk:**", envelope)
        self.assertIn("CLEAN FIRST", envelope)
        self.assertIn("78% used meets the 70% warn threshold", envelope)
        self.assertIn("`df -h /`: /dev/nvme0n1p1  100G   78G   22G  78% /", envelope)
        self.assertIn("/work/wt-a  31G", envelope)
        self.assertIn("wt-b  dirty, unpushed 3", envelope)

    def test_the_emergency_floor_asks_for_cleanup_before_escalation(self):
        envelope = _render_layer_envelope(
            **ENVELOPE_KWARGS, host_disk=HostDisk(used_percent=93))
        self.assertIn("EMERGENCY CLEANUP FIRST", envelope)
        self.assertIn("93% used meets the 90% emergency floor", envelope)
        self.assertIn("re-measure `df -h /`", envelope)
        self.assertNotIn("CLEAN FIRST", envelope)

    def test_below_the_threshold_is_quiet_and_carries_no_cleaning_rule(self):
        envelope = _render_layer_envelope(
            **ENVELOPE_KWARGS, host_disk=HostDisk(used_percent=10))
        self.assertIn("below the 70% warn threshold", envelope)
        self.assertNotIn("CLEAN FIRST", envelope)
        self.assertNotIn("EMERGENCY CLEANUP FIRST", envelope)


class RenderBriefTests(unittest.TestCase):
    def test_render_brief_threads_the_facts_into_layer_three(self):
        disk = HostDisk(used_percent=71, df="/dev/x 100G 71G 29G 71% /")
        result = render_brief(role="worker", reference_docs={"plan": "dev/plan.md"},
                              host_disk=disk)
        self.assertTrue(result["ok"])
        self.assertIn("Host disk", result["layers"]["envelope"])
        self.assertIn("Host disk", result["brief"])

    def test_a_brief_with_no_facts_gains_no_block(self):
        result = render_brief(role="worker", reference_docs={"plan": "dev/plan.md"})
        self.assertNotIn("Host disk", result["layers"]["envelope"])


class CheckInContractTests(unittest.TestCase):
    def test_the_durable_rule_reaches_the_rendered_check_in(self):
        rendered = resolve_check_in_policy("manager").render()
        self.assertIn("Host-disk hygiene", rendered)
        self.assertIn(f"{DISK_HYGIENE_WARN_PERCENT}%", rendered)
        self.assertIn(f"{DISK_HYGIENE_CRITICAL_PERCENT}%", rendered)
        for step in DISK_HYGIENE_STEPS:
            self.assertIn(step, rendered)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
