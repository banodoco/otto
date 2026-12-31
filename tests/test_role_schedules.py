"""URS-1: the declared check-in defaults, the ``(binding, id)`` delta and its refusals.

The declaration surface is three concepts and no more: the **role** carries the
inherited ``[role.<id>.check_ins.<name>]`` defaults, the **binding** is the one
instance, and a ``[[schedules]]`` row moves exactly one ``(binding, id)`` — so a
delta can never shadow a sibling by table order or a generic deep merge.  Every
refusal fires at instantiation and names the file and the field: an unknown
``binding``, a check-in its role does not declare, a repeated identity field, a
second clock selector on one row, an unknown key, a malformed clock, and a
declared **active** check-in with no remaining clock.  A workspace that declares
neither surface keeps today's behaviour exactly.
"""
from pathlib import Path
import tempfile
import tomllib
import unittest

# Entering the composition root wires the engine seams ``otto.config`` reads
# through, exactly as the other declaration suites reach them.
import otto.bootstrap  # noqa: F401
from otto.config import _cron_error, compose_organisation_declarations, load_workspace
from otto.core.workspace import Clock, Schedule
from otto.ids import LocatedError
from otto.runtime.role_spec import parse_cron_minutes


MINIMAL = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"
'''

CURATOR = '''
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


def inherited(binding, name):
    """The row ``binding`` inherits for ``name`` before any delta moves it."""
    return {"pulse": Schedule(binding, "pulse", "check-in", "check-ins/curator-pulse.md",
                              Clock("cron", "5 * * * *")),
            "deep": Schedule(binding, "deep", "audit", "check-ins/curator-deep.md",
                             Clock("interval", "6h"))}[name]


class RoleSchedulesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.config = self.root / "otto.toml"

    def load(self, text):
        self.config.write_text(text, encoding="utf-8")
        return load_workspace(self.root).config.schedules

    def refuse(self, text, needle, message):
        self.config.write_text(text, encoding="utf-8")
        with self.assertRaises(LocatedError) as raised:
            load_workspace(self.root)
        self.assertEqual(str(raised.exception),
                         f"otto.toml:{self.at(text, needle)}: {message}")

    def at(self, text, needle, *, occurrence=1):
        found = [number for number, line in enumerate(text.splitlines(), 1)
                 if needle in line]
        if len(found) < occurrence:
            raise AssertionError(f"{needle!r} occurrence {occurrence} not found")
        return found[occurrence - 1]

    # -- acceptance -------------------------------------------------------- #

    def test_a_workspace_declaring_neither_surface_keeps_todays_behaviour(self):
        schedules = self.load(MINIMAL)
        self.assertEqual(schedules.check_ins, {})
        self.assertEqual(schedules.resolved, {})

    def test_a_binding_inherits_every_default_its_role_declares(self):
        schedules = self.load(MINIMAL + CURATOR)
        self.assertEqual([row.name for row in schedules.check_ins["curator"]],
                         ["pulse", "deep"])
        self.assertEqual(schedules.for_binding("catalogue"),
                         (inherited("catalogue", "pulse"), inherited("catalogue", "deep")))
        self.assertEqual(schedules.for_binding("ledger"),
                         (inherited("ledger", "pulse"), inherited("ledger", "deep")))
        self.assertEqual(len(schedules.resolved), 4)

    def test_a_delta_moves_one_binding_and_leaves_every_sibling_identical(self):
        delta = '''
[[schedules]]
binding = "catalogue"
id = "pulse"
cron = "5 */2 * * *"
message = "agent/check-ins/catalogue.md"
'''
        baseline = self.load(MINIMAL + CURATOR).resolved
        schedules = self.load(MINIMAL + CURATOR + delta)
        self.assertEqual(
            schedules.resolved[("catalogue", "pulse")],
            Schedule("catalogue", "pulse", "check-in", "agent/check-ins/catalogue.md",
                     Clock("cron", "5 */2 * * *")))
        # Every other row is the row the same declaration resolved without the
        # delta — the sibling binding and the untouched sibling check-in alike.
        self.assertEqual(dict(schedules.resolved),
                         {**baseline, ("catalogue", "pulse"): schedules.resolved[
                             ("catalogue", "pulse")]})
        self.assertEqual(schedules.resolved[("ledger", "pulse")],
                         inherited("ledger", "pulse"))

    def test_a_delta_supplies_the_clock_a_default_leaves_open(self):
        text = MINIMAL + '''
[role.curator]
lines = []

[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/curator-pulse.md"

[bindings.catalogue]
role = "curator"

[[schedules]]
binding = "catalogue"
id = "pulse"
cron = "5 * * * *"
'''
        schedules = self.load(text)
        self.assertEqual(schedules.resolved[("catalogue", "pulse")],
                         inherited("catalogue", "pulse"))

    def test_a_one_shot_at_clock_is_read_as_one_atomic_choice(self):
        text = MINIMAL + '''
[role.curator]
lines = []

[role.curator.check_ins.recheck]
workstream = "check-in"
message = "check-ins/recheck.md"
at = "2027-01-01T14:00:00Z"

[bindings.catalogue]
role = "curator"
'''
        schedules = self.load(text)
        self.assertEqual(schedules.resolved[("catalogue", "recheck")].clock,
                         Clock("at", "2027-01-01T14:00:00Z"))

    def test_enabled_false_opts_one_binding_out_and_leaves_its_sibling_on(self):
        delta = '''
[[schedules]]
binding = "catalogue"
id = "deep"
enabled = false
'''
        schedules = self.load(MINIMAL + CURATOR + delta)
        self.assertEqual(schedules.resolved[("catalogue", "deep")],
                         Schedule("catalogue", "deep", "audit", "check-ins/curator-deep.md",
                                  Clock("interval", "6h"), enabled=False))
        self.assertEqual(schedules.resolved[("ledger", "deep")], inherited("ledger", "deep"))

    def test_an_inactive_default_with_no_clock_is_a_parked_check_in(self):
        text = MINIMAL + '''
[role.nightwatch]
lines = []

[role.nightwatch.check_ins.idle]
workstream = "check-in"
message = "check-ins/idle.md"
enabled = false

[bindings.watch]
role = "nightwatch"
'''
        schedules = self.load(text)
        self.assertEqual(schedules.resolved[("watch", "idle")],
                         Schedule("watch", "idle", "check-in", "check-ins/idle.md",
                                  None, enabled=False))

    # -- refusals ---------------------------------------------------------- #

    def test_an_unknown_binding_is_refused(self):
        row = ('[[schedules]]\nbinding = "nowhere"\nid = "pulse"\n'
               'cron = "0 * * * *"\n')
        self.refuse(MINIMAL + CURATOR + row, 'binding = "nowhere"',
                    "schedules.binding names unknown binding 'nowhere'; declare it as "
                    "[bindings.nowhere]")

    def test_an_unknown_check_in_id_is_refused(self):
        row = ('[[schedules]]\nbinding = "catalogue"\nid = "nope"\n'
               'cron = "0 * * * *"\n')
        self.refuse(MINIMAL + CURATOR + row, 'id = "nope"',
                    "schedules.id names unknown check-in 'nope'; role 'curator' "
                    "declares pulse, deep")

    def test_a_binding_whose_role_declares_no_check_in_is_refused(self):
        text = MINIMAL + '''
[role.solo]
lines = []

[bindings.only]
role = "solo"

[[schedules]]
binding = "only"
id = "pulse"
cron = "0 * * * *"
'''
        self.refuse(text, 'id = "pulse"',
                    "schedules.id names unknown check-in 'pulse'; role 'solo' declares none")

    def test_a_schedule_may_not_repeat_an_identity_field(self):
        for name, value in (("role", '"other"'), ("scope", '"lane:elsewhere"'),
                            ("board", '"example/team#1"'), ("host", '"host-9"'),
                            ("session", '"session-9"'), ("grant", '"grant-9"'),
                            ("generation", "3")):
            with self.subTest(name=name):
                row = (f'[[schedules]]\nbinding = "catalogue"\nid = "pulse"\n'
                       f'cron = "0 * * * *"\n{name} = {value}\n')
                self.refuse(
                    MINIMAL + CURATOR + row, f"{name} = {value}",
                    f"schedules.{name} is an identity field: a persisted schedule names "
                    "its binding and id and repeats no role, scope, board, host, "
                    "session, grant or generation")

    def test_a_row_may_not_name_two_clock_selectors(self):
        row = ('[[schedules]]\nbinding = "catalogue"\nid = "pulse"\n'
               'cron = "0 * * * *"\ninterval = "1h"\n')
        self.refuse(MINIMAL + CURATOR + row, 'interval = "1h"',
                    "schedules.interval is a second clock selector; a schedule names "
                    "exactly one of cron, interval or at")

    def test_a_default_may_not_name_two_clock_selectors(self):
        text = MINIMAL + '''
[role.curator]
lines = []

[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/curator-pulse.md"
at = "2027-01-01T14:00:00Z"
cron = "5 * * * *"
'''
        self.refuse(text, 'cron = "5 * * * *"',
                    "role.curator.check_ins.pulse.cron is a second clock selector; a "
                    "schedule names exactly one of cron, interval or at")

    def test_an_active_check_in_with_no_remaining_clock_is_refused(self):
        text = MINIMAL + '''
[role.curator]
lines = []

[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/curator-pulse.md"

[bindings.catalogue]
role = "curator"
'''
        self.refuse(text, "[role.curator.check_ins.pulse]",
                    "role.curator.check_ins.pulse is an active check-in for binding "
                    "'catalogue' with no clock; name cron, interval or at, or set "
                    "enabled = false")

    def test_a_default_no_binding_instantiates_owes_no_clock(self):
        # A pinned template ships defaults, not executable schedules: an inert
        # default (no binding names its role) is never a missing clock.
        text = MINIMAL + '''
[role.curator]
lines = []

[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/curator-pulse.md"
'''
        self.assertEqual(self.load(text).resolved, {})

    def test_an_unknown_key_is_refused_on_each_surface(self):
        row = ('[[schedules]]\nbinding = "catalogue"\nid = "pulse"\n'
               'cron = "0 * * * *"\ndue = "daily"\n')
        self.refuse(MINIMAL + CURATOR + row, 'due = "daily"',
                    "unknown key 'due' in schedules")
        default = MINIMAL + '''
[role.curator]
lines = []

[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/curator-pulse.md"
cron = "5 * * * *"
cadence = "1h"
'''
        self.refuse(default, 'cadence = "1h"',
                    "unknown key 'cadence' in role.curator.check_ins.pulse")

    def test_a_malformed_cron_is_refused(self):
        for expression, reason in (
                ("5 * *", "expected five fields, got 3"),
                ("5 25 * * *", "hour field '25' names a value outside 0..23"),
                ("60 * * * *", "minute field '60' names a value outside 0..59"),
                ("5 0 32 * *", "day of month field '32' names a value outside 1..31"),
                ("*/0 * * * *",
                 "minute field '*/0' has a step '0' that is not a positive number"),
                ("*/ * * * *",
                 "minute field '*/' has a step '' that is not a positive number"),
                ("1-5/ * * * *",
                 "minute field '1-5/' has a step '' that is not a positive number"),
                ("5-1 * * * *", "minute field '5-1' runs backwards from '5' to '1'"),
                ("5 * * * mon", "day of week field 'mon' names 'mon', which is not a number")):
            with self.subTest(expression=expression):
                row = ('[[schedules]]\nbinding = "catalogue"\nid = "pulse"\n'
                       f'cron = "{expression}"\n')
                self.refuse(
                    MINIMAL + CURATOR + row, f'cron = "{expression}"',
                    "schedules.cron is not a five-field cron expression: " + reason)

    def test_a_malformed_clock_value_is_refused(self):
        for name, value, reason in (
                ("interval", "soon", "must be a duration such as '30m' or '3h'"),
                ("at", "tomorrow",
                 "is not an ISO-8601 instant such as '2027-01-01T14:00:00Z'"),
                ("at", "2027-01-01T14:00:00",
                 "must name UTC, as a trailing 'Z' or '+00:00'")):
            with self.subTest(name=name, value=value):
                text = MINIMAL + f'''
[role.curator]
lines = []

[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/curator-pulse.md"
{name} = "{value}"
'''
                self.refuse(text, f'{name} = "{value}"',
                            f"role.curator.check_ins.pulse.{name} {reason}")


