"""Focused proof for ``otto.runtime.role_spec`` — the generalized role→host
compiler (``HostSpec`` + ``RoleDeploySpec``), its canonical digest, generation
progression guard and the controller handshake verifier.

Every case here fails closed: an unknown ``otto-host`` key, a shared chairman bot
identity, content changed at an unchanged generation, and any handshake mismatch
(wrong nonce, digest, instance, author, expiry or non-zero controller exit) is
refused, never guessed.
"""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from otto.runtime.role_spec import (
    ALLOWED_SIZES,
    ControllerHandshakeEvidence,
    HandshakeChallenge,
    SHARED_BOT_IDENTITIES,
    cadence_hours,
    parse_cron_minutes,
    parse_host_spec,
    parse_role_deploy_spec,
    validate_generation_progression,
    verify_handshake,
)

SCHEDULE = """role = "chairman"
run = "otto-chairman-2026-12"
binding_id = "lane:chairman/meta-audit"
generation = 1
session = "chairman-meta-audit"
timezone = "Europe/London"
due_minutes = [50]
scope = "lane:chairman"
resource_policy = "offline-only"
"""

HOST = """name = "chairman"
size = "t3.small"
minutes = 60
repos = ["banodoco/otto", "banodoco/astrid-dev"]
workspace = "home"
cadence_cron = "50 */3 * * *"
route = "banodoco/otto#174"
verify_routes = ["banodoco/otto#174"]
github_app = "otto-chairman-bot"
"""


def brief(host_block: str = HOST, schedule_block: str = SCHEDULE,
          *, prose: str = "**State:** running — meta-audit.\n") -> str:
    return (prose + "\n```otto-schedule\n" + schedule_block.rstrip("\n")
            + "\n```\n\n```otto-host\n" + host_block.rstrip("\n") + "\n```\n")


class CronTests(unittest.TestCase):
    def test_five_field_cron_minutes(self):
        self.assertEqual(parse_cron_minutes("50 */3 * * *"), [50])

    def test_cadence_hours_three(self):
        # ``50 */3 * * *`` fires once every three hours at minute 50.
        self.assertEqual(cadence_hours("50 */3 * * *"), 3)

    def test_non_divisor_step_has_no_cadence(self):
        self.assertIsNone(cadence_hours("50 */5 * * *"))
        self.assertIsNone(cadence_hours("50 0 * * 1"))

    def test_malformed_cron_refused(self):
        for bad in ("50 */3 * *", "60 */3 * * *", "50 */0 * * *", "nope */3 * * *"):
            with self.assertRaises(ValueError):
                parse_cron_minutes(bad)


class HostSpecTests(unittest.TestCase):
    def test_valid_schedule_and_host_parse(self):
        spec = parse_role_deploy_spec(brief())
        self.assertEqual(spec.role, "chairman")
        self.assertEqual(spec.generation, 1)
        self.assertEqual(spec.host.name, "chairman")
        self.assertEqual(spec.host.size, "t3.small")
        self.assertEqual(spec.host.minutes, 60)
        self.assertEqual(spec.host.repos, ("banodoco/otto", "banodoco/astrid-dev"))
        self.assertEqual(spec.host.workspace, "home")
        self.assertEqual(spec.host.github_app, "otto-chairman-bot")
        self.assertEqual(spec.host.verify_routes, ("banodoco/otto#174",))
        self.assertTrue(spec.canonical_digest)

    def test_each_allowlisted_size_accepted(self):
        for size in ALLOWED_SIZES:
            host = HOST.replace('size = "t3.small"', f'size = "{size}"')
            self.assertEqual(parse_host_spec(brief(host)).size, size)

    def test_unknown_host_key_refused(self):
        host = HOST + 'surprise = "x"\n'
        with self.assertRaisesRegex(ValueError, "unknown otto-host key"):
            parse_host_spec(brief(host))

    def test_minutes_window_supports_hour_and_two_hour(self):
        for minutes in (60, 120):
            host = HOST.replace("minutes = 60", f"minutes = {minutes}")
            self.assertEqual(parse_host_spec(brief(host)).minutes, minutes)
        for bad in (9, 121):
            host = HOST.replace("minutes = 60", f"minutes = {bad}")
            with self.assertRaises(ValueError):
                parse_host_spec(brief(host))

    def test_name_and_repo_and_workspace_validated(self):
        with self.assertRaises(ValueError):
            parse_host_spec(brief(HOST.replace('name = "chairman"', 'name = "Chairman"')))
        with self.assertRaises(ValueError):
            parse_host_spec(brief(HOST.replace('repos = ["banodoco/otto", "banodoco/astrid-dev"]',
                                               'repos = ["otto"]')))
        with self.assertRaises(ValueError):
            parse_host_spec(brief(HOST.replace('workspace = "home"', 'workspace = "moon"')))

    def test_chairman_must_declare_dedicated_identity(self):
        host = HOST.replace('github_app = "otto-chairman-bot"\n', "")
        with self.assertRaisesRegex(ValueError, "dedicated github_app"):
            parse_host_spec(brief(host), role="chairman")
        # Non-chairman roles may omit the dedicated identity.
        self.assertIsNone(parse_host_spec(brief(host), role="orchestrator").github_app)

    def test_chairman_shared_bot_identity_refused(self):
        for shared in (*SHARED_BOT_IDENTITIES, "Astrid-Worker-C954B8F9[bot]"):
            host = HOST.replace('github_app = "otto-chairman-bot"', f'github_app = "{shared}"')
            with self.assertRaisesRegex(ValueError, "may not share the fleet identity"):
                parse_host_spec(brief(host), role="chairman")


