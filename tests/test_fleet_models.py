"""Model requests are part of the private first prompt and never grants.

Every expectation here is derived from the workspace's ``model-routing.yaml``:
the profile is data, so a route may be added, changed or deleted without any
Python edit. Nothing in this file asserts a vendor model literal.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

from otto.managed_models import (
    RESERVED_KEYS,
    assignment,
    instructions,
    load_profile,
    permit_fragment,
)

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import fleet_operations as fleet

DEV = Path(__file__).resolve().parents[1] / "dev"
DEV_ROUTING = DEV / "model-routing.yaml"

#: A workspace profile whose route names, models and roles are nothing like dev's.
CUSTOM = """\
default_route: fast

defaults_by_role:
  worker: fast
  reviewer: check

aliases:
  shortcut: local/fast-model

routes:
  fast:
    model: local/fast-model
    effort: low
    use_for: Cheap routine edits
  big:
    model: local/big-model
    effort: high
    delegate_to: fast
    use_for: Hard architecture
  check:
    model: local/review-model
    read_only: true
    independent: true
    use_for: Independent reviews
  taste:
    model: local/taste-model
    read_only: true
    use_for: Editorial taste
  plan_judgment:
    model: local/review-model
    read_only: true
    independent: true
    use_for: Plan sense-checks