class _FakeEntry:
    def __init__(self, declarations):
        self.declarations = tuple(declarations)


class _FakeBundle:
    """The narrow surface ``organisation_declarations`` reads: fragment text by path."""

    def __init__(self, fragments):
        self.entry = _FakeEntry(fragments)
        self.contents = dict(fragments)


class LoaderCompositionTests(unittest.TestCase):
    """A template's role defaults compose by role ID (URS-1).

    ``compose_organisation_declarations`` layers a selected organisation's
    declarations beneath the workspace's. A ``[role.<id>]`` default declared once
    in a fragment must reach every workspace that binds the role even when that
    workspace authors its own role table, so the template can tell a role what to
    do without the workspace restating it — while a workspace's own delta for one
    field leaves every sibling row byte-identical.
    """

    FRAGMENT = 'templates/delivery/declarations.toml'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.config = self.root / "otto.toml"

    def load(self, text):
        self.config.write_text(text, encoding="utf-8")
        return load_workspace(self.root).config.schedules

    #: A fragment's inherited defaults: one role with two check-ins.
    DEFAULTS = '''
[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/curator-pulse.md"
cron = "5 * * * *"

[role.curator.check_ins.deep]
workstream = "audit"
message = "check-ins/curator-deep.md"
interval = "6h"
'''

    def compose(self, workspace_text, fragment_text=None):
        bundle = _FakeBundle({self.FRAGMENT: fragment_text or self.DEFAULTS})
        return compose_organisation_declarations(tomllib.loads(workspace_text), bundle)

    def test_a_workspace_that_authors_its_role_still_inherits_the_template_defaults(self):
        workspace = MINIMAL + '''
[role.curator]
lines = []

[bindings.catalogue]
role = "curator"
'''
        # The composed role table is exactly the effective declaration a fresh
        # creation would have written: the workspace's ``lines`` beside the
        # fragment's two inherited check-ins.
        effective = MINIMAL + '''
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
'''
        self.assertEqual(self.compose(workspace), tomllib.loads(effective))
        # ...and the effective declaration resolves through the real resolver.
        schedules = self.load(effective)
        self.assertEqual(schedules.resolved[("catalogue", "deep")],
                         Schedule("catalogue", "deep", "audit", "check-ins/curator-deep.md",
                                  Clock("interval", "6h")))

    def test_an_authored_check_in_moves_one_field_and_inherits_the_rest(self):
        workspace = MINIMAL + '''
[role.curator.check_ins.pulse]
cron = "5 */2 * * *"

[bindings.catalogue]
role = "curator"
'''
        composed = self.compose(workspace)["role"]["curator"]["check_ins"]
        self.assertEqual(composed["pulse"],
                         {"workstream": "check-in",
                          "message": "check-ins/curator-pulse.md",
                          "cron": "5 */2 * * *"})
        # The sibling check-in the workspace never named is untouched.
        self.assertEqual(composed["deep"],
                         {"workstream": "audit", "message": "check-ins/curator-deep.md",
                          "interval": "6h"})

    def test_a_moved_clock_replaces_the_inherited_one_rather_than_adding_a_second(self):
        workspace = MINIMAL + '''
[role.curator.check_ins.pulse]
at = "2027-01-01T00:00:00Z"
'''
        composed = self.compose(workspace)["role"]["curator"]["check_ins"]["pulse"]
        self.assertEqual(composed, {"workstream": "check-in",
                                    "message": "check-ins/curator-pulse.md",
                                    "at": "2027-01-01T00:00:00Z"})
        self.assertNotIn("cron", composed)

    def test_a_fragment_line_with_an_unclaimed_name_is_inherited(self):
        workspace = MINIMAL + '''
[[role.curator.lines]]
name = "status"
to = "owner"
purpose = "report"
tier = "standard"
when = "every check-in"
reply_within = "30m"
'''
        fragment = '''
[[role.curator.lines]]
name = "escalate"
to = "owner"
purpose = "escalate"
tier = "interrupt"
when = "a blocking finding"
'''
        composed = self.compose(workspace, fragment_text=fragment)["role"]["curator"]["lines"]
        self.assertEqual([row["name"] for row in composed], ["status", "escalate"])

    def test_a_fragment_with_no_role_table_leaves_the_workspace_untouched(self):
        workspace = MINIMAL + '''
[role.curator]
lines = []
'''
        composed = self.compose(workspace, fragment_text='[kinds.release]\nname = "releases"\n')
        self.assertEqual(composed["role"], {"curator": {"lines": []}})

    def test_a_malformed_authored_role_table_is_left_for_the_validators(self):
        workspace = 'version = 1\nrole = "curator"\n\n[workspace]\nname = "sample"\n'
        self.assertEqual(self.compose(workspace)["role"], "curator")