class CanonicalDigestTests(unittest.TestCase):
    def test_digest_is_deterministic_and_tracks_prose(self):
        first = parse_role_deploy_spec(brief())
        again = parse_role_deploy_spec(brief())
        self.assertEqual(first.canonical_digest, again.canonical_digest)
        changed = parse_role_deploy_spec(brief(prose="**State:** running — different.\n"))
        self.assertNotEqual(first.canonical_digest, changed.canonical_digest)

    def test_digest_tracks_host_change(self):
        base = parse_role_deploy_spec(brief())
        other = parse_role_deploy_spec(brief(HOST.replace("minutes = 60", "minutes = 120")))
        self.assertNotEqual(base.canonical_digest, other.canonical_digest)


class GenerationProgressionTests(unittest.TestCase):
    def test_same_generation_same_digest_allowed(self):
        validate_generation_progression(2, "abc", 2, "abc")

    def test_new_generation_forward_allowed(self):
        validate_generation_progression(2, "abc", 3, "def")

    def test_changed_digest_at_unchanged_generation_refused(self):
        with self.assertRaisesRegex(ValueError, "digest changed at generation"):
            validate_generation_progression(2, "abc", 2, "def")

    def test_generation_rollback_refused(self):
        with self.assertRaisesRegex(ValueError, "rollback"):
            validate_generation_progression(3, "abc", 2, "def")


class HandshakeTests(unittest.TestCase):
    def setUp(self):
        self.expires = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
        self.challenge = HandshakeChallenge(
            binding_id="lane:chairman/meta-audit", generation=1,
            spec_digest="deadbeef", instance_id="i-0123456789abcdef0",
            nonce="n-1234", expires_at=self.expires)
        self.author = "otto-chairman-bot"
        self.body = ("deploy ok binding_id=lane:chairman/meta-audit generation=1 "
                     "spec_digest=deadbeef nonce=n-1234")

    def evidence(self, **overrides):
        base = dict(job_id="job-1", instance_id="i-0123456789abcdef0", exit_code=0,
                    posted_comment_author=self.author, posted_comment_body=self.body,
                    observed_at=self.expires - timedelta(minutes=5))
        base.update(overrides)
        return ControllerHandshakeEvidence(**base)

    def test_valid_handshake_passes(self):
        verify_handshake(self.challenge, self.evidence(), self.author)

    def test_nonzero_exit_refused(self):
        with self.assertRaisesRegex(ValueError, "exit_code"):
            verify_handshake(self.challenge, self.evidence(exit_code=1), self.author)

    def test_wrong_instance_refused(self):
        with self.assertRaisesRegex(ValueError, "is not the challenged"):
            verify_handshake(self.challenge, self.evidence(instance_id="i-fffffffffffffffff"),
                             self.author)

    def test_wrong_author_refused(self):
        with self.assertRaisesRegex(ValueError, "expected"):
            verify_handshake(self.challenge, self.evidence(), "someone-else")

    def test_expired_observation_refused(self):
        with self.assertRaisesRegex(ValueError, "after expiry"):
            verify_handshake(self.challenge,
                             self.evidence(observed_at=self.expires + timedelta(seconds=1)),
                             self.author)

    def test_wrong_nonce_refused(self):
        body = self.body.replace("nonce=n-1234", "nonce=n-9999")
        with self.assertRaisesRegex(ValueError, "nonce=n-1234"):
            verify_handshake(self.challenge, self.evidence(posted_comment_body=body), self.author)

    def test_wrong_digest_refused(self):
        body = self.body.replace("spec_digest=deadbeef", "spec_digest=cafe")
        with self.assertRaisesRegex(ValueError, "spec_digest=deadbeef"):
            verify_handshake(self.challenge, self.evidence(posted_comment_body=body), self.author)

    def test_missing_binding_refused(self):
        with self.assertRaisesRegex(ValueError, "binding_id="):
            verify_handshake(self.challenge, self.evidence(posted_comment_body="no fields here"),
                             self.author)

    def test_prefixed_or_duplicate_handshake_token_refused(self):
        for body in (self.body.replace("nonce=n-1234", "nonce=n-1234evil"),
                     self.body + " nonce=other"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                verify_handshake(self.challenge, self.evidence(posted_comment_body=body), self.author)

    def test_observation_before_expiry_inclusive_passes(self):
        verify_handshake(self.challenge, self.evidence(observed_at=self.expires), self.author)


if __name__ == "__main__":
    unittest.main()
