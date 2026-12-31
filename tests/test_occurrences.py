"""URS-1: compile a declared wake into one typed occurrence, and shadow-compare it.

The declaration surface resolves one :class:`~otto.core.workspace.Schedule` per
``(binding, id)``; a pack ``[[contributes.obligations]]`` row and an ``otto-host``
``cadence_cron`` describe the same wake in other words.  This suite proves the one
compiler: the next cron/interval/``at`` instant, the pack obligation's period
combined with its host cadence, and the shadow comparison against today's rendered
``otto-schedule`` rows.  Two parity cases pin the reader against
``otto.config._cron_error`` (validation) and ``otto.controller.runner._cron_next``
(the next instant) so the three readers can never silently disagree.
"""
from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

import otto.bootstrap  # noqa: F401  (wires the engine seams otto.config reads)
from otto.config import _cron_error, load_workspace
from otto.core.workspace import Clock, Schedule, ScheduleConfig
from otto.runtime.occurrences import (
    CRON_HORIZON_DAYS,
    Occurrence,
    clock_instants,
    compile_declaration,
    cron_instants,
    declaration_diff,
    declared_obligation_occurrences,
    duration_seconds,
    interval_instants,
    obligation_instants,
    occurrences,
    rendered_row_occurrences,
    role_cadences,
    shadow_differences,
    workspace_obligation_occurrences,
)

AFTER = datetime(2027, 1, 6, 12, 0, tzinfo=timezone.utc)  # a Wednesday


class ClockInstantsTests(unittest.TestCase):
    def test_a_cron_fires_at_the_next_matching_minute(self):
        self.assertEqual(cron_instants("5 * * * *", AFTER, count=2),
                         (datetime(2027, 1, 6, 12, 5, tzinfo=timezone.utc),
                          datetime(2027, 1, 6, 13, 5, tzinfo=timezone.utc)))

    def test_a_weekly_cron_lands_on_its_named_weekday(self):
        # 09:00 on Monday, the first after a Wednesday.
        self.assertEqual(cron_instants("0 9 * * 1", AFTER),
                         (datetime(2027, 1, 11, 9, 0, tzinfo=timezone.utc),))

    def test_a_cron_that_matches_nothing_in_the_horizon_yields_nothing(self):
        self.assertEqual(cron_instants("0 0 30 2 *", AFTER,
                                       horizon_days=CRON_HORIZON_DAYS), ())

    def test_an_interval_is_epoch_anchored_not_shifted_by_after(self):
        self.assertEqual(interval_instants("6h", AFTER, count=3),
                         (datetime(2027, 1, 6, 18, 0, tzinfo=timezone.utc),
                          datetime(2027, 1, 7, 0, 0, tzinfo=timezone.utc),
                          datetime(2027, 1, 7, 6, 0, tzinfo=timezone.utc)))
        # The same grid whatever second the caller asks at.
        odd = AFTER.replace(minute=37, second=42)
        self.assertEqual(interval_instants("6h", odd)[0],
                         datetime(2027, 1, 6, 18, 0, tzinfo=timezone.utc))

    def test_a_half_hour_interval_lands_on_the_half_hour(self):
        self.assertEqual(interval_instants("30m", AFTER, count=2),
                         (datetime(2027, 1, 6, 12, 30, tzinfo=timezone.utc),
                          datetime(2027, 1, 6, 13, 0, tzinfo=timezone.utc)))

    def test_a_one_shot_fires_once_and_only_in_the_future(self):
        future = Clock("at", "2027-01-06T14:00:00Z")
        self.assertEqual(clock_instants(future, AFTER),
                         (datetime(2027, 1, 6, 14, 0, tzinfo=timezone.utc),))
        self.assertEqual(clock_instants(Clock("at", "2027-01-06T11:00:00Z"), AFTER), ())

    def test_an_unknown_clock_kind_is_refused(self):
        with self.assertRaises(ValueError):
            clock_instants(Clock("moonphase", "full"), AFTER)

    def test_a_naive_after_is_refused(self):
        with self.assertRaises(ValueError):
            cron_instants("* * * * *", datetime(2027, 1, 6, 12, 0))

    def test_a_malformed_duration_is_refused(self):
        for bad in ("6", "0m", "6 hours", "-3h"):
            with self.assertRaises(ValueError):
                duration_seconds(bad)


