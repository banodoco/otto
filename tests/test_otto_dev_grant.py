"""Fresh board authority, preserving the existing OMP envelope identities."""
import unittest
import sys
from pathlib import Path
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    from otto_dev_grant import verify_grant


TD = "transitions-dispatch-manager"
HB = "boards-hosts-manager"
TD_SESSION = "01a25d8e-2a5b-7000-9e9e-8a880398d6b4"
HB_SESSION = "01a2659a-9f2c-7000-8b6b-467477da6470"
LABEL = " (OMP session on the owner's computer; no public session URL)"


def pair(board=177):
    role, session, orch, source, target, author = (
        (TD, TD_SESSION, "transitions-dispatch-orchestrator",
         "transitions-dispatch-orchestrator" + LABEL, "transitions-dispatch-orchestrator",
         TD + LABEL + " session " + TD_SESSION) if board in (131, 177) else
        (HB, HB_SESSION, "boards-hosts-orchestrator", "omp-local-boards-hosts-orchestrator-20261210",
         "omp-local-boards-hosts-orchestrator-20261210", HB_SESSION))
    if board in (134,135):
        role, orch = "templates-dispatcher", "templates-orchestrator"
        source = target = "01a2673b-17db-7000-ae63-eccd12037efb"
        session = author = "01a2673b-17d7-7000-b4f3-970680dbde30"
    expected = dict(board=board, role=role, session=session, task="R.4", route="X",
                    base="a" * 40, packet="b" * 64)

    def comment(ident, kind, sender, to, origin, destination, reply=""):
        t = f"2026-12-12T13:13:0{ident}Z"
        body = (f"run: otto-organisations-2026-12\nmessage_id: m{ident}\nfrom: {sender}\n"
                f"from_session: {origin}\nto: {to}\nto_session: {destination}\ntype: {kind}\n"
                f"task: R.4\nroute: X\nbase: {'a'*40}\npacket_sha256: {'b'*64}{reply}"
                f"\n\nDispatch per assignment.\n\nSigned: {sender}\n")
        return dict(id=ident, created_at=t, updated_at=t, user={"login": "peteromallet"},
                    issue_url=f"https://api.github.com/repos/banodoco/otto/issues/{board}",
                    html_url=f"https://github.com/banodoco/otto/issues/{board}#issuecomment-{ident}",
                    body=body)

    go = comment(1, "GO", orch, role, source, session)
    reserve = comment(2, "RESERVE", role, orch, author, target, "\nreply_to: " + go["html_url"])
    return go, reserve, expected


class VerifyGrant(unittest.TestCase):
    def test_existing_role_signatures_all_four_boards(self):
        for board in (131, 177, 130, 132, 134, 135):
            go, reserve, args = pair(board)
            self.assertIsNone(verify_grant(go, reserve, **args))

    def test_fleet_role_admitted_on_fleet_boards_only(self):
        fleet_session = "01a27000-0000-7000-8000-000000000001"
        orch = "fleet-orchestrator"
        source = "claude-cloud session_011EzfW3AaaEnc8tuH4AHCG4"
        expected = dict(board=423, role="fleet-dispatcher", session=fleet_session,
                        task="R.4", route="X", base="a" * 40, packet="b" * 64)

        def comment(ident, kind, sender, to, origin, destination, reply=""):
            when = f"2026-12-16T13:13:0{ident}Z"
            body = (f"run: otto-organisations-2026-12\nmessage_id: f{ident}\nfrom: {sender}\n"
                    f"from_session: {origin}\nto: {to}\nto_session: {destination}\ntype: {kind}\n"
                    f"task: R.4\nroute: X\nbase: {'a'*40}\npacket_sha256: {'b'*64}{reply}"
                    f"\n\nDispatch per assignment.\n\nSigned: {sender}\n")
            return dict(id=ident, created_at=when, updated_at=when,
                        user={"login": "peteromallet"},
                        issue_url="https://api.github.com/repos/banodoco/otto/issues/423",
                        html_url=f"https://github.com/banodoco/otto/issues/423#issuecomment-{ident}",
                        body=body)

        go = comment(1, "GO", orch, "fleet-dispatcher", source, fleet_session)
        reserve = comment(2, "RESERVE", "fleet-dispatcher", orch, fleet_session, source,
                          "\nreply_to: " + go["html_url"])
        self.assertIsNone(verify_grant(go, reserve, **expected))
        with self.assertRaisesRegex(ValueError, "wrong lane or board"):
            verify_grant(go, reserve, **{**expected, "board": 130})

    def test_rejects_bad_envelopes(self):
        go, reserve, args = pair()
        for row in (go, reserve):
            for change in (dict(id=0), dict(id=True), dict(user={}), dict(user=None),
                           dict(user={"login": "other"}), dict(created_at=None),
                           dict(updated_at="2026-12-12T13:15:00Z"), dict(body=None),
                           dict(issue_url=row["issue_url"].replace("177", "131")),
                           dict(html_url=row["html_url"].replace("otto", "other"))):
                bad = {**row, **change}
                with self.subTest(change=change), self.assertRaises(ValueError):
                    verify_grant(bad if row is go else go, bad if row is reserve else reserve, **args)

    def test_tampering_or_duplicate_header_fails_closed(self):
        go, reserve, args = pair()
        for row in (go, reserve):
            body = row["body"]
            for field in ("run", "from", "to", "type", "from_session", "to_session",
                          "route", "task", "packet_sha256", "base", "message_id", "Signed"):
                for altered in (body.replace(field + ": ", "other: ", 1),
                                f"{field}: different\n" + body,
                                body.replace("Dispatch per assignment.", f"{field}: conflict")):
                    bad = dict(row, body=altered)
                    with self.subTest(field=field), self.assertRaises(ValueError):
                        verify_grant(bad if row is go else go, bad if row is reserve else reserve, **args)

    def test_reserved_after_exact_go_only(self):
        go, reserve, args = pair()
        for t in (go["created_at"], "2026-12-12T13:13:00Z"):
            with self.assertRaises(ValueError):
                verify_grant(go, dict(reserve, created_at=t, updated_at=t), **args)
        for before, after in (("issuecomment-1", "issuecomment-11"), ("m2", "m1"),
                              (TD_SESSION, HB_SESSION), ("type: RESERVE", "type: ACK"),
                              ("Signed: " + TD, "Signed: " + HB)):
            with self.assertRaises(ValueError):
                verify_grant(go, dict(reserve, body=reserve["body"].replace(before, after)), **args)

    def test_must_match_independent_inputs(self):
        go, reserve, args = pair()
        for change in (dict(board=175), dict(role=HB), dict(session=HB_SESSION),
                       dict(route="S"), dict(task="R.40"), dict(base="c"*40), dict(packet="d"*64)):
            with self.assertRaises(ValueError):
                verify_grant(go, reserve, **{**args, **change})


    def test_exact_match_still_cannot_start_a_review(self):
        for task in ("RS1", "R", "r"):
            go, reserve, args = pair()
            for item in (go, reserve):
                item["body"] = item["body"].replace("task: R.4", "task: " + task)
            with self.assertRaises(ValueError):
                verify_grant(go, reserve, **dict(args, task=task))
