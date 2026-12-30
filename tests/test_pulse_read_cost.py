"""Offline synthetic cost and parity checks for the real Pulse board read path.

Fixed cutoff and page bodies; broker responses are generated locally. Counts and
elapsed time below describe this fixture, not GitHub or production latency.
"""
from functools import partial
import json
import subprocess
import threading
import time
import unittest

from otto import gh
from otto.pulse_events import _board_comments
from otto.pulse_portfolio import _MemberRead, _SharedReads
from test_gh import GhTestCase

CUTOFF = '2026-12-26T04:50:00Z'
BOARD = 'example/scratch#42'


class CostTests(GhTestCase):
    def exercise(self, count, optimized, *, broken=False):
        rows = [{'id': i, 'body': 'synthetic'} for i in range(count)]
        calls = []
        lock = threading.Lock()
        final = (count + 99) // 100

        def response(page):
            links = []
            if page < final:
                root = 'https://api.github.com/repositories/123/issues/42/comments?per_page=100'
                links = [f'<{root}&page={page + 1}>; rel="next"',
                         f'<{root}&page={final}>; rel="last"']
            return ('HTTP/2 200 OK\r\nX-RateLimit-Remaining: 4900\r\n'
                    f'Link: {", ".join(links)}\r\n\r\n' +
                    json.dumps(rows[(page - 1) * 100:page * 100]))

        def run(command):
            with lock:
                calls.append(command)
            page = int(command[-1].split('&page=')[1])
            if '--paginate' in command:
                output = '\n'.join(response(p) for p in range(page, final + 1))
                if broken:
                    output = output[:-1]
            else:
                output = response(page)
            return subprocess.CompletedProcess(command, 0, stdout=output)

        scope = f'{self.id()}-{count}-{optimized}-{broken}'
        reader = partial(gh.read, operation='pulse', run=run, scope=scope)
        shared = _SharedReads(reader)
        if optimized:
            port = _MemberRead(shared, frozenset())
        else:
            # The former portfolio port exposed only single-page reads.
            port = shared.get
        start = time.perf_counter()
        actual, gap = _board_comments(port, BOARD, CUTOFF)
        elapsed = time.perf_counter() - start
        return rows, actual, gap, calls, port, elapsed, scope

    def test_fixed_page_cost_and_snapshot_reuse(self):
        for count, old_launches, old_pages, new_pages in ((250, 4, 4, 3), (950, 10, 10, 10)):
            with self.subTest(count=count):
                expected, old, old_gap, old_calls, _, old_time, old_scope = self.exercise(count, False)
                _, new, new_gap, new_calls, port, new_time, new_scope = self.exercise(count, True)
                self.assertEqual((old, new, old_gap, new_gap), (expected, expected, None, None))
                self.assertEqual((len(old_calls), len(new_calls)), (old_launches, 2))
                self.assertEqual(gh._credential(old_scope).deltas()['pulse']['requests'], old_pages)
                self.assertEqual(gh._credential(new_scope).deltas()['pulse']['requests'], new_pages)
                self.assertEqual(_board_comments(port, BOARD, CUTOFF), (expected, None))
                self.assertEqual(len(new_calls), 2)
                print(f'SYNTHETIC board rows={count} old_launches={len(old_calls)} '
                      f'old_pages={old_pages} new_launches={len(new_calls)} '
                      f'new_pages={new_pages} elapsed_s={old_time:.6f}/{new_time:.6f}')

    def test_broken_tail_falls_back_without_losing_rows(self):
        expected, actual, gap, calls, port, _, _ = self.exercise(250, True, broken=True)
        self.assertEqual((actual, gap), (expected, None))
        self.assertTrue(any('--paginate' in call for call in calls))
        previous = len(calls)
        self.assertEqual(_board_comments(port, BOARD, CUTOFF), (expected, None))
        self.assertEqual(len(calls), previous)

    def test_a_failed_speculative_page_keeps_the_pages_already_read(self):
        def paged(total, failing):
            calls = []

            def read(path):
                page = int(path.rpartition('page=')[2])
                calls.append(page)
                if page == failing:
                    raise OSError('page unavailable')
                return [{'id': (page - 1) * 100 + i} for i in range(min(100, total - (page - 1) * 100))]
            return read, calls

        # 250 comments end on page 3: page 4 is speculative and its failure is not a gap.
        read, calls = paged(250, failing=4)
        rows, gap = _board_comments(read, BOARD, CUTOFF)
        self.assertEqual((len(rows), gap), (250, None))
        self.assertEqual(sorted(calls), [1, 2, 3, 4])
        # 350 comments need page 4: its failure keeps the 300 rows before it and says so.
        read, _ = paged(350, failing=4)
        rows, gap = _board_comments(read, BOARD, CUTOFF)
        self.assertEqual([row['id'] for row in rows], list(range(300)))
        self.assertIn('unread: page unavailable', gap)

    def test_missing_tail_is_reported_as_unread(self):
        class MissingTail:
            def __call__(self, path):
                raise AssertionError('an error must not trigger a page fallback')

            @staticmethod
            def board_pages(endpoint, cap):
                return ([{'id': i} for i in range(100)], False, 'missing page')

        port = _MemberRead(_SharedReads(MissingTail()), frozenset())
        rows, gap = _board_comments(port, BOARD, CUTOFF)
        self.assertEqual(len(rows), 100)
        self.assertIn('unread: missing page', gap)


    def test_synthetic_reader_profiles(self):
        # Same upstream cutoff and grants for every sample. Measure the actual
        # reader, including parsing and queue waits, with zero network latency.
        for profile, sizes in (("quiet", (12,)), ("busy", (950,)),
                               ("pending", (250,)), ("release", (12,) * 8 + (250,) * 6)):
            elapsed, launches, pages, failures = [], 0, 0, []
            for sample in range(100):
                total = 0.0
                for count in sizes:
                    rows, seen, gap, calls, _, took, scope = self.exercise(count, True)
                    total += took
                    launches += len(calls)
                    pages += (count + 99) // 100
                    if gap or rows != seen:
                        failures.append((sample, count, gap))
                elapsed.append(total)
            elapsed.sort()
            print(f'SYNTHETIC reader={profile} cutoff={CUTOFF} n=100 '
                  f'median_s={(elapsed[49]+elapsed[50])/2:.6f} p95_s={elapsed[94]:.6f} '
                  f'errors={len(failures)} launches={launches} pages={pages} '
                  'network=fixture auth=fixture concurrency=1')
            self.assertFalse(failures)


if __name__ == '__main__':
    unittest.main()