"""


def write_routing(directory, text: str) -> Path:
    """Write one routing file into ``directory`` and return its path."""
    path = Path(directory) / "model-routing.yaml"
    path.write_text(text, encoding="utf-8")
    return path


class ManagedModels(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile(fleet.ROOT / "dev")

    def test_profile_is_the_workspace_routing_file(self):
        self.assertEqual(Path(self.profile["path"]).resolve(), DEV_ROUTING.resolve())
        self.assertEqual(self.profile["name"], DEV_ROUTING.stem)
        self.assertEqual(self.profile["default_route"], "N")
        self.assertEqual(self.profile["defaults_by_role"]["worker"], "N")
        self.assertTrue(self.profile["sha256"])
        self.assertTrue(permit_fragment(self.profile)["routing_sha256"])
        # Top-level access mirrors ``routes`` and stays clear of profile keys.
        for name, entry in self.profile["routes"].items():
            self.assertNotIn(name, RESERVED_KEYS)
            self.assertEqual(self.profile[name], entry)

    def test_requests_and_independent_reviews(self):
        data = fleet.snapshot()
        self.assertEqual(data["managed_profile"], self.profile["name"])
        self.assertFalse(data["live_authority"])
        self.assertNotIn("Release lead unassigned", data["holds"])
        self.assertNotIn("lead preflight FQ-0 open", data["holds"])
        self.assertEqual(permit_fragment(self.profile),
                         {"managed_profile": self.profile["name"],
                          "routing_sha256": self.profile["sha256"]})
        adapter = data["cards"]["task:fleet-qualification/FQ-1b"]
        self.assertEqual(adapter["requested"]["role"], "N")
        self.assertIn("task:session-log-backup/LB-3", adapter["dependencies"])
        routes = self.profile["routes"]
        reviewer = self.profile["defaults_by_role"]["reviewer"]
        roles = Counter()
        for row in data["cards"].values():
            request = row["requested"]
            if row["kind"] in {"trial", "lead"}:
                self.assertIsNone(request)
                continue
            roles[request["role"]] += 1
            self.assertIn(request["role"], routes)
            self.assertEqual(request["model"], routes[request["role"]]["model"])
            self.assertEqual(request["effort"], routes[request["role"]]["effort"])
            if row["kind"] == "review":
                # A verdict binds the review route, never the evidence route.
                self.assertEqual(request["role"], reviewer)
                self.assertTrue(request["read_only"] and request["independent"])
                self.assertNotIn("helper", request)
            else:
                self.assertEqual(request["role"], row["route"])
            helper = routes[request["role"]]["delegate_to"]
            if helper and row["kind"] != "review":
                self.assertEqual(request["helper"]["model"], routes[helper]["model"])
            else:
                self.assertNotIn("helper", request)
        # The seven R rows plus the startup RS1 are the independent stops.
        self.assertEqual(roles[reviewer], 8)
        self.assertEqual(set(roles), {"N", "X", "S", reviewer})


    def test_instructions_name_model_effort_and_limits(self):
        fast = self.profile[self.profile["default_route"]]
        text = instructions(assignment(self.profile, kind="worker", route=None),
                            routing=self.profile)
        self.assertIn(fast["model"], text)
        self.assertIn(f"provider {fast['provider']}", text)
        self.assertIn(f"effort {fast['effort']}", text)
        self.assertIn(self.profile["sha256"], text)
        review = instructions(assignment(self.profile, kind="review", route=None))
        self.assertIn("Read-only", review)
        self.assertIn("Independent", review)
        delegating = next(name for name, entry in self.profile["routes"].items()
                          if entry["delegate_to"])
        request = assignment(self.profile, kind="worker", route=delegating)
        self.assertIn("Delegate most", instructions(request))
        with self.assertRaises(ValueError):
            instructions(None)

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

    def test_a_custom_profile_routes_every_kind_dynamically(self):
        with TemporaryDirectory() as tmp:
            profile = load_profile(path=write_routing(tmp, CUSTOM))
            self.assertEqual(profile["name"], "model-routing")
            self.assertEqual(profile["defaults_by_role"]["reviewer"], "check")
            worker = assignment(profile, kind="worker", route=None)
            self.assertEqual(worker["model"], "local/fast-model")
            self.assertEqual(worker["provider"], "local")
            self.assertEqual(worker["effort"], "low")
            big = assignment(profile, kind="worker", route="big")
            self.assertEqual(big["model"], "local/big-model")
            self.assertEqual(big["helper"]["model"], "local/fast-model")
            review = assignment(profile, kind="review", route=None)
            self.assertEqual(review["model"], "local/review-model")
            self.assertTrue(review["read_only"] and review["independent"])
            taste = assignment(profile, kind="review", route="taste")
            self.assertEqual(taste["model"], "local/taste-model")
            self.assertTrue(taste["read_only"])
            self.assertEqual(assignment(profile, kind="plan_judgment", route=None)["model"],
                             "local/review-model")
            self.assertIsNone(assignment(profile, kind="lead", route="fast"))
            self.assertIsNone(assignment(profile, kind="trial", route="fast"))
            with self.assertRaises(ValueError):
                assignment(profile, kind="worker", route="absent")
            with self.assertRaises(ValueError):
                assignment(profile, kind="nonsense", route=None)

    def test_deleting_a_route_removes_it(self):
        with TemporaryDirectory() as tmp:
            path = write_routing(tmp, CUSTOM)
            profile = load_profile(path=path)
            self.assertIn("taste", profile["routes"])
            path.write_text(CUSTOM.replace(
                "  taste:\n    model: local/taste-model\n"
                "    read_only: true\n    use_for: Editorial taste\n", ""),
                encoding="utf-8")
            trimmed = load_profile(path=path)
            self.assertNotIn("taste", trimmed["routes"])
            with self.assertRaises(ValueError):
                assignment(trimmed, kind="worker", route="taste")
            # A review falls back to the profile's reviewer default route.
            self.assertEqual(assignment(trimmed, kind="review", route="taste")["role"],
                             "check")
            self.assertNotEqual(profile["sha256"], trimmed["sha256"])
            # Adding a route back needs no code change either.
            path.write_text(path.read_text(encoding="utf-8").replace(
                "  plan_judgment:\n",
                "  taste:\n    model: local/taste-model\n    read_only: true\n  plan_judgment:\n"),
                encoding="utf-8")
            self.assertIn("taste", load_profile(path=path)["routes"])

    def test_a_profile_without_a_review_route_fails_closed(self):
        with TemporaryDirectory() as tmp:
            path = write_routing(tmp, "default_route: only\nroutes:\n"
                                       "  only:\n    model: local/only-model\n")
            profile = load_profile(path=path)
            self.assertEqual(profile["default_route"], "only")
            self.assertEqual(profile["defaults_by_role"], {})
            self.assertEqual(assignment(profile, kind="worker", route=None)["model"],
                             "local/only-model")
            with self.assertRaises(ValueError):
                assignment(profile, kind="review", route=None)
            # A profile with no default route at all is refused outright.
            with self.assertRaises(ValueError) as caught:
                load_profile(path=write_routing(tmp, "routes:\n"
                                                     "  only:\n    model: local/only-model\n"))
            self.assertIn("default_route", str(caught.exception))

    def test_a_changed_file_is_a_different_permit(self):
        with TemporaryDirectory() as tmp:
            path = write_routing(tmp, DEV_ROUTING.read_text(encoding="utf-8"))
            original = load_profile(path=path)
            path.write_text(path.read_text(encoding="utf-8").replace(
                "effort: high", "effort: low", 1), encoding="utf-8")
            changed = load_profile(path=path)
            self.assertNotEqual(original["sha256"], changed["sha256"])
            self.assertNotEqual(permit_fragment(original), permit_fragment(changed))
            self.assertEqual(permit_fragment(original)["managed_profile"],
                             permit_fragment(changed)["managed_profile"])

    def test_a_malformed_or_colliding_profile_is_rejected(self):
        with TemporaryDirectory() as tmp:
            path = write_routing(tmp, "routes:\n  fast:\n    effort: high\n")
            with self.assertRaises(ValueError):
                load_profile(path=path)
            path.write_text("routes:\n  routes:\n    model: local/x\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_profile(path=path)
            with self.assertRaises(FileNotFoundError):
                load_profile(path=Path(tmp) / "missing.yaml")

    def test_an_alternative_profile_is_named_explicitly(self):
        with TemporaryDirectory() as tmp:
            write_routing(tmp, CUSTOM)
            (Path(tmp) / "alt.yaml").write_text(CUSTOM.replace("default_route: fast",
                                                              "default_route: big"),
                                                encoding="utf-8")
            self.assertEqual(load_profile(tmp)["default_route"], "fast")
            self.assertEqual(load_profile(tmp, "alt.yaml")["default_route"], "big")
            self.assertEqual(load_profile(tmp, str(Path(tmp) / "alt.yaml"))["default_route"], "big")


    def test_the_cli_resolves_a_role_through_defaults_by_role(self):
        """``--role`` never lets a route shadow a role of the same name."""
        profile = load_profile(path=DEV_ROUTING)
        self.assertEqual(profile["defaults_by_role"]["lead"], "lead")
        self.assertEqual(profile["routes"]["lead"]["model"], profile["aliases"]["neon"])
        lead = self.cli("--role", "lead")
        self.assertEqual(lead["requested"]["model"], profile["routes"]["lead"]["model"])
        reviewer = self.cli("--role", "reviewer")
        self.assertEqual(reviewer["requested"]["role"],
                         profile["defaults_by_role"]["reviewer"])
        self.assertTrue(reviewer["requested"]["read_only"])
        self.assertTrue(reviewer["requested"]["independent"])
        # A programmatic fleet row still declines to name its own binding.
        self.assertIsNone(assignment(profile, kind="lead", route="lead"))

    def test_the_cli_resolves_an_explicit_route_as_a_binding(self):
        """``--route`` names one route; it is never read as a row kind."""
        profile = load_profile(path=DEV_ROUTING)
        lead = self.cli("--route", "lead")
        self.assertEqual(lead["requested"]["model"], profile["routes"]["lead"]["model"])
        self.assertEqual(lead["requested"]["role"], "lead")
        self.assertFalse(lead["requested"]["read_only"])
        self.assertIn(profile["routes"]["lead"]["model"], lead["instructions"])
        review = self.cli("--route", "review")
        self.assertTrue(review["requested"]["read_only"])
        self.assertTrue(review["requested"]["independent"])
        delegating = next(name for name, entry in profile["routes"].items()
                          if entry["delegate_to"])
        self.assertIn("helper", self.cli("--route", delegating)["requested"])

    def test_the_cli_refuses_a_route_the_profile_does_not_define(self):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "otto.managed_models", "--file",
             str(DEV_ROUTING), "--route", "absent"],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("absent", result.stderr)
        # A programmatic fleet row still declines to name its own binding.
        profile = load_profile(path=DEV_ROUTING)
        for kind in ("lead", "trial"):
            self.assertIsNone(assignment(profile, kind=kind, route="lead"))
            self.assertIsNone(assignment(profile, kind=kind, route=None))

    def cli(self, *argv) -> dict:
        result = subprocess.run(
            [sys.executable, "-B", "-m", "otto.managed_models", "--file",
             str(DEV_ROUTING), *argv],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

if __name__ == "__main__":
    unittest.main()