class ScheduleOccurrenceTests(unittest.TestCase):
    def test_a_disabled_row_and_a_clockless_row_yield_nothing(self):
        self.assertEqual(occurrences(Schedule("c", "pulse", "check-in", "m.md",
                                              Clock("cron", "5 * * * *"), enabled=False), AFTER), ())
        self.assertEqual(occurrences(Schedule("c", "pulse", "check-in", "m.md", None), AFTER), ())

    def test_an_occurrence_carries_the_provenance_the_row_names(self):
        row = Schedule("catalogue", "pulse", "check-in", "check-ins/catalogue.md",
                       Clock("cron", "5 * * * *"))
        self.assertEqual(occurrences(row, AFTER),
                         (Occurrence(id="pulse", due=datetime(2027, 1, 6, 12, 5, tzinfo=timezone.utc),
                                     binding="catalogue", workstream="check-in",
                                     message="check-ins/catalogue.md"),))

    def test_a_declaration_compiles_in_binding_id_order(self):
        text = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"

[role.curator]
lines = []

[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/pulse.md"
cron = "5 * * * *"

[role.curator.check_ins.deep]
workstream = "audit"
message = "check-ins/deep.md"
interval = "6h"

[bindings.catalogue]
role = "curator"

[bindings.ledger]
role = "curator"
'''
        with tempfile.TemporaryDirectory() as name:
            root = Path(name).resolve()
            (root / "otto.toml").write_text(text, encoding="utf-8")
            schedules = load_workspace(root).config.schedules
        compiled = compile_declaration(schedules, AFTER)
        self.assertEqual([(row.binding, row.id) for row in compiled],
                         [("catalogue", "deep"), ("catalogue", "pulse"),
                          ("ledger", "deep"), ("ledger", "pulse")])
        self.assertEqual(compiled[1].due, datetime(2027, 1, 6, 12, 5, tzinfo=timezone.utc))

    def test_an_empty_declaration_compiles_to_nothing(self):
        self.assertEqual(compile_declaration(ScheduleConfig(), AFTER), ())


class ObligationOccurrenceTests(unittest.TestCase):
    def test_a_daily_obligation_takes_its_time_of_day_from_the_host(self):
        rows = obligation_instants({"id": "reconcile-daily", "role": "accountant",
                                    "due": "daily"},
                                   cadence_cron="0 3 * * *", after=AFTER)
        self.assertEqual(rows, (Occurrence(id="reconcile-daily", role="accountant",
                                           due=datetime(2027, 1, 7, 3, 0, tzinfo=timezone.utc)),))

    def test_a_weekly_obligation_lands_on_its_host_weekday(self):
        rows = obligation_instants({"id": "review-weekly", "role": "accountant",
                                    "due": "weekly"},
                                   cadence_cron="0 9 * * 1", after=AFTER, count=2)
        self.assertEqual([row.due for row in rows],
                         [datetime(2027, 1, 11, 9, 0, tzinfo=timezone.utc),
                          datetime(2027, 1, 18, 9, 0, tzinfo=timezone.utc)])

    def test_a_weekly_obligation_with_a_wildcard_day_keeps_afters_weekday(self):
        rows = obligation_instants({"id": "sweep", "role": "coordinator", "due": "weekly"},
                                   cadence_cron="0 6 * * *", after=AFTER)
        self.assertEqual(rows[0].due, datetime(2027, 1, 13, 6, 0, tzinfo=timezone.utc))
        self.assertEqual(rows[0].due.weekday(), AFTER.weekday())

    def test_an_unknown_due_word_is_refused(self):
        with self.assertRaises(ValueError) as raised:
            obligation_instants({"id": "x", "role": "r", "due": "fortnightly"},
                                cadence_cron="0 0 * * *", after=AFTER)
        self.assertIn("fortnightly", str(raised.exception))


class DeclaredObligationCompilerTests(unittest.TestCase):
    """The loader-backed compiler: selected pack rows plus brief cadences, nothing else.

    ``cadence_cron = "50 */3 * * *"`` is a multi-hour grid (``:50`` every third
    hour), so a ``daily`` and a ``weekly`` obligation over the same cadence prove
    the period selects *days*, not a second grid: one occurrence per obligation
    per period, at the earliest declared grid point strictly after ``after``.
    """

    CADENCE = "50 */3 * * *"
    HOST = ('```otto-host\nname = "accountant"\nsize = "t3.small"\nminutes = 60\n'
            'repos = ["banodoco/otto"]\ncadence_cron = "50 */3 * * *"\n```\n')
    SELECTION = ('version = 1\n\n[workspace]\nname = "sample"\nskill_namespace = "sample-"\n\n'
                 '[[packs]]\nid = "cost-accounting"\norigin = "local"\n'
                 'path = ".otto/packs/cost-accounting"\n')
    # ``review-weekly`` is declared *first* so the compiled order can only come
    # from the compiler's sort, never from the manifest's table order.
    MANIFEST = ('version = 1\nid = "cost-accounting"\nname = "Cost accounting"\n'
                'applies_to = "*"\nbindings = []\n\n'
                '[[contributes.obligations]]\nid = "review-weekly"\nrole = "accountant"\n'
                'due = "weekly"\nclear = "week-reviewed"\n\n'
                '[[contributes.obligations]]\nid = "reconcile-daily"\nrole = "accountant"\n'
                'due = "daily"\nclear = "period-reconciled"\n')
    ROW = {"role": "orchestrator", "binding_id": "lane:runtime/orchestrator",
           "timezone": "Europe/London", "recurrence": "hourly", "due_minutes": [30],
           "check_in": "1h", "session": "runtime-orchestrator"}

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "workspace"
        pack = self.root / ".otto/packs/cost-accounting"
        pack.mkdir(parents=True)
        (self.root / "otto.toml").write_text(self.SELECTION, encoding="utf-8")
        (pack / "pack.toml").write_text(self.MANIFEST, encoding="utf-8")

    def obligations(self):
        """The two rows exactly as the loader yields them: ``(name, body, where)``."""
        return [("review-weekly", {"id": "review-weekly", "role": "accountant",
                                   "due": "weekly", "clear": "week-reviewed"}, 0),
                ("reconcile-daily", {"id": "reconcile-daily", "role": "accountant",
                                     "due": "daily", "clear": "period-reconciled"}, 1)]

    def test_each_period_yields_one_wake_at_the_next_declared_grid_point(self):
        rows = declared_obligation_occurrences(self.obligations(),
                                               {"accountant": self.CADENCE}, AFTER)
        # 12:00 Wednesday: the next ``:50`` on the three-hour grid is 12:50 the same
        # day. The weekly row's cadence day field is ``*``, so it keeps that weekday.
        self.assertEqual([(row.id, row.due) for row in rows],
                         [("reconcile-daily", datetime(2027, 1, 6, 12, 50, tzinfo=timezone.utc)),
                          ("review-weekly", datetime(2027, 1, 6, 12, 50, tzinfo=timezone.utc))])
        self.assertEqual({row.role for row in rows}, {"accountant"})
        self.assertEqual(rows[1].due.weekday(), AFTER.weekday())

    def test_a_weekly_row_lands_on_the_weekday_its_cadence_names(self):
        rows = declared_obligation_occurrences(
            [("review-weekly", {"id": "review-weekly", "role": "accountant",
                                "due": "weekly"}, 0)],
            {"accountant": "50 */3 * * 1"}, AFTER)
        self.assertEqual(rows, (Occurrence(id="review-weekly", role="accountant",
                                           due=datetime(2027, 1, 11, 0, 50,
                                                        tzinfo=timezone.utc)),))
        self.assertEqual(rows[0].due.weekday(), 0)  # the first Monday after Wednesday

    def test_a_brief_with_no_otto_host_block_declares_no_cadence(self):
        briefs = {"zulu": self.HOST.replace('name = "accountant"', 'name = "zulu"'),
                  "accountant": self.HOST, "custodian": "# custodian\n\nNo host block.\n"}
        self.assertEqual(role_cadences(briefs),
                         {"accountant": self.CADENCE, "zulu": self.CADENCE})
        self.assertEqual(list(role_cadences(briefs)), ["accountant", "zulu"])

    def test_an_obligation_whose_role_declares_no_cadence_is_refused(self):
        with self.assertRaises(ValueError) as raised:
            declared_obligation_occurrences(
                [("deslop-sweep-due", {"id": "deslop-sweep-due", "role": "sweep-coordinator",
                                       "due": "weekly"}, 0)],
                {"accountant": self.CADENCE}, AFTER)
        self.assertIn("deslop-sweep-due", str(raised.exception))
        self.assertIn("sweep-coordinator", str(raised.exception))

    def test_the_workspace_entry_point_reads_the_selected_packs(self):
        briefs = {"accountant": self.HOST}
        rows = workspace_obligation_occurrences(self.root, briefs, AFTER)
        self.assertEqual(rows, declared_obligation_occurrences(
            self.obligations(), role_cadences(briefs), AFTER))
        self.assertEqual([row.id for row in rows], ["reconcile-daily", "review-weekly"])

    def test_a_workspace_that_selects_no_pack_declares_no_obligation(self):
        (self.root / "otto.toml").write_text(
            'version = 1\n\n[workspace]\nname = "sample"\nskill_namespace = "sample-"\n',
            encoding="utf-8")
        self.assertEqual(workspace_obligation_occurrences(self.root,
                                                          {"accountant": self.HOST}, AFTER), ())

    def test_the_workspace_entry_point_refuses_a_role_with_no_cadence(self):
        with self.assertRaises(ValueError) as raised:
            workspace_obligation_occurrences(self.root, {}, AFTER)
        self.assertIn("review-weekly", str(raised.exception))
        self.assertIn("accountant", str(raised.exception))

    def test_a_row_across_a_spring_forward_boundary_stays_on_the_utc_grid(self):
        # Europe/London leaves GMT at 01:00 UTC on 2027-03-28, so the local hour
        # 01:00–01:59 never happens: the hourly ``:30`` grid skips it in UTC too.
        rows = rendered_row_occurrences(self.ROW, datetime(2027, 3, 28, 0, 0,
                                                           tzinfo=timezone.utc), count=3)
        self.assertEqual([row.due for row in rows],
                         [datetime(2027, 3, 28, 0, 30, tzinfo=timezone.utc),
                          datetime(2027, 3, 28, 1, 30, tzinfo=timezone.utc),
                          datetime(2027, 3, 28, 2, 30, tzinfo=timezone.utc)])
        london = [row.due.astimezone(ZoneInfo("Europe/London")) for row in rows]
        self.assertEqual([(moment.hour, moment.minute, moment.utcoffset()) for moment in london],
                         [(0, 30, timedelta(0)), (2, 30, timedelta(hours=1)),
                          (3, 30, timedelta(hours=1))])


class ShadowComparisonTests(unittest.TestCase):
    ROW = {"role": "orchestrator", "binding_id": "lane:runtime/orchestrator",
           "timezone": "Europe/London", "recurrence": "hourly", "due_minutes": [0, 30],
           "check_in": "3h", "session": "runtime-orchestrator"}

    def test_a_rendered_row_compiles_to_the_same_typed_occurrence(self):
        rows = rendered_row_occurrences(self.ROW, AFTER, count=2)
        # 12:30 and 13:00 London in January are UTC (GMT).
        self.assertEqual([row.due for row in rows],
                         [datetime(2027, 1, 6, 12, 30, tzinfo=timezone.utc),
                          datetime(2027, 1, 6, 13, 0, tzinfo=timezone.utc)])
        self.assertEqual(rows[0].binding, "lane:runtime/orchestrator")

    def test_shadow_differences_name_each_side(self):
        rendered = rendered_row_occurrences(self.ROW, AFTER, count=2)
        declared = (Occurrence(id="orchestrator", binding="lane:runtime/orchestrator",
                               due=datetime(2027, 1, 6, 12, 30, tzinfo=timezone.utc)),
                    Occurrence(id="orchestrator", binding="lane:runtime/orchestrator",
                               due=datetime(2027, 1, 6, 14, 30, tzinfo=timezone.utc)))
        differences = shadow_differences(declared, rendered)
        self.assertEqual(differences, [
            "declared-only: binding='lane:runtime/orchestrator' id='orchestrator' "
            "due=2027-01-06T14:30:00+00:00",
            "rendered-only: binding='lane:runtime/orchestrator' "
            "due=2027-01-06T13:00:00+00:00",
        ])

    def test_agreeing_sides_report_no_difference(self):
        rendered = rendered_row_occurrences(self.ROW, AFTER, count=1)
        self.assertEqual(shadow_differences(rendered, rendered), [])


class DeclarationDiffTests(unittest.TestCase):
    """URS-1: the upgrade diff explains every schedule an upgrade moves.

    The report names the **document digest** of each side, the **inherited source**
    (``role.<role>.check_ins.<id>``) each row resolves to, the **overrides** a
    ``[[schedules]]`` delta makes, every **changed frequency** and every
    **removal** — so a migration reads what an upgrade does before any timer moves,
    and a delta on one binding is never reported against its sibling.
    """

    BASE = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"

[role.curator]
lines = []

[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/curator-pulse.md"
cron = "5 * * * *"

[role.curator.check_ins.deep]
workstream = "audit"
message = "check-ins/curator-deep.md"
interval = "6h"

[bindings.catalogue]
role = "curator"

[bindings.ledger]
role = "curator"
'''

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.declaration = self.root / "otto.toml"

    def declare(self, text):
        """One declaration read through the real loader, exactly as an upgrade reads it."""
        self.declaration.write_text(text, encoding="utf-8")
        return load_workspace(self.root).config

    def diff(self, before_text, after_text, *, digests=("aa", "bb")):
        return declaration_diff(self.declare(before_text), self.declare(after_text),
                                digest_before=digests[0], digest_after=digests[1])

    def test_the_diff_names_the_document_digest_of_each_side(self):
        lines = self.diff(self.BASE, self.BASE, digests=("before-sha", "after-sha"))
        self.assertEqual(lines[0], "document: sha256 before-sha -> sha256 after-sha")

    def test_one_unchanged_document_reports_one_digest(self):
        lines = self.diff(self.BASE, self.BASE, digests=("same-sha", "same-sha"))
        self.assertEqual(lines[0], "document: sha256 same-sha (unchanged)")

    def test_an_inherited_row_names_the_source_it_resolves_to(self):
        lines = self.diff(self.BASE, self.BASE)
        self.assertIn("inherited: binding='catalogue' id='pulse' "
                      "source='role.curator.check_ins.pulse'", lines)
        self.assertIn("inherited: binding='ledger' id='deep' "
                      "source='role.curator.check_ins.deep'", lines)
        self.assertFalse([line for line in lines if line.startswith("override:")], lines)

    def test_one_binding_delta_is_a_changed_frequency_and_leaves_its_sibling_alone(self):
        after = self.BASE + '''
[[schedules]]
binding = "ledger"
id = "deep"
interval = "1h"
'''
        lines = self.diff(self.BASE, after)
        self.assertIn("changed frequency: binding='ledger' id='deep' "
                      "'interval 6h' -> 'interval 1h'", lines)
        self.assertIn("override: binding='ledger' id='deep' "
                      "source='role.curator.check_ins.deep' fields=clock", lines)
        # The sibling binding the delta never names still inherits the default.
        self.assertIn("inherited: binding='catalogue' id='deep' "
                      "source='role.curator.check_ins.deep'", lines)

    def test_a_removed_row_names_the_source_it_disappeared_from(self):
        after = self.BASE.replace('''
[role.curator.check_ins.deep]
workstream = "audit"
message = "check-ins/curator-deep.md"
interval = "6h"
''', "")
        lines = self.diff(self.BASE, after)
        self.assertIn("removed: binding='catalogue' id='deep' "
                      "source='role.curator.check_ins.deep'", lines)
        self.assertIn("removed: binding='ledger' id='deep' "
                      "source='role.curator.check_ins.deep'", lines)

    def test_an_opt_out_moves_one_field_and_reports_no_changed_frequency(self):
        after = self.BASE + '''
[[schedules]]
binding = "ledger"
id = "deep"
enabled = false
'''
        lines = self.diff(self.BASE, after)
        self.assertIn("override: binding='ledger' id='deep' "
                      "source='role.curator.check_ins.deep' fields=enabled", lines)
        self.assertFalse([line for line in lines if line.startswith("changed frequency:")],
                         lines)

    def test_a_moved_frequency_on_the_role_default_is_reported_for_every_binding(self):
        after = self.BASE.replace('cron = "5 * * * *"', 'cron = "30 * * * *"')
        lines = self.diff(self.BASE, after)
        self.assertIn("changed frequency: binding='catalogue' id='pulse' "
                      "'cron 5 * * * *' -> 'cron 30 * * * *'", lines)
        self.assertIn("changed frequency: binding='ledger' id='pulse' "
                      "'cron 5 * * * *' -> 'cron 30 * * * *'", lines)
        # The field still equals the (moved) default, so the row stays inherited.
        self.assertIn("inherited: binding='catalogue' id='pulse' "
                      "source='role.curator.check_ins.pulse'", lines)

    def test_a_dropped_clock_is_reported_as_a_changed_frequency(self):
        after = self.BASE.replace('''
[role.curator.check_ins.deep]
workstream = "audit"
message = "check-ins/curator-deep.md"
interval = "6h"
''', '''
[role.curator.check_ins.deep]
workstream = "audit"
message = "check-ins/curator-deep.md"
enabled = false
''')
        lines = self.diff(self.BASE, after)
        self.assertIn("changed frequency: binding='catalogue' id='deep' "
                      "'interval 6h' -> 'none'", lines)
        # The default itself moved, so the row still inherits it whole.
        self.assertIn("inherited: binding='catalogue' id='deep' "
                      "source='role.curator.check_ins.deep'", lines)
        self.assertFalse([line for line in lines if line.startswith("override:")], lines)

    def test_a_new_binding_instantiates_the_rows_an_upgrade_adds(self):
        after = self.BASE + '''
[bindings.nightshift]
role = "curator"
'''
        lines = self.diff(self.BASE, after)
        self.assertIn("added: binding='nightshift' id='pulse' "
                      "source='role.curator.check_ins.pulse'", lines)
        self.assertIn("added: binding='nightshift' id='deep' "
                      "source='role.curator.check_ins.deep'", lines)

    def test_an_unchanged_pair_still_names_every_inherited_row(self):
        lines = self.diff(self.BASE, self.BASE)
        self.assertEqual([line for line in lines if line.startswith("document:")], [lines[0]])
        self.assertEqual(len([line for line in lines if line.startswith("inherited:")]), 4)


class CronReaderParityTests(unittest.TestCase):
    """The one cron reader may not silently disagree with the two older ones."""

    CORPUS = (
        "5 * * * *", "*/15 * * * *", "0 9 * * 1", "30 2 1 * *", "0 */3 * * *",
        "15 0 1 1 *", "0 0 * * 0", "0,30 6-18 * * 1-5", "59 23 31 12 *",
        "5/2 * * * *", "0 0 1 */2 *",
    )
    MALFORMED = (
        "", "* * * *", "* * * * * *", "60 * * * *", "* 24 * * *", "*/0 * * * *",
        "1-2-3 * * * *", "a * * * *", "1,,2 * * * *", "5 * * * 8",
    )

    def test_validation_agrees_with_otto_config(self):
        for expression in self.CORPUS:
            self.assertIsNone(_cron_error(expression), expression)
            cron_instants(expression, AFTER)
        for expression in self.MALFORMED:
            self.assertIsNotNone(_cron_error(expression), expression)
            with self.assertRaises(ValueError):
                cron_instants(expression, AFTER)

    def test_the_next_instant_agrees_with_the_controller_reader(self):
        from otto.controller.runner import _cron_next

        for expression in self.CORPUS:
            expected = _cron_next(expression, AFTER)
            compiled = cron_instants(expression, AFTER, count=1)
            self.assertEqual(compiled[0] if compiled else None, expected, expression)


if __name__ == "__main__":
    unittest.main()
