"""One source change must agree across both private views and the simulator."""
from datetime import datetime
import json
import subprocess
from unittest.mock import patch

from test_dated_work import CLOCK, DatedCase, PROJECT


class InsertAndReturn(DatedCase):
    def role_views(self):
        def read(view):
            raw = self.invoke("today", "--view", view, "--at", CLOCK["at"],
                              "--zone", "UTC", "--week", "2027-01-11", "--json")
            report = json.loads(raw)
            self.assertFalse(report["dispatch"])
            self.assertEqual(len(report["items"]), len({i["ref"] for i in report["items"]}))
            return report["revision"], {i["id"]: i for i in report["items"]}

        with patch("otto.dated_cli.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromisoformat(CLOCK["at"])
            current, owner = read("chairman")
            revision, lead = read("lead")
        self.assertEqual(current, revision)
        self.assertEqual(current, self.snapshot()["revision"])
        for key in owner:
            self.assertEqual(owner[key], lead[key])
        self.assertEqual({i["id"] for i in lead.values() if i["eligible"]},
                         {i["id"] for i in self.rows().values() if i["eligible"]})
        return owner, lead

    def test_insert_two_checks_then_reopen_one_after_single_return(self):
        self.confirm()
        self.finish("A")
        self.finish("V")
        self.finish("C")
        owner, lead = self.role_views()
        self.assertEqual(list(owner), ["D"])
        self.assertTrue(owner["D"]["eligible"] and lead["E"]["eligible"])
        before = self.snapshot()
        proposal = json.loads(self.invoke("work", "insert", "@" + str(self.root / "insert.json"),
                                          "--at", CLOCK["at"], "--zone", "UTC", "--json"))
        self.assertEqual(set(proposal["newly_blocked"]), {PROJECT + "D", PROJECT + "E"})
        self.assertFalse(proposal["applied"] or proposal["can_apply"] or proposal["dispatch"])
        self.assertEqual(before, self.snapshot())

        # Emulate normal source review of both files in the disposable fixture.
        for flags in (["--check"], []):
            subprocess.run(["git", "apply", *flags, "-"], input=proposal["patch"],
                           cwd=self.root, text=True, capture_output=True, check=True)
        self.assertEqual(self.snapshot()["revision"], proposal["after_revision"])
        owner, lead = self.role_views()
        self.assertFalse(owner["D"]["eligible"] or lead["E"]["eligible"])
        self.assertTrue(all(lead[k]["state"] == "proposed" for k in ("print-art", "print-copy")))
        self.assertTrue(all(lead[k]["source_held"] for k in ("print-art", "print-copy")))

        # The synthetic producer checked the opening and appointed two holders.
        self.substitute(self.tasks, "[ ] Held for source entry conditions", "[ ]")
        self.substitute(self.project, 'intent = "proposed"', 'intent = "confirmed"')
        for key in ("print-art", "print-copy"):
            label = f'id = "{key}"'
            replacement = (label + f'\nholder = "agent:{key}"\ngeneration = 1'
                           f'\nsubject = "{key}-v1"')
            self.substitute(self.project, label, replacement)
        owner, lead = self.role_views()
        self.assertEqual({k for k in lead if lead[k]["eligible"]}, {"print-art", "print-copy"})
        self.assertFalse(owner["D"]["eligible"])
        self.assertEqual(self.finish("print-copy")["newly_ready"], [PROJECT + "E"])
        owner, lead = self.role_views()
        self.assertTrue(lead["E"]["eligible"])
        self.assertFalse(owner["D"]["eligible"])
        self.assertEqual(self.finish("print-art")["newly_ready"], [PROJECT + "D"])
        owner, lead = self.role_views()
        self.assertEqual(list(owner), ["D"])
        self.assertTrue(owner["D"]["eligible"])
        self.finish("D")
        self.assertEqual(self.role_views()[0], {})
        self.record("print-art", "reopen", evidence="Use a wider margin")
        owner, lead = self.role_views()
        self.assertEqual(list(owner), ["D"])
        self.assertFalse(owner["D"]["eligible"])
        self.assertEqual(owner["D"]["stale_events"], ["D-accept"])
        self.assertTrue(lead["E"]["eligible"])
        self.assertEqual(owner["D"]["deadline"], "2027-01-11T16:00:00Z")
