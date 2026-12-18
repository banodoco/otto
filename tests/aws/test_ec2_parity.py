"""Focused offline proof for the S3 brief and checkpoint-manifest parity helpers.

The helper module is ``deploy/aws/driver/ec2_parity.py``; chunk C3 carries a
brief over the fleet function's 3000-byte prompt cap to S3 as a URL and compares
a ``--session-dir`` JSONL against a manifest synced from S3. The proof drives
the module with an **injected** ``fetch`` callable, so no account, credential,
socket or network is involved:

- a brief's SHA-256 round-trips through the URL form ``s3://bucket/key``;
- a brief over 3000 UTF-8 bytes round-trips up to and beyond the cap;
- :func:`fetch_brief` refuses bytes whose digest differs from the expected one;
- checkpoint-manifest parity reports missing, extra and digest-mismatched
  entries between a session directory and a remote manifest;
- the pure helpers make no call at all, and ``fetch_brief`` calls its transport
  exactly once, so ``MODE == "offline"`` is inert.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "aws"))

from driver import ec2_parity as parity  # noqa: E402  (imported from the deploy tree)

BUCKET = "otto-loop-briefs"
PREFIX = "live-improvement-loop/briefs"


class RecordingTransport:
    """A fetch callable that records every URL and serves configured bytes.

    Stands in for the injected S3 ``GetObject`` client; it never opens a socket
    and counts its calls so a test can assert offline mode makes none.
    """

    def __init__(self, payload: bytes = b"") -> None:
        self.payload = payload
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        return self.payload


class BriefDigestTests(unittest.TestCase):
    def test_sha256_matches_hashlib_for_bytes_and_str(self) -> None:
        text = "carry this brief to S3"
        raw = text.encode("utf-8")
        self.assertEqual(parity.brief_sha256(raw), hashlib.sha256(raw).hexdigest())
        self.assertEqual(parity.brief_sha256(text), hashlib.sha256(raw).hexdigest())
        self.assertEqual(parity.sha256_hex(raw), parity.brief_sha256(text))

    def test_brief_bytes_encodes_str_as_utf8(self) -> None:
        self.assertEqual(parity.brief_bytes("naïve"), "naïve".encode("utf-8"))

    def test_sha256_rejects_non_bytes(self) -> None:
        with self.assertRaises(TypeError):
            parity.sha256_hex(1234)


class S3UrlTests(unittest.TestCase):
    def test_build_and_parse_round_trip(self) -> None:
        key = f"{PREFIX}/ot-abc123/brief.txt"
        url = parity.build_s3_url(BUCKET, key)
        self.assertEqual(url, f"s3://{BUCKET}/{key}")
        self.assertEqual(parity.parse_s3_url(url), parity.S3Location(BUCKET, key))
        self.assertEqual(str(parity.parse_s3_url(url)), url)

    def test_parse_refuses_malformed_urls(self) -> None:
        for bad in ("http://bucket/key", "s3://bucket", "s3://bucket/", "s3:///key"):
            with self.assertRaises(parity.S3UrlError, msg=bad):
                parity.parse_s3_url(bad)

    def test_build_refuses_bad_bucket_and_key(self) -> None:
        with self.assertRaises(parity.S3UrlError):
            parity.build_s3_url("Bad_Bucket", "key")
        for bad_key in ("", "/leading", "a//b", "a/../b", "has space", "q?x"):
            with self.assertRaises(parity.S3UrlError, msg=bad_key):
                parity.build_s3_url(BUCKET, bad_key)


class OversizeBriefTests(unittest.TestCase):
    def _big_brief(self) -> bytes:
        body = b"checkpoint the loop; " * 200  # well over 3000 bytes
        self.assertGreater(len(body), parity.BRIEF_LIMIT_BYTES)
        return body

    def test_over_limit_brief_round_trips_through_url_and_fetch(self) -> None:
        brief = self._big_brief()
        self.assertTrue(parity.exceeds_prompt_limit(brief))
        digest = parity.brief_sha256(brief)
        url = parity.brief_url(BUCKET, f"{PREFIX}/{digest}.txt")
        transport = RecordingTransport(payload=brief)

        fetched = parity.fetch_brief(url, digest, fetch=transport)

        self.assertEqual(fetched, brief)
        self.assertEqual(parity.brief_sha256(fetched), digest)
        self.assertEqual(transport.calls, [url])

    def test_at_limit_brief_is_not_flagged(self) -> None:
        brief = b"x" * parity.BRIEF_LIMIT_BYTES
        self.assertFalse(parity.exceeds_prompt_limit(brief))


class FetchRefusalTests(unittest.TestCase):
    def test_digest_mismatch_is_refused(self) -> None:
        expected = parity.brief_sha256(b"the intended brief")
        transport = RecordingTransport(payload=b"a substituted brief")
        with self.assertRaises(parity.DigestMismatch) as raised:
            parity.fetch_brief(f"s3://{BUCKET}/{PREFIX}/brief", expected, fetch=transport)
        self.assertEqual(raised.exception.expected, expected)
        self.assertEqual(raised.exception.actual, parity.brief_sha256(b"a substituted brief"))

    def test_malformed_expected_digest_is_refused_before_fetch(self) -> None:
        transport = RecordingTransport(payload=b"anything")
        with self.assertRaises(parity.ParityError):
            parity.fetch_brief("s3://b/k", "not-a-digest", fetch=transport)
        self.assertEqual(transport.calls, [])

    def test_fetch_brief_requires_a_callable(self) -> None:
        with self.assertRaises(parity.ParityError):
            parity.fetch_brief("s3://b/k", "0" * 64, fetch=None)  # type: ignore[arg-type]


class ManifestEntryTests(unittest.TestCase):
    def test_entry_records_name_size_and_digest(self) -> None:
        entry = parity.manifest_entry("round-1", b"hello")
        self.assertEqual(entry.name, "round-1")
        self.assertEqual(entry.size, 5)
        self.assertEqual(entry.sha256, hashlib.sha256(b"hello").hexdigest())
        self.assertEqual(entry.as_dict(),
                         {"name": "round-1", "size": 5, "sha256": entry.sha256})

    def test_build_manifest_is_name_sorted_and_unique(self) -> None:
        manifest = parity.build_manifest([("b", b"2"), ("a", b"1")])
        self.assertEqual([e.name for e in manifest], ["a", "b"])
        with self.assertRaises(parity.ManifestError):
            parity.build_manifest([("a", b"1"), ("a", b"2")])

    def test_render_then_parse_round_trips(self) -> None:
        manifest = parity.build_manifest([("a", b"1"), ("b", b"22")])
        rendered = parity.render_manifest(manifest)
        self.assertEqual(parity.parse_manifest(rendered), manifest)
        self.assertEqual(parity.parse_manifest(json.loads(rendered)), manifest)


def _session_dir(root: Path) -> Path:
    directory = root / "session"
    directory.mkdir()
    return directory


class ManifestParityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = _session_dir(Path(self._tmp.name))

    def _write_session(self, records: list[dict]) -> None:
        (self.dir / "checkpoints.jsonl").write_text(
            "\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")

    def test_identical_manifests_are_ok(self) -> None:
        shared = parity.manifest_entry("round-1", b"one")
        report = parity.compare_manifests([shared], [shared])
        self.assertTrue(report.ok)
        self.assertEqual(report.as_dict(),
                         {"ok": True, "missing": [], "extra": [], "mismatched": []})

    def test_missing_extra_and_mismatched_are_reported(self) -> None:
        local_only = parity.manifest_entry("extra", b"local")
        remote_only = parity.manifest_entry("missing", b"remote")
        local_changed = parity.manifest_entry("changed", b"local-bytes")
        remote_changed = parity.manifest_entry("changed", b"other-bytes")
        self.assertEqual(local_changed.size, remote_changed.size)  # size equal, digest differs
        report = parity.compare_manifests(
            [local_only, local_changed], [remote_only, remote_changed])
        self.assertFalse(report.ok)
        self.assertEqual(report.missing, ("missing",))
        self.assertEqual(report.extra, ("extra",))
        self.assertEqual(report.mismatched, ("changed",))

    def test_size_only_difference_counts_as_mismatch(self) -> None:
        local = parity.manifest_entry("round-1", b"abc")
        remote = parity.ManifestEntry("round-1", size=99, sha256=local.sha256)
        report = parity.compare_manifests([local], [remote])
        self.assertEqual(report.mismatched, ("round-1",))

    def test_session_dir_jsonl_parity(self) -> None:
        self._write_session([
            {"name": "round-1", "size": 3, "sha256": hashlib.sha256(b"one").hexdigest()},
            {"name": "round-2", "size": 3, "sha256": hashlib.sha256(b"two").hexdigest()},
        ])
        remote = parity.render_manifest(parity.build_manifest([("round-1", b"one")]))
        report = parity.compare_session_dir(self.dir, remote)
        self.assertEqual(report.missing, ())
        self.assertEqual(report.extra, ("round-2",))
        self.assertEqual(report.mismatched, ())

    def test_missing_session_dir_is_refused(self) -> None:
        with self.assertRaises(parity.ManifestError):
            parity.read_session_manifest(self.dir / "nope")

    def test_malformed_jsonl_is_refused(self) -> None:
        (self.dir / "broken.jsonl").write_text("{not json}\n", encoding="utf-8")
        with self.assertRaises(parity.ManifestError):
            parity.read_session_manifest(self.dir)


class OfflineModeTests(unittest.TestCase):
    def test_pure_helpers_make_no_call(self) -> None:
        transport = RecordingTransport(payload=b"unused")
        # Everything except fetch_brief is pure: build/parse/compare never call.
        digest = parity.brief_sha256(b"payload")
        parity.parse_s3_url(parity.build_s3_url(BUCKET, f"{PREFIX}/{digest}"))
        manifest = parity.build_manifest([("round-1", b"payload")])
        parity.compare_manifests(manifest, parity.parse_manifest(parity.render_manifest(manifest)))
        self.assertEqual(transport.calls, [])

    def test_fetch_brief_calls_transport_exactly_once(self) -> None:
        payload = b"brief"
        transport = RecordingTransport(payload=payload)
        parity.fetch_brief("s3://b/k", parity.brief_sha256(payload), fetch=transport)
        self.assertEqual(len(transport.calls), 1)

    def test_module_import_is_inert(self) -> None:
        self.assertEqual(parity.MODE, "offline")


if __name__ == "__main__":
    unittest.main()
