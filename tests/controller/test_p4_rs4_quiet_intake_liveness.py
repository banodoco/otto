"""RS4 (quiet intake): a board-wake canary that never launched publishes no readiness.

``ShellLauncher._run`` stamped ``tool_readiness_of(...)`` — an explicit
``{"status": "unknown", "fault": "no_tool_readiness_reported"}`` — on every
``intake`` board-wake pass, including the quiet canaries that neither launched
nor adopted a wake and reported nothing. ``observe.build_liveness`` marks a role
``unready`` for any non-``ready`` record on a schedule it covers, so a quiet
canary poisoned every role it woke (``orchestrator``, ``lead``,
``initiative-lead``) to ``unknown`` in ``liveness.json``.

A quiet pass was never asked about the worker tooling: it must publish *no*
record, matching ``observe``'s "a role with no record at all was never asked".
A launched or adopted ``intake`` wake, and every ``tick`` schedule, still report
their readiness in full.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from otto.controller.fence import ScheduleSlotKey  # noqa: E402
from otto.controller.runner import ScheduleSpec, ShellLauncher, job_id_for  # noqa: E402

SCHEDULE = "orchestrator-board-wake-canary"
SLOT = "2026-01-01T03:00:00Z"

#: Reviewed module invocations: ``intake board`` marks an intake adapter, a bare
#: ``tick`` a tick one. ``adapter_argv`` is patched so the real AWS module is not
#: spawned — the command's *shape* is what the launcher routes on.
_INTAKE = "python3 -m deploy.aws.controller.intake board --host host-a"
_TICK = "python3 -m deploy.aws.controller.tick --host host-a"
_READY = {"status": "ready", "host": "host-a", "checked_at": None}


class QuietIntakeLivenessTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.launcher = ShellLauncher(receipts_dir=root / "receipts", host_lock=root / "host.lock")
        self.addCleanup(self.launcher.close)

    def _run(self, command: str, payload: dict, *, code: int = 75) -> dict:
        """Run one slot whose adapter prints ``payload`` and exits ``code``."""
        script = f"import json,sys;print(json.dumps({payload!r}));sys.exit({code})"
        spec = ScheduleSpec.from_mapping({"id": SCHEDULE, "kind": "once", "schedule": SLOT,
                                          "owner": "o", "target_instance": "host-a",
                                          "command": command})
        with mock.patch.object(ScheduleSpec, "adapter_argv",
                               lambda self: [sys.executable, "-c", script]):
            return self.launcher(spec, ScheduleSlotKey.of(SCHEDULE, SLOT), "intent")

    def test_a_quiet_intake_canary_publishes_no_readiness_record(self):
        receipt = self._run(_INTAKE, {"status": "deferred", "woke": False, "adopted": False})
        self.assertEqual("deferred", receipt["status"])
        # Red before the fix: a manufactured ``unknown``/``no_tool_readiness_reported``
        # row that ``observe.build_liveness`` reads as a poisoned role.
        self.assertIsNone(receipt["tool_readiness"])

    def test_a_launched_intake_wake_still_reports_its_readiness(self):
        receipt = self._run(_INTAKE, {"status": "ok", "woke": True, "adopted": False,
                                      "tool_readiness": _READY}, code=0)
        self.assertEqual("ready", receipt["tool_readiness"]["status"])

    def test_an_adopted_intake_wake_still_reports_its_readiness(self):
        receipt = self._run(_INTAKE, {"status": "ok", "woke": True, "adopted": True,
                                      "tool_readiness": _READY}, code=0)
        self.assertEqual("ready", receipt["tool_readiness"]["status"])

    def test_a_tick_schedule_that_reported_nothing_still_reads_unknown(self):
        # Only ``intake`` board wakes are suppressed; a tick schedule keeps its
        # explicit unknown, so an unusable toolchain is never hidden.
        receipt = self._run(_TICK, {"status": "deferred", "launched": False})
        self.assertEqual("deferred", receipt["status"])
        self.assertEqual("unknown", receipt["tool_readiness"]["status"])

    def test_a_quiet_intake_that_did_report_a_record_keeps_it(self):
        # "Reported nothing" is the condition, not "quiet": a pass that launched
        # nothing but did report readiness keeps its record.
        receipt = self._run(_INTAKE, {"status": "deferred", "woke": False, "adopted": False,
                                      "tool_readiness": _READY})
        self.assertEqual("ready", receipt["tool_readiness"]["status"])

    def test_a_contradictory_intake_keeps_an_explicit_readiness_record(self):
        # ``woke=False`` with a present ``launched=True`` is not a no-launch proof
        # (RS4 F3 collapses it to ``unknown``). It was never shown to be a quiet
        # canary, so suppressing the record would hide a real unready toolchain.
        receipt = self._run(_INTAKE, {"status": "deferred", "woke": False, "launched": True})
        self.assertEqual("unknown", receipt["status"])
        # Red before the guard: the contradictory pair satisfied ``woke is False``
        # alone and published ``tool_readiness = None``.
        self.assertIsNotNone(receipt["tool_readiness"])
        self.assertEqual("unknown", receipt["tool_readiness"]["status"])

    def test_a_failed_refused_intake_keeps_an_explicit_readiness_record(self):
        # A refused run (``returncode == 4``/``status == "failed"``, ``woke=False``)
        # is a failed wake, not a quiet one: it must publish its explicit record.
        receipt = self._run(_INTAKE,
                            {"status": "failed", "woke": False, "adopted": False,
                             "outcome": "refused", "job_id": job_id_for("intent")},
                            code=4)
        self.assertEqual("failed", receipt["status"])
        # Red before the guard: ``woke is False`` alone suppressed the record.
        self.assertIsNotNone(receipt["tool_readiness"])
        self.assertEqual("unknown", receipt["tool_readiness"]["status"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
