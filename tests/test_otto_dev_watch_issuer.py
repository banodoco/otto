import unittest
from unittest.mock import patch

from scripts.otto_dev_grant import _ORCHESTRATORS
from scripts.otto_dev_watch import summarize


class IssuerWatch(unittest.TestCase):
    def test_interim_go_and_reply_follow_configured_role(self):
        dispatcher = "fleet-dispatcher"
        issuer = "boards-hosts-manager"
        project = "shared-github-reads"

        def event(kind, sender, target, suffix):
            body = (f"run: otto-organisations-2026-12\nfrom: {sender}\nfrom_session: session\n"
                    f"to: {target}\ntype: {kind}\n{suffix}\n\nGH-1")
            return dict(body=body, url=kind, createdAt="then", updatedAt="then")

        entries = [
            event("GO", "fleet-orchestrator", dispatcher, "task: WS-1"),
            event("GO", issuer, dispatcher, "task: GH-1"),
            event("RESERVE", dispatcher, issuer, "reply_to: GO"),
        ]
        with patch.dict(_ORCHESTRATORS, {dispatcher: (issuer, "session")}):
            hints = summarize(entries, role=dispatcher, project=project)
        self.assertEqual([(h["activity"], h["task"], h["go"]) for h in hints], [
            ("go", "task:shared-github-reads/GH-1", None),
            ("reserved", "task:shared-github-reads/GH-1", "GO"),
        ])
        self.assertEqual(summarize(entries, role="unknown-dispatcher", project=project), [])
