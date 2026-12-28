"""Focused tests for the snapshot cache, provenance shards and overrides (PK-11a).

The tracked-versus-gitignored ``.otto/`` split (contract §4), the tracked
lossless shard (contract §6), version-stamped overrides (contract §5) and the
refusal catalogue rows this module owns: ``missing-shard``, ``forged-shard``,
``shard-digest``, ``override-moved`` and ``duplicate-schedule``.
"""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from otto.adaptations import (
    AdaptationRefused, BindingInputs, Input, OwnedSpan, OwnershipKey, Override,
    Shard, check_schedules, is_gitignored, is_tracked, load_shard,
    override_conflicts, parse_overrides, parse_shard, read_snapshot, render_shard,
    resolve_override, resolve_overrides, shard_digest, shard_path,
    snapshot_path, verify_shard, write_shard, write_snapshot,
)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class SplitTests(unittest.TestCase):
    """Contract §4: one tracked-versus-gitignored line under ``.otto/``."""

    def test_the_provenance_shards_are_tracked(self):
        self.assertTrue(is_tracked(".otto/provenance/cost-accounting/cost-drivers.toml"))
        self.assertFalse(is_gitignored(".otto/provenance/cost-accounting/cost-drivers.toml"))

    def test_the_snapshot_cache_is_gitignored(self):
        self.assertTrue(is_gitignored(".otto/state/snapshots/aa/deadbeef.json"))
        self.assertFalse(is_tracked(".otto/state/snapshots/aa/deadbeef.json"))

    def test_the_workspace_owned_paths_are_tracked(self):
        self.assertTrue(is_tracked(".otto/overrides/cost-accounting.toml"))
        self.assertTrue(is_tracked("bindings/cost-accounting/drivers.json"))

    def test_an_unrelated_path_is_neither(self):
        self.assertFalse(is_tracked("src/app.py"))
        self.assertFalse(is_gitignored("src/app.py"))


class SnapshotCacheTests(unittest.TestCase):
    """Contract §4: the cache is content-addressed and reconstructible."""

    def test_a_snapshot_is_addressed_by_the_digest_of_its_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            digest = write_snapshot(tmp, {"pack": "delivery", "revision": "0f3c"})
            expected = snapshot_path(tmp, digest)
            self.assertEqual(expected.relative_to(tmp).parts[:3],
                             (".otto", "state", "snapshots"))
            self.assertTrue(expected.is_file())

    def test_a_snapshot_reconstructs_byte_identically(self):
        payload = {"facts": {"currency": "usd"}, "targets": ["docs/a.md", "docs/b.md"]}
        with tempfile.TemporaryDirectory() as tmp:
            first = write_snapshot(tmp, payload)
            self.assertEqual(read_snapshot(tmp, first), payload)
            # Reconstructible: the same payload writes the same address again.
            (snapshot_path(tmp, first)).unlink()
            again = write_snapshot(tmp, payload)
            self.assertEqual(again, first)

    def test_the_address_is_order_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(write_snapshot(tmp, {"a": 1, "b": 2}),
                             write_snapshot(tmp, {"b": 2, "a": 1}))


