#!/usr/bin/env python3
"""Run one deterministic shard of the ``unittest discover -s tests`` suite.

The ``unittest`` job is the long pole in CI: one interpreter runs the whole
suite on both Python versions. This splits the same suite into ``--shards``
disjoint shards that run in parallel, while keeping the union of the shards
exactly equal to the full discovery.

Discovery is identical to ``python3 -m unittest discover -s tests`` run from
the repository root: the same loader, the same start directory and the same
top-level import names. IDs are sorted, so the split does not depend on
filesystem iteration order, and assigned round-robin, so every shard is drawn
from across the whole suite instead of one lopsided region of it (shard sizes
differ by at most one).

    python3 scripts/ci_unittest_shards.py --shard 0 --shards 8   # run shard 0
    python3 scripts/ci_unittest_shards.py --census --shards 8    # prove the split

Every run refuses an empty discovery. ``--census`` prints the discovered
census and the per-shard sizes, and fails unless the shards remain a complete,
balanced, disjoint cover, so the aggregate job can prove the shards still add
up to the whole suite.
"""
from __future__ import annotations

import argparse
import os
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = REPO_ROOT / "tests"


def _iter_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_cases(item)
        else:
            yield item


def discover_cases(tests_dir=TESTS_DIR):
    """Every discovered ``(test_id, case)`` pair, sorted by test id.

    Sorting (rather than discovery order) is what makes the shards
    reproducible: the loader walks directories in ``os.listdir`` order, which
    is not stable across machines.

    The loader's own case objects are returned alongside their ids so a run can
    execute them directly. Re-importing the ids with ``loadTestsFromNames``
    instead would replace the loader's ``_FailedTest`` — the case that carries
    the real ``ImportError`` — with a second, misleading import failure.
    """
    tests_dir = Path(tests_dir)
    for entry in (str(REPO_ROOT), str(tests_dir)):
        if entry not in sys.path:
            sys.path.insert(0, entry)
    suite = unittest.TestLoader().discover(str(tests_dir))
    return sorted(((case.id(), case) for case in _iter_cases(suite)),
                  key=lambda pair: pair[0])


def discover_test_ids(tests_dir=TESTS_DIR):
    """Every test id ``unittest discover -s tests`` would run, sorted."""
    return [test_id for test_id, _ in discover_cases(tests_dir)]


def _positive(value, name):
    value = int(value)
    if value < 1:
        raise ValueError(f"{name} must be >= 1, got {value}")
    return value


def partition(ids, shards):
    """Split ``ids`` into ``shards`` disjoint, round-robin buckets.

    ``buckets[i % shards]`` receives the i-th id, so every id lands in exactly
    one bucket and the buckets differ in size by at most one.
    """
    shards = _positive(shards, "shards")
    buckets = [[] for _ in range(shards)]
    for index, test_id in enumerate(ids):
        buckets[index % shards].append(test_id)
    return buckets


def shard_for(ids, shard, shards):
    """The test ids belonging to ``shard`` out of ``shards``."""
    shards = _positive(shards, "shards")
    shard = int(shard)
    if not 0 <= shard < shards:
        raise ValueError(f"shard must be in [0, {shards}), got {shard}")
    return partition(ids, shards)[shard]


def census_line(ids, shards):
    """A one-line census: the totals the aggregate job checks."""
    sizes = [len(bucket) for bucket in partition(ids, shards)]
    return (f"discovered={len(ids)} shards={shards} per_shard={sizes} "
            f"covered={sum(sizes)} spread={max(sizes) - min(sizes) if sizes else 0}")


def run_shard(shard, shards, tests_dir=TESTS_DIR):
    discovered = discover_cases(tests_dir)
    if not discovered:
        print("error: no tests discovered under tests/", file=sys.stderr)
        return 1
    ids = [test_id for test_id, _ in discovered]
    mine = set(shard_for(ids, shard, shards))
    suite = unittest.TestSuite(
        case for test_id, case in discovered if test_id in mine)
    print(f"shard {shard}/{shards}: running {len(mine)} of {len(ids)} tests",
          flush=True)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() and (path := os.environ.get("OTTO_CI_FAILURES")):
        from otto.project_ci import record_failures
        record_failures(result, path)
    return 0 if result.wasSuccessful() else 1


def run_census(shards, tests_dir=TESTS_DIR):
    ids = discover_test_ids(tests_dir)
    if not ids:
        print("error: no tests discovered under tests/", file=sys.stderr)
        return 1
    if tests_dir == TESTS_DIR:
        from otto.project_ci import check_inventory
        check_inventory(ids)
    buckets = partition(ids, shards)
    covered = [test_id for bucket in buckets for test_id in bucket]
    sizes = [len(bucket) for bucket in buckets]
    print(census_line(ids, shards))
    if sorted(covered) != ids:
        print("error: shards are not an exact, disjoint cover of the "
              "discovered suite", file=sys.stderr)
        return 1
    if max(sizes) - min(sizes) > 1:
        print(f"error: shards are unbalanced: sizes={sizes}", file=sys.stderr)
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--shard", type=int,
                        help="run exactly this shard (0-based)")
    parser.add_argument("--shards", type=int, default=8,
                        help="total number of shards (default: 8)")
    parser.add_argument("--census", action="store_true",
                        help="print and verify the discovered census and the "
                             "per-shard split, running no tests")
    args = parser.parse_args(argv)

    if args.census:
        return run_census(args.shards)
    if args.shard is None:
        parser.error("one of --shard or --census is required")
    return run_shard(args.shard, args.shards)


if __name__ == "__main__":
    raise SystemExit(main())
