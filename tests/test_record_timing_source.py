"""Owner timing shares date validation with tasks, but never becomes work."""
import unittest

from otto.dated_source import TIMES, read_sources
import test_dated_source as fixture


DOC = "studio::document:brief"
PROJECT = "studio::project:launch"
HEADER = fixture.text(fixture.ASKS).partition("[[item]]")[0]
DATES = '''
[timing]
plan_day = "2028-02-29"
not_before = "2028-02-28T15:00:00Z"
target = "2028-03-01"
deadline = "2028-03-02T03:30:00+05:30"
check_at = "2028-02-29T10:00:00Z"
'''


def document(body):
    return read_sources(fixture.EXAMPLE, [fixture.ASKS], overrides={fixture.ASKS: body})


class RecordTimingSource(unittest.TestCase):
    def test_owner_only_is_an_explicit_record_even_when_undated(self):
        for record in ("document:brief", "project:launch", "piece:first", "campaign:winter/series"):
            with self.subTest(record=record):
                raw = HEADER.replace("document:brief", record) + "[timing]\n"
                bundle = document(raw)
                ref = "studio::" + record
                self.assertEqual(bundle["order"], [ref])
                self.assertEqual(list(bundle["nodes"]), [ref])
                node = bundle["nodes"][ref]
                self.assertEqual((node["kind"], node["record"], node["id"], node["summary"]),
                                 ("record", record, record, record))
                self.assertEqual((node["source"], node["companion"], node["line"]),
                                 (fixture.BRIEF, fixture.ASKS, None))
                self.assertEqual(node["intent"], "proposed")
                self.assertIsNone(node["source_zone"])
                self.assertFalse(set(TIMES).intersection(node))
                for field in ("needs", "requires", "members", "starts", "inherited_holds"):
                    self.assertEqual(node[field], [])
                for field in ("hold", "action", "assignee", "next_actor", "holder", "generation",
                              "subject", "follow_up"):
                    self.assertNotIn(field, node)
                self.assertFalse(bundle["events"])

    def test_all_dates_stay_on_the_owner_without_changing_tasks_or_blocks(self):
        before = fixture.text(fixture.PLAN)
        header, items = before.split("[[item]]", 1)
        timing = DATES + 'intent = "confirmed"\nfollow_up = "role:producer"\n'

        def read(plan):
            return read_sources(fixture.EXAMPLE, overrides={
                fixture.ASKS: 'zone = "Asia/Kolkata"\n' + fixture.text(fixture.ASKS),
                fixture.PLAN: plan})

        old = read(before)
        self.assertNotIn(PROJECT, old["nodes"])
        first = read(header + timing + "[[item]]" + items)
        last = read(before + timing)
        self.assertEqual(first["nodes"], last["nodes"])
        self.assertNotEqual(first["revision"], last["revision"])
        self.assertNotEqual(last["revision"], old["revision"])
        self.assertEqual({k: v for k, v in first["nodes"].items() if k != PROJECT}, old["nodes"])
        node = first["nodes"][PROJECT]
        self.assertEqual([node[k] for k in TIMES], [
            "2028-02-29", "2028-02-28T15:00:00Z", "2028-03-01",
            "2028-03-02T03:30:00+05:30", "2028-02-29T10:00:00Z"])
        self.assertEqual(node["starts"], [node["not_before"]])
        self.assertEqual(node["source_zone"], "Asia/Kolkata")
        self.assertEqual((node["intent"], node["follow_up"]), ("confirmed", "role:producer"))
        self.assertEqual(read(before), old)

    def test_document_requests_and_event_history_remain_independent(self):
        raw = fixture.text(fixture.ASKS) + fixture.EventRecords.encoded(fixture.EventRecords.EVENT)
        old = document(raw)
        new = document(raw + DATES)
        self.assertEqual(old["nodes"][fixture.CHOICE], new["nodes"][fixture.CHOICE])
        self.assertEqual(old["events"], new["events"])
        self.assertEqual(set(new["nodes"]), {DOC, fixture.CHOICE})
        for item in (DOC, "document:brief", "brief"):
            with self.subTest(item=item), self.assertRaises(ValueError):
                event = dict(fixture.EventRecords.EVENT, item=item)
                document(HEADER + DATES + fixture.EventRecords.encoded(event))

    def test_metadata_cannot_satisfy_a_prerequisite_or_join_a_block(self):
        source = fixture.text(fixture.ASKS)
        for key in (DOC, "document:brief", "brief", "other::document:brief"):
            block = '[[item]]\nid="pair"\nkind="block"\nsummary="Both"\n'
            for extra in (f'needs = ["{key}"]', block + f'members = ["A", "{key}"]'):
                with self.subTest(extra=extra), self.assertRaises(ValueError):
                    document(source + '\n' + extra + DATES)
        # Work with the same slug as a record keeps its own three-part key.
        result = document(source.replace('id = "A"', 'id = "brief"') + DATES)
        self.assertEqual(set(result["nodes"]), {DOC, DOC + "::brief"})

    def test_timing_never_hides_unmapped_or_malformed_task_rows(self):
        header = fixture.text(fixture.PLAN).split("[[item]]", 1)[0]
        with self.assertRaisesRegex(ValueError, "incomplete task inventory"):
            read_sources(fixture.EXAMPLE, [fixture.PLAN], overrides={fixture.PLAN: header + DATES})
        with self.assertRaisesRegex(ValueError, "incomplete task inventory"):
            read_sources(fixture.EXAMPLE, overrides={
                fixture.PLAN: fixture.text(fixture.PLAN).rsplit("[[item]]", 1)[0] + DATES})
        with self.assertRaisesRegex(ValueError, "task header"):
            read_sources(fixture.EXAMPLE, [fixture.PLAN], overrides={
                fixture.PLAN: header + DATES,
                fixture.TASKS: fixture.text(fixture.TASKS).replace("Depends on", "Depends")})

    def test_explicit_opt_in_and_only_the_narrow_table_are_permitted(self):
        for extra in ("", "item=[]", "timing=true", "[[timing]]", DATES + DATES,
                      "item=[]\n[timing]", 'item="invalid"\n[timing]', "[timing.extra]",
                      '[[item]]\nid="a"\nkind="record"\n', "target='2027-01-11'"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                document(HEADER + extra)
        for key in ("id", "kind", "ref", "record", "source", "workspace", "line", "summary",
                    "action", "needs", "members", "assignee", "next_actor", "holder", "subject",
                    "generation", "hold", "zone", "source_zone", "event", "item", "requires"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "timing table"):
                document(HEADER + DATES + key + ' = "untrusted"\n')

    def test_confirmed_requires_only_a_typed_follow_up(self):
        for bad in ('intent = "confirmed"', 'intent = "done"', 'follow_up = "owner"',
                    'follow_up = "role:Producer"', 'intent = 1', 'follow_up = []'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                document(HEADER + DATES + bad)
        confirmed = HEADER + '[timing]\nintent="confirmed"\nfollow_up="person:owner"'
        node = document(confirmed)["nodes"][DOC]
        self.assertEqual(node["follow_up"], "person:owner")
        self.assertFalse(set(TIMES).intersection(node))

    def test_record_dates_use_task_parsing_and_ordering_rules(self):
        for bad in ('target=2027-01-11', 'plan_day="2027-01-11T12:00Z"', 'target="2027-02-29"',
                    'check_at="2027-01-11T12:00"', 'deadline="2027-01-11T12:00-00:00"',
                    'not_before="2027-01-12"\ndeadline="2027-01-11"',
                    'not_before="2027-01-11T01:00-07:00"\ndeadline="2027-01-11T01:30-06:00"'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                document(HEADER + "[timing]\n" + bad)
        mixed = HEADER + '[timing]\nnot_before="2027-01-11T23:00Z"\ndeadline="2027-01-11"'
        self.assertIsNone(document(mixed)["nodes"][DOC]["source_zone"])
        self.assertEqual(document('zone="UTC"\n' + mixed)["nodes"][DOC]["source_zone"], "UTC")
        with self.assertRaisesRegex(ValueError, "earliest start after deadline"):
            document('zone="Asia/Tokyo"\n' + mixed)
