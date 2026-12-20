"""The 8-way CI shard split is an exact, disjoint cover of the whole suite.

``scripts/ci_unittest_shards.py`` lets the ``unittest`` CI job run the suite
eight ways in parallel without changing what is run. This test proves the
partition contract both on small deterministic inventories and on the real
discovery: every discovered test id lands in exactly one shard, the shards
together cover the whole discovery, shard sizes differ by at most one, the
split is deterministic, and a bad shard index is refused rather than silently
dropping tests.
"""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    import ci_unittest_shards as shards

SHARDS = 8

# The census checks share one discovery, done lazily in setUpClass rather than
# at import: discovery imports every test module, so running it here would
# re-enter this module's own discovery and drop its tests from the suite.


class PartitionContractTests(unittest.TestCase):
    """The partition rules, on small deterministic inventories."""

    def test_shards_are_disjoint_and_cover_every_id_exactly_once(self):
        ids = [f"pkg.test_mod_{i}.Case.test_{j}"
               for i in range(5) for j in range(7)]
        buckets = shards.partition(ids, SHARDS)
        self.assertEqual(len(buckets), SHARDS)
        seen = [test_id for bucket in buckets for test_id in bucket]
        self.assertEqual(sorted(seen), sorted(ids))      # exact cover...
        self.assertEqual(len(seen), len(set(seen)))      # ...with no repeats

    def test_sizes_differ_by_at_most_one(self):
        ids = [f"t{i}" for i in range(101)]
        sizes = [len(bucket) for bucket in shards.partition(ids, SHARDS)]
        self.assertEqual(sum(sizes), len(ids))
        self.assertLessEqual(max(sizes) - min(sizes), 1)

    def test_partition_is_deterministic(self):
        ids = [f"t{i}" for i in range(53)]
        self.assertEqual(shards.partition(ids, SHARDS),
                         shards.partition(ids, SHARDS))

    def test_shard_for_agrees_with_the_partition(self):
        ids = [f"t{i}" for i in range(37)]
        buckets = shards.partition(ids, SHARDS)
        for index in range(SHARDS):
            self.assertEqual(shards.shard_for(ids, index, SHARDS),
                             buckets[index])

    def test_a_bad_shard_index_is_refused(self):
        ids = ["t0"]
        for bad in (-1, SHARDS):
            with self.subTest(shard=bad):
                with self.assertRaises(ValueError):
                    shards.shard_for(ids, bad, SHARDS)
        with self.assertRaises(ValueError):
            shards.partition(ids, 0)

    def test_every_shard_is_a_real_slice_of_the_inventory(self):
        ids = [f"t{i}" for i in range(SHARDS)]
        for index in range(SHARDS):
            with self.subTest(shard=index):
                self.assertEqual(shards.shard_for(ids, index, SHARDS), [f"t{index}"])


class DiscoveredCensusTests(unittest.TestCase):
    """The same contract against the suite CI actually runs."""

    @classmethod
    def setUpClass(cls):
        # Discover once, lazily: importing this module must not trigger the
        # discovery it is a part of.
        cls.discovered = shards.discover_test_ids()

    def test_the_discovered_suite_is_not_empty(self):
        self.assertGreater(len(self.discovered), 0)

    def test_discovery_is_sorted_and_free_of_duplicates(self):
        self.assertEqual(self.discovered, sorted(self.discovered))
        self.assertEqual(len(self.discovered), len(set(self.discovered)))

    def test_eight_shards_are_an_exact_disjoint_partition(self):
        buckets = shards.partition(self.discovered, SHARDS)
        self.assertEqual(len(buckets), SHARDS)
        union = [test_id for bucket in buckets for test_id in bucket]
        self.assertEqual(sorted(union), self.discovered)      # exact cover...
        self.assertEqual(len(union), len(set(union)))         # ...with no repeats
        self.assertEqual(len(union), len(self.discovered))

    def test_every_shard_is_non_empty_and_balanced(self):
        sizes = [len(bucket)
                 for bucket in shards.partition(self.discovered, SHARDS)]
        self.assertEqual(sum(sizes), len(self.discovered))
        self.assertTrue(all(size > 0 for size in sizes))
        self.assertLessEqual(max(sizes) - min(sizes), 1)

    def test_each_shard_matches_shard_for(self):
        for index in range(SHARDS):
            with self.subTest(shard=index):
                self.assertEqual(
                    len(shards.shard_for(self.discovered, index, SHARDS)),
                    len(shards.partition(self.discovered, SHARDS)[index]))


if __name__ == "__main__":
    unittest.main()
