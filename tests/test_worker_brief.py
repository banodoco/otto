"""WS-1a: the worker launch brief renders from records and refuses holes.

Focused checks for the brief renderer and the managed start-mode resolver:

* a brief carries every required part (creator, reply destination, one outcome,
  base, branch, proof, escalation/stop rules and the helper policy);
* the renderer refuses before launch when authority is missing or the role text
  is unavailable, and when the base is not a full object name;
* a retry for a different target repository is a different brief, while the same
  records reproduce the same digest;
* an omitted start setting resolves to ``programmatic`` for a new managed
  project, existing/unmanaged scopes keep ``manual``, and an explicit or unknown
  value is honoured/refused respectively.
"""
import unittest

from otto.managed_models import resolve_start_mode
from otto.worker_brief import BriefError, brief_digest, render_brief


def _records(**overrides):
    base = dict(
        creator="account:owner",
        reply_to="board:banodoco/otto#423",
        outcome="Render one self-contained worker assignment.",
        repository="banodoco/otto",
        base_sha="a" * 40,
        branch="fleet-operations/ws-1a",
        commit_policy="commit-only; never rebase, amend or force-push",
        proof=("python3 -B -m unittest tests.test_worker_brief",),
        role_ref="role:fleet-operations/worker",
        role_revision="otto@deadbeef",
        role_text="You are a bounded worker.",
        lane_ref="lane:fleet-operations",
        lane_revision="otto@deadbeef",
        lane_text="Lane rules apply.",
        allowed_paths=("otto/worker_brief.py",),
        excluded_paths=("dev/",),
        escalation="Report a stop to the Lead.",
        stop_rules="Stop new work at 40m elapsed.",
        helper_policy="No recursion; one bounded helper at most.",
    )
    base.update(overrides)
    return base


class RenderTests(unittest.TestCase):
    def test_renders_every_required_part(self):
        brief = render_brief(**_records())
        for phrase in ("**Outcome:**", "banodoco/otto", "a" * 40,
                       "role:fleet-operations/worker", "## Allowed paths",
                       "## Focused proof", "## Escalation", "## Stop rules",
                       "## Helper policy"):
            self.assertIn(phrase, brief.text)
        self.assertEqual(brief.sha256, brief_digest(brief.text))

    def test_missing_authority_is_refused(self):
        for field in ("creator", "reply_to"):
            with self.subTest(field=field):
                with self.assertRaisesRegex(BriefError, "missing required brief field"):
                    render_brief(**_records(**{field: "   "}))

    def test_unavailable_role_text_is_refused(self):
        for field in ("role_text", "lane_text"):
            with self.subTest(field=field):
                with self.assertRaisesRegex(BriefError, "unavailable role text"):
                    render_brief(**_records(**{field: "   "}))

    def test_an_empty_proof_is_refused(self):
        with self.assertRaisesRegex(BriefError, "missing required brief field: proof"):
            render_brief(**_records(proof=()))

    def test_base_must_be_a_full_object_name(self):
        with self.assertRaisesRegex(BriefError, "40-character object name"):
            render_brief(**_records(base_sha="deadbeef"))

    def test_retry_for_a_different_repository_is_a_different_brief(self):
        first = render_brief(**_records())
        retry = render_brief(**_records(repository="banodoco/astrid-dev"))
        self.assertNotEqual(first.text, retry.text)
        self.assertNotEqual(first.sha256, retry.sha256)
        self.assertIn("banodoco/astrid-dev", retry.text)
        # The same records reproduce the same brief, byte for byte.
        self.assertEqual(first.text, render_brief(**_records()).text)

    def test_sources_pin_the_consumed_revisions(self):
        brief = render_brief(**_records())
        self.assertEqual(brief.sources, (
            ("role", "role:fleet-operations/worker@otto@deadbeef"),
            ("lane", "lane:fleet-operations@otto@deadbeef"),
            ("base", "a" * 40),
        ))


class StartModeTests(unittest.TestCase):
    def test_omitted_mode_resolves_to_programmatic_for_a_new_managed_project(self):
        self.assertEqual(resolve_start_mode(), "programmatic")

    def test_existing_and_unmanaged_scopes_keep_manual(self):
        self.assertEqual(resolve_start_mode(existing=True), "manual")
        self.assertEqual(resolve_start_mode(managed=False), "manual")

    def test_a_declared_mode_always_wins(self):
        self.assertEqual(resolve_start_mode("manual"), "manual")
        self.assertEqual(resolve_start_mode("programmatic", existing=True), "programmatic")

    def test_an_unknown_mode_is_refused(self):
        with self.assertRaisesRegex(ValueError, "unknown dispatch mode"):
            resolve_start_mode("automatic")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