class ShardRoundTripTests(unittest.TestCase):
    def shard(self) -> Shard:
        return Shard(
            pack="cost-accounting", semantic="cost-drivers", state="applied",
            prior_revision="v0.5.0", prior_digest=sha("prior"),
            target_revision="0f3c", approval="review:pr-1234",
            facts=(Input("currency", "usd"),),
            bindings=(BindingInputs("cost-drivers",
                                    (Input("fact:currency", "usd"),
                                     Input("pack:delivery", "0f3c"))),),
            spans=(OwnedSpan(OwnershipKey("cost-accounting", "cost-drivers", "main",
                                          "1", "1"), "docs/costs.md", 10, 20,
                             before="old", after="new", format="markdown"),),
            triggers=("update",))

    def test_a_shard_round_trips_losslessly(self):
        shard = self.shard()
        self.assertEqual(_reparse(shard), shard)
        self.assertEqual(render_shard(_reparse(shard)), render_shard(shard))

    def test_a_shard_records_the_trusted_prior_state_target_and_approval(self):
        shard = self.shard()
        self.assertEqual(shard.prior_revision, "v0.5.0")
        self.assertEqual(shard.prior_digest, sha("prior"))
        self.assertEqual(shard.target_revision, "0f3c")
        self.assertEqual(shard.approval, "review:pr-1234")
        self.assertEqual(verify_shard(_reparse(shard)), _reparse(shard))

    def test_a_shard_records_the_inputs_each_binding_relied_on(self):
        shard = self.shard()
        recorded = {i.name for b in shard.bindings for i in b.inputs}
        self.assertEqual(recorded, {"fact:currency", "pack:delivery"})

    def test_writing_and_loading_a_shard_uses_the_tracked_path(self):
        shard = self.shard()
        with tempfile.TemporaryDirectory() as tmp:
            path = write_shard(tmp, shard)
            self.assertEqual(path.relative_to(tmp),
                             Path(".otto/provenance/cost-accounting/cost-drivers.toml"))
            self.assertEqual(load_shard(tmp, "cost-accounting", "cost-drivers"),
                             _reparse(shard))

    def test_a_missing_shard_is_a_named_integrity_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(AdaptationRefused) as caught:
                load_shard(tmp, "cost-accounting", "cost-drivers")
            self.assertEqual(caught.exception.code, "missing-shard")
            self.assertIn("integrity failure", str(caught.exception))

    def test_a_forged_but_rehashed_shard_is_refused(self):
        # The bytes are self-consistent (the digest matches) but no independent
        # approval is bound, so authorship is unproven: refused.
        forged = Shard(pack="cost-accounting", semantic="cost-drivers",
                       prior_revision="v0.5.0", prior_digest=sha("prior"),
                       target_revision="0f3c", approval="")
        parsed = _reparse(forged)
        self.assertEqual(parsed.digest, shard_digest(forged))  # digest matches bytes
        with self.assertRaises(AdaptationRefused) as caught:
            verify_shard(parsed)
        self.assertEqual(caught.exception.code, "forged-shard")

    def test_a_shard_with_no_prior_state_or_target_revision_is_refused(self):
        for missing in ({"prior_revision": ""}, {"prior_digest": ""},
                        {"target_revision": ""}):
            fields = dict(pack="p", semantic="s", prior_revision="r", prior_digest="d",
                          target_revision="t", approval="review:1")
            fields.update(missing)
            with self.assertRaises(AdaptationRefused) as caught:
                verify_shard(_reparse(Shard(**fields)))
            self.assertEqual(caught.exception.code, "forged-shard")

    def test_a_tampered_shard_whose_bytes_moved_is_refused_by_digest(self):
        honest = render_shard(self.shard())
        tampered = honest.replace('target_revision = "0f3c"',
                                  'target_revision = "dead"')
        self.assertNotEqual(tampered, honest)
        with self.assertRaises(AdaptationRefused) as caught:
            verify_shard(parse_shard(tampered))
        self.assertEqual(caught.exception.code, "shard-digest")

    def test_a_shard_whose_digest_line_was_deleted_is_refused(self):
        """Deleting one line must not delete the integrity check with it.

        ``parse_shard`` defaults the field to ``""``, so a shard that carries no
        digest was verified as though it had none to check: refuse the absent
        digest exactly as a mismatched one.
        """
        honest = render_shard(self.shard())
        lines = [line for line in honest.splitlines()
                 if not line.startswith("digest = ")]
        self.assertEqual(len(lines), len(honest.splitlines()) - 1)
        stripped = "\n".join(lines) + "\n"
        parsed = parse_shard(stripped)
        self.assertEqual(parsed.digest, "")
        self.assertEqual(parsed.target_revision, "0f3c")
        with self.assertRaises(AdaptationRefused) as caught:
            verify_shard(parsed)
        self.assertEqual(caught.exception.code, "shard-digest")

    def test_a_shard_read_through_load_shard_cannot_lose_its_digest(self):
        """``load_shard`` verifies, so a digest-less file on disk is a refusal."""
        with tempfile.TemporaryDirectory() as tmp:
            write_shard(tmp, self.shard())
            path = shard_path(tmp, "cost-accounting", "cost-drivers")
            path.write_text("\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                                      if not line.startswith("digest = ")) + "\n",
                            encoding="utf-8")
            with self.assertRaises(AdaptationRefused) as caught:
                load_shard(tmp, "cost-accounting", "cost-drivers")
            self.assertEqual(caught.exception.code, "shard-digest")


