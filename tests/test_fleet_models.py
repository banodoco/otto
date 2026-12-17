"""Model requests are part of the private first prompt and never grants."""
from collections import Counter
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

from otto.managed_models import assignment, load_profile, permit_fragment

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import fleet_operations as fleet


class ManagedModels(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile(fleet.ROOT / "dev")

    def test_requests_and_independent_reviews(self):
        data = fleet.snapshot()
        self.assertEqual(data["managed_profile"], "modal-v1")
        self.assertFalse(data["live_authority"])
        self.assertNotIn("Release lead unassigned", data["holds"])
        self.assertNotIn("lead preflight FQ-0 open", data["holds"])
        self.assertEqual(permit_fragment(self.profile), {"managed_profile": "modal-v1"})
        adapter = data["cards"]["task:fleet-qualification/FQ-1b"]
        self.assertEqual(adapter["requested"]["role"], "N")
        self.assertIn("task:session-log-backup/LB-3", adapter["dependencies"])
        roles = Counter()
        for row in data["cards"].values():
            request = row["requested"]
            if row["kind"] in {"trial", "lead"}:
                self.assertIsNone(request)
                continue
            roles[request["role"]] += 1
            if row["kind"] == "review":
                self.assertEqual(request["role"], "completion_reviewer")
                self.assertTrue(request["read_only"] and request["independent"])
                self.assertNotIn("helper", request)
            else:
                self.assertEqual(request["role"], row["route"])
            if request["role"] in ("S", "completion_reviewer"):
                self.assertEqual((request["model"], request["effort"]), ("gpt-6.3-astra", "high"))
            elif request["role"] == "X":
                self.assertEqual((request["provider"], request["model"]), ("modal-glm", "GLM-5.4"))
            else:
                self.assertEqual(request["model"], "deepseek-ai/DeepSeek-V4.1-Flash-1214")
        self.assertEqual(roles, {"N": 14, "X": 19, "S": 1, "completion_reviewer": 8})

    def test_frozen_brief_includes_delegation(self):
        cards = fleet.plan()
        for card in cards.values():
            card["done"] = True
        for route in ("N", "X", "S"):
            key = next(k for k, v in cards.items() if v["kind"] == "worker" and v["route"] == route)
            cards[key]["done"] = False
            draft = fleet.brief(cards, key)
            cards[key]["done"] = True
            self.assertIn(self.profile[route]["model"], draft["text"])
            self.assertIn(self.profile["N"]["model"], draft["text"])
            self.assertEqual("Delegate most" in draft["text"], route != "N")
            self.assertEqual("helper" in draft["requested"], route != "N")
            self.assertEqual(hashlib.sha256(draft["text"].encode()).hexdigest(), draft["draft_sha256"])

    def test_alternatives_do_not_silently_change_the_astrid_selector(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "managed-models.toml"
            text = (fleet.ROOT / "dev" / path.name).read_text()
            path.write_text(text.replace("modal-v1", "other"))
            self.assertEqual(load_profile(tmp, "other")["name"], "other")
            with self.assertRaises(ValueError):
                load_profile(tmp, "modal-v1")
            with self.assertRaises(ValueError):
                permit_fragment(load_profile(tmp))
            path.write_text(text.replace("GLM-5.4", "alias"))
            with self.assertRaises(ValueError):
                permit_fragment(load_profile(tmp))
            path.write_text(text.replace('effort = "high"', 'effort = ""'))
            with self.assertRaises(ValueError):
                load_profile(tmp)
        with self.assertRaises(ValueError):
            assignment(self.profile, kind="worker", route="unknown")