class CronConformanceTests(unittest.TestCase):
    """The declaration's cron dialect is the runtime's (URS-1).

    The declaration (``otto/config.py::_cron_error``) and the runtime
    (``otto/runtime/role_spec.py::parse_cron_minutes``) must accept exactly the
    same numeric five-field dialect — weekend ``0``/``7`` Sunday, ``N``, ``N-M``,
    ``N,M`` and ``/S`` alike — or a row one writer calls valid is a value another
    reader silently zeroes. ``#1351`` proved the weekday parity inside the runtime;
    this pins the declaration to the same reader.
    """

    #: Expressions the diff between the two readers would have to explain, in
    #: both directions: accepted forms (including both Sunday spellings) and every
    #: refusal the declaration's own table names.
    CASES = (
        "5 * * * *", "*/5 0 * * *", "0 0 1 1 0", "0 0 1 1 7",
        "1-5/2 * * * *", "0,15,30,45 * * * *", "0 9-17 * * 1-5", "59 23 31 12 6",
        "*/ * * * *", "1-5/ * * * *", "*/0 * * * *", "60 * * * *",
        "5 24 * * *", "5 * 0 * *", "5 * 32 * *", "5 * * 0 *",
        "5 * * 13 *", "5 * * * 8", "5-1 * * * *", "5 * *", "mon * * * *",
    )

    def test_the_declaration_and_the_runtime_read_one_cron_dialect(self):
        for expression in self.CASES:
            with self.subTest(expression=expression):
                try:
                    parse_cron_minutes(expression)
                except ValueError:
                    runtime_accepts = False
                else:
                    runtime_accepts = True
                self.assertEqual(
                    _cron_error(expression) is None, runtime_accepts,
                    f"the declaration and the runtime disagree on {expression!r}")


if __name__ == "__main__":
    unittest.main()