class OverrideTests(unittest.TestCase):
    """Contract §5: a version-stamped override never silently wins."""

    TEXT = """
[[override]]
target = "checks.freshness"
against = "cost-accounting@1.4.0"
set = { tolerance_hours = 6 }
"""

    def test_overrides_parse_into_target_against_and_set(self):
        overrides = parse_overrides(self.TEXT)
        self.assertEqual(overrides,
                         (Override("checks.freshness", "cost-accounting@1.4.0",
                                   {"tolerance_hours": 6}),))

    def test_an_override_at_its_recorded_version_applies(self):
        override = parse_overrides(self.TEXT)[0]
        self.assertIs(resolve_override(override, version="1.4.0", moved=frozenset()),
                      override)

    def test_a_version_bump_that_left_the_target_alone_still_applies(self):
        override = parse_overrides(self.TEXT)[0]
        self.assertIs(resolve_override(override, version="1.6.0", moved=frozenset()),
                      override)

    def test_a_moved_target_is_a_reviewable_conflict_never_a_silent_win(self):
        override = parse_overrides(self.TEXT)[0]
        with self.assertRaises(AdaptationRefused) as caught:
            resolve_override(override, version="1.6.0",
                             moved=frozenset({"checks.freshness"}))
        self.assertEqual(caught.exception.code, "override-moved")
        self.assertIn("moved", str(caught.exception))

    def test_conflicts_surface_the_whole_set_for_review(self):
        overrides = parse_overrides(self.TEXT)
        self.assertEqual(override_conflicts(overrides, version="1.6.0",
                                            moved=frozenset({"checks.freshness"})),
                         overrides)
        self.assertEqual(resolve_overrides(overrides, version="1.6.0",
                                           moved=frozenset()), overrides)

    def test_a_malformed_against_is_refused_by_name(self):
        with self.assertRaises(AdaptationRefused) as caught:
            resolve_override(Override("t", "no-version"), version="1.0", moved=frozenset())
        self.assertEqual(caught.exception.code, "override-moved")


class ScheduleTests(unittest.TestCase):
    """Contract §15: one obligation per (id, role, due) identity."""

    def test_distinct_identities_pass(self):
        identities = check_schedules([
            {"id": "reconcile-daily", "role": "accountant", "due": "daily"},
            {"id": "review-weekly", "role": "accountant", "due": "weekly"},
        ])
        self.assertEqual([i.id for i in identities],
                         ["reconcile-daily", "review-weekly"])

    def test_two_obligations_sharing_one_identity_are_refused(self):
        with self.assertRaises(AdaptationRefused) as caught:
            check_schedules([
                {"id": "reconcile-daily", "role": "accountant", "due": "daily"},
                {"id": "reconcile-daily", "role": "accountant", "due": "daily"},
            ])
        self.assertEqual(caught.exception.code, "duplicate-schedule")
        self.assertIn("(id, role, due)", str(caught.exception))

    def test_the_same_id_for_two_roles_is_a_distinct_identity(self):
        identities = check_schedules([
            {"id": "reconcile", "role": "accountant", "due": "daily"},
            {"id": "reconcile", "role": "auditor", "due": "daily"},
        ])
        self.assertEqual(len(identities), 2)

    def test_an_obligation_missing_a_field_is_refused(self):
        with self.assertRaises(AdaptationRefused) as caught:
            check_schedules([{"id": "x", "role": "r"}])
        self.assertEqual(caught.exception.code, "duplicate-schedule")


def _reparse(shard: Shard) -> Shard:
    return parse_shard(render_shard(shard))


if __name__ == "__main__":
    unittest.main()
