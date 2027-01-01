"""C6: the ephemeral root -- the cold-boot lease and the safe stop.

Inventory and design rationale
------------------------------

The seam is ``otto/wake.py``; the verb is ``otto wake-role`` in ``otto/cli.py``.
It joins four primitives that already exist and reimplements none of them:

* GH-2 (``otto/shared_reads.py``) -- one shared reader whose signed invalidation
  carries the generation the wake acts at.
* RT-1 (``otto/hosts/worker_health.py``) -- the verdict that alone may replace a
  *live* incumbent.
* SR-2 (``otto/hosts/worker_checkpoint.py``) -- the durable checkpoint read for
  the brief and re-read before a stop.
* #502 (``deploy/aws/driver/ec2_task_driver.py``) -- the EC2 task driver's
  ``stop``.

What is asserted here:

* A cold boot on an empty host joins generation 1, reads **exactly** the comment
  it was woken by (never a tail window), enforces the trusted sender, and
  renders the turn-1 brief with the board tail and the SR-2 checkpoint.
* The lease is fenced by generation and expires by TTL. A superseded generation
  cannot act; a takeover is the previous generation plus one; a record carrying
  a process or filesystem identity is refused; and a live incumbent is replaced
  only on RT-1's own verdict.
* The stop happens only after a durable SR-2 acknowledgement and a verified
  exclusive ownership, and it refuses for a wrong sender, a stale generation,
  an expired lease, an unacknowledged checkpoint and a shared or reassigned
  host.
* WR-9's declared ``[runtime].warm_minutes`` window is the one comparison that
  decides an idle host's fate at the seam: inside it no stop is issued and the
  driver is not touched, at or past it the stop above runs exactly once, and
  every ordered gate still refuses inside it. A workspace that declares no
  window stops exactly as it did before.
* SR-3, SR-4 and RT-2 to RT-4 are *declared* hooks. None is implemented or
  imported by this seam, and asking for an unimplemented one refuses rather than
  silently succeeding.

Every test is offline: the reader, the driver and the clock are injected, so no
token, socket or account is touched.
"""
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


from otto import wake
from otto.config import load_workspace
from otto.packs.boards import boards
from otto.hosts import worker_checkpoint, worker_health
from otto.runtime import launch as launch_runtime, schedules

ROOT = Path(__file__).resolve().parents[1]
REPO = "banodoco/otto"
SECRET = "c6-shared-secret"
TRUSTED = ("otto-lead",)
COMMENT_ID = 4123456789

LEASE_IMPORTS = ("worker_recovery", "issue_handoff", "worker_inventory", "worker_drain",
                 "worker_retirement")


def comment_payload(comment_id=COMMENT_ID, author="otto-lead", body="wake this role"):
    return {
        "id": comment_id,
        "user": {"login": author},
        "body": body,
        "html_url": f"https://github.com/{REPO}/issues/1#issuecomment-{comment_id}",
        "created_at": "2026-12-18T00:00:00Z",
        "updated_at": "2026-12-18T00:01:00Z",
    }


class FakeReader:
    """A GH-2 shaped reader: one exact endpoint per comment, and a board tail."""

    def __init__(self, comments=None):
        self.comments = dict(comments or {})
        self.reads = []

    def get_json(self, endpoint):
        self.reads.append(endpoint)
        if endpoint not in self.comments:
            raise ValueError(f"no such endpoint: {endpoint}")
        return self.comments[endpoint]


class FakeDriver:
    """A #502 shaped driver: one retained record and one stop."""

    def __init__(self, records=None):
        self.records = dict(records or {})
        self.stops = []

    def inspect(self, operation_id):
        if operation_id not in self.records:
            raise KeyError(f"no operation {operation_id}")
        return dict(self.records[operation_id])

    def stop(self, operation_id, *, reason, expected_resource_id=""):
        record = self.inspect(operation_id)
        if expected_resource_id and expected_resource_id != record["resource_id"]:
            raise ValueError(
                f"{operation_id} owns {record['resource_id']}, not {expected_resource_id}")
        self.stops.append({"operation_id": operation_id, "reason": reason,
                           "expected_resource_id": expected_resource_id})
        return {"operation_id": operation_id, "resource_id": record["resource_id"],
                "state": "stopped", "stop_reason": reason}


def lease_store(temporary):
    return wake.LeaseStore(Path(temporary) / "lease.json")


def seam(temporary, reader=None, **overrides):
    values = {
        "reader": reader or FakeReader(),
        "lease_store": lease_store(temporary),
        "checkpoint_store": None,
        "trusted_senders": TRUSTED,
        "secret": SECRET,
    }
    values.update(overrides)
    return wake.WakeSeam(**values)


def request(**overrides):
    values = {"role": "manager", "session": "sess-1", "account": "acct-1",
              "repository": REPO, "comment_id": COMMENT_ID}
    values.update(overrides)
    return wake.WakeRequest(**values)


def trigger_reader(author="otto-lead", body="wake this role"):
    return FakeReader({f"/repos/{REPO}/issues/comments/{COMMENT_ID}":
                       comment_payload(author=author, body=body)})


def make_checkpoint(root, *, attempt_id="att-1", next_step="push the fix"):
    store = worker_checkpoint.CheckpointStore(root)
    assignment = worker_checkpoint.Assignment(attempt_id=attempt_id, run="run-1", task="C6")
    ref = store.upload(assignment, 1, b"diff --git a/x b/x\n", kind="patch", pushed=False)
    store.commit(assignment, [ref], base_revision="abc1234", next_step=next_step,
                 uploaded_at="2026-12-18T00:00:00Z", evidence=["tests/test_wake.py"],
                 receipts=["inv-1"])
    return store


class ColdBootTests(unittest.TestCase):
    def test_an_empty_host_joins_generation_one_and_reads_the_exact_comment(self):
        reader = trigger_reader()
        with tempfile.TemporaryDirectory() as temporary:
            booted = seam(temporary, reader=reader).boot(request(), now=1000.0)
            self.assertEqual(booted.lease.generation, 1)
            self.assertEqual(booted.lease.session, "sess-1")
            self.assertEqual(booted.trigger.comment_id, COMMENT_ID)
            self.assertEqual(reader.reads, [f"/repos/{REPO}/issues/comments/{COMMENT_ID}"])
            self.assertEqual(lease_store(temporary).read().generation, 1)

    def test_the_brief_names_the_trigger_the_tail_and_the_checkpoint(self):
        reader = trigger_reader(body="land C6")
        with tempfile.TemporaryDirectory() as temporary:
            checkpoint = make_checkpoint(Path(temporary) / "checkpoints")
            booted = seam(temporary, reader=reader, checkpoint_store=checkpoint).boot(
                request(attempt_id="att-1"), now=1000.0)
            text = booted.render()
            self.assertIn("trigger: comment %d by otto-lead" % COMMENT_ID, text)
            self.assertIn("land C6", text)
            self.assertIn("(no board tail observed)", text)
            self.assertIn("next step: push the fix", text)
            self.assertIn("attempt att-1", text)
            record = booted.brief.to_dict()
            self.assertEqual(record["checkpoint"]["found"], True)
            self.assertEqual(record["checkpoint"]["attempt_id"], "att-1")

    def test_the_brief_is_json_serialisable_and_deterministic(self):
        with tempfile.TemporaryDirectory() as temporary:
            booted = seam(temporary, reader=trigger_reader()).boot(request(), now=1000.0)
            payload = json.dumps(booted.to_dict(), sort_keys=True)
            self.assertIn("wake this role", payload)
            self.assertEqual(json.loads(payload)["brief_text"], booted.render())

    def test_the_tail_is_the_last_messages_of_the_recipients_own_read(self):
        seen = {}

        def fake_read_board(reader_arg, **kwargs):
            seen.update(kwargs)
            messages = tuple(SimpleNamespace(
                comment_id=100 + index, author="otto-lead", classification="actionable",
                logical_id=f"msg-{index}", digest=f"digest-{index}") for index in range(4))
            return SimpleNamespace(messages=messages, proposed_scan={}, segments=(1,),
                                   complete=True, coverage={}, cache_stats={})

        original = wake.boards.read_board
        wake.boards.read_board = fake_read_board
        try:
            with tempfile.TemporaryDirectory() as temporary:
                booted = seam(temporary, reader=trigger_reader()).boot(
                    request(root_issue=1, run="run-1", tail_limit=2), now=1000.0)
        finally:
            wake.boards.read_board = original
        self.assertEqual([entry.comment_id for entry in booted.brief.board_tail], [102, 103])
        self.assertEqual([entry.logical_id for entry in booted.brief.board_tail],
                         ["msg-2", "msg-3"])
        self.assertEqual(seen["repository"], REPO)
        self.assertEqual(seen["root_issue"], 1)
        self.assertEqual(seen["recipient_role"], "manager")
        self.assertIn("#102 otto-lead actionable msg-2", booted.render())

    def test_a_tail_read_that_fails_refuses_and_claims_no_lease(self):
        class Failing(FakeReader):
            def get_json(self, endpoint):
                if endpoint.endswith("/comments"):
                    raise ValueError("gh is unavailable")
                return super().get_json(endpoint)

        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=Failing(
                    {f"/repos/{REPO}/issues/comments/{COMMENT_ID}": comment_payload()})
                ).boot(request(root_issue=1, run="run-1"), now=1000.0)
            self.assertIn("cannot read the board tail", str(caught.exception))
            self.assertIsNone(lease_store(temporary).read())

    def test_a_comment_that_is_not_the_one_named_refuses(self):
        reader = FakeReader({f"/repos/{REPO}/issues/comments/{COMMENT_ID}":
                             comment_payload(comment_id=COMMENT_ID + 1)})
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=reader).boot(request(), now=1000.0)
            self.assertIn("exact triggering comment", str(caught.exception))
            self.assertIsNone(lease_store(temporary).read())

    def test_an_unreadable_comment_refuses_rather_than_booting_empty(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=FakeReader()).boot(request(), now=1000.0)
            self.assertIn("cannot read comment", str(caught.exception))
            self.assertIsNone(lease_store(temporary).read())



TASKS_ONE_CARD = (
    "| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
    "| --- | --- | --- | --- | --- | --- |\n"
    "| C1 Land the thing | N | \u2014 | otto/x.py | a focused test | [ ] |\n"
)


def grant_file(root, text="one PR from main; no merge, no release"):
    path = Path(root) / "grant.md"
    path.write_text(text + "\n", encoding="utf-8")
    return path


class FreshSessionContextTests(unittest.TestCase):
    """WR-7: a fresh session rebuilds its context from the brief alone."""

    def renderer(self, root):
        from otto.runtime.brief import render_brief

        def render(request):
            return render_brief(
                role=request.role, project="p-alpha", task="C1",
                tasks_text=TASKS_ONE_CARD, standing_grant=grant_file(root),
                board=f"{REPO}#590", repo=REPO)

        return render

    def test_the_brief_carries_the_layers_the_prior_exchange_and_the_checkpoint(self):
        with tempfile.TemporaryDirectory() as temporary:
            checkpoint = make_checkpoint(Path(temporary) / "checkpoints")
            booted = seam(
                temporary, reader=trigger_reader(), checkpoint_store=checkpoint,
                renderer=self.renderer(temporary),
                journal_reader=lambda request: (
                    {"key": "j-1", "state": "pending", "message_type": "STATUS",
                     "comment_id": 4321},),
            ).boot(request(attempt_id="att-1"), now=1000.0)
            text = booted.render()
            self.assertIn("role manager", text)                 # role
            self.assertIn("otto/x.py", text)                    # scope paths (layer 2)
            self.assertIn("one PR from main", text)             # grant (layer 3)
            self.assertIn("--- brief layers ---", text)
            self.assertIn("next step: push the fix", text)      # checkpoint
            self.assertIn("j-1 pending STATUS #4321", text)     # unacknowledged journal
            self.assertEqual(booted.brief.journal[0]["state"], "pending")
            self.assertEqual(sorted(booted.brief.layers),
                             ["contract", "envelope", "role_posture", "scope"])
            self.assertEqual(booted.brief.to_dict()["layers"], booted.brief.layers)

    def test_the_pointer_prompt_is_capped_at_the_transport_ceiling(self):
        with tempfile.TemporaryDirectory() as temporary:
            booted = seam(temporary, reader=trigger_reader()).boot(request(), now=1000.0)
            self.assertLessEqual(len(booted.brief.pointer_prompt().encode("utf-8")),
                                 wake.PROMPT_LIMIT_BYTES)
            capped = booted.brief.pointer_prompt(limit_bytes=120)
            self.assertLessEqual(len(capped.encode("utf-8")), 120)
            self.assertTrue(booted.render().startswith(capped[:20]))

    def test_a_refusing_renderer_stops_the_boot_and_claims_no_lease(self):
        def refusing(request):
            return {"ok": False, "reasons": ["unmet dependencies for C1: C0"]}

        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=trigger_reader(),
                     renderer=refusing).boot(request(), now=1000.0)
            self.assertIn("unmet dependencies", str(caught.exception))
            self.assertIsNone(lease_store(temporary).read())

    def test_the_rendered_brief_passes_the_credential_guard(self):
        from otto.runtime.launch import assert_no_credentials

        with tempfile.TemporaryDirectory() as temporary:
            booted = seam(temporary, reader=trigger_reader(),
                          renderer=self.renderer(temporary)).boot(request(), now=1000.0)
            assert_no_credentials(booted.render(), where="turn-1 brief")
            assert_no_credentials(booted.brief.pointer_prompt(), where="pointer prompt")

    def test_a_chairman_role_renders_its_own_posture(self):
        from otto.runtime.brief import render_brief

        rendered = render_brief(role="chairman", reference_docs={"plan": "dev/plan.md"})
        self.assertTrue(rendered["ok"])
        self.assertIn("# Role: chairman", rendered["layers"]["role_posture"])


class ReachabilityDirectoryTests(unittest.TestCase):
    """Opus 5.5 invariant 3: the directory renders offline; held check-ins dedupe."""

    ROWS = [
        {"role": "otto-lead", "board": f"{REPO}#174", "wake_owner": "relay",
         "session": "otto-lead"},
        {"role": "boards-hosts-orchestrator", "board": f"{REPO}#176",
         "wake_owner": "relay", "session": "boards-hosts-orchestrator"},
    ]

    def test_render_directory_names_each_recipient_and_degrades_offline(self):
        from otto.runtime.brief import render_directory

        text = render_directory(self.ROWS, {"otto-lead": "active"})
        self.assertIn("Who you can message", text)
        self.assertIn(f"`otto-lead` — board `{REPO}#174` — wake owner `relay` — "
                      "state `active`", text)
        self.assertIn("state `UNKNOWN`", text)  # a map miss is never silent

    def test_render_directory_of_nothing_says_so(self):
        from otto.runtime.brief import render_directory

        self.assertIn("none declared", render_directory([]))

    def test_a_malformed_directory_row_is_refused_not_dropped(self):
        from otto.runtime.brief import render_directory

        with self.assertRaises(TypeError):
            render_directory(["otto-lead"])

    def test_held_check_ins_dedupe_by_repo_issue_comment_id(self):
        from otto.runtime.brief import dedupe_held_check_ins, render_held_check_ins

        entries = [
            {"repo": REPO, "issue": 590, "comment_id": 7, "type": "CLAIM", "from": "a"},
            {"repo": REPO, "issue": 590, "comment_id": 7, "type": "CLAIM", "from": "a"},
            {"repo": REPO, "issue": 176, "comment_id": 7, "type": "STATUS", "from": "b"},
        ]
        self.assertEqual(len(dedupe_held_check_ins(entries)), 2)
        text = render_held_check_ins(entries)
        self.assertEqual(text.count("comment `7`"), 2)
        self.assertIn(f"{REPO}#590", text)
        self.assertIn(f"{REPO}#176", text)

    def test_render_brief_embeds_the_directory_and_held_check_ins(self):
        from otto.runtime.brief import render_brief

        rendered = render_brief(
            role="orchestrator", lane="boards-and-hosts", board=f"{REPO}#176",
            lead_board=f"{REPO}#174", directory=self.ROWS, delivery_state={},
            held_check_ins=[{"repo": REPO, "issue": 176, "comment_id": 9,
                             "type": "CLAIM", "from": "boards-hosts-orchestrator"}])
        self.assertTrue(rendered["ok"])
        envelope = rendered["layers"]["envelope"]
        self.assertIn("Who you can message", envelope)
        self.assertIn("state `UNKNOWN`", envelope)
        self.assertIn("Held check-ins", envelope)
        self.assertEqual(rendered["held_check_ins"][0]["comment_id"], 9)

    def test_turn_one_brief_surfaces_the_directory_and_held_check_ins(self):
        def renderer(_request):
            return {"ok": True, "layers": {"envelope": "x"}, "directory": self.ROWS,
                    "held_check_ins": [{"repo": REPO, "issue": 590, "comment_id": 7,
                                        "type": "CLAIM"}]}

        with tempfile.TemporaryDirectory() as temporary:
            booted = seam(temporary, reader=trigger_reader(),
                          renderer=renderer).boot(request(), now=1000.0)
            text = booted.render()
            self.assertIn("--- who you can message ---", text)
            self.assertIn("otto-lead", text)
            self.assertIn("--- held check-ins (deduped by repo, issue, comment_id) ---",
                          text)
            self.assertIn(f"{REPO}#590 comment 7 CLAIM", text)
            self.assertEqual(booted.brief.to_dict()["held_check_ins"][0]["comment_id"], 7)


class TrustedSenderTests(unittest.TestCase):
    def comment(self, author="otto-lead"):
        return wake.read_trigger_comment(trigger_reader(author=author),
                                        repository=REPO, comment_id=COMMENT_ID)

    def test_a_trusted_sender_passes(self):
        self.assertEqual(wake.check_trusted_sender(self.comment(), trusted_senders=TRUSTED),
                         "otto-lead")

    def test_the_login_match_is_whole_and_case_insensitive(self):
        self.assertEqual(
            wake.check_trusted_sender(self.comment(author="Otto-Lead"),
                                      trusted_senders=("OTTO-LEAD",)),
            "Otto-Lead")

    def test_a_wrong_sender_refuses_before_any_lease_is_written(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=trigger_reader(author="stranger")).boot(
                    request(), now=1000.0)
            self.assertIn("not a trusted sender", str(caught.exception))
            self.assertIsNone(lease_store(temporary).read())

    def test_a_prefix_of_a_trusted_login_is_not_a_trusted_sender(self):
        with self.assertRaises(wake.WakeRefused):
            wake.check_trusted_sender(self.comment(author="otto"), trusted_senders=TRUSTED)

    def test_an_empty_allowlist_is_not_a_permit(self):
        with self.assertRaises(wake.WakeRefused) as caught:
            wake.check_trusted_sender(self.comment(), trusted_senders=())
        self.assertIn("no trusted sender", str(caught.exception))
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused):
                seam(temporary, trusted_senders=())


class LeaseFenceTests(unittest.TestCase):
    def acquire(self, store, **overrides):
        values = {"role": "manager", "session": "sess-1", "account": "acct-1",
                  "wake_id": "wake-1", "now": 0.0, "ttl_seconds": 60.0}
        values.update(overrides)
        return store.acquire(**values)

    def test_the_lease_expires_by_ttl_and_a_new_session_takes_over(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = lease_store(temporary)
            first = self.acquire(store)
            self.assertTrue(first.live(0.0))
            self.assertFalse(first.live(60.0))
            with self.assertRaises(wake.WakeRefused):
                self.acquire(store, session="sess-2", wake_id="wake-2", now=59.0)
            second = self.acquire(store, session="sess-2", wake_id="wake-2", now=60.0)
            self.assertEqual(second.generation, 2)
            self.assertEqual(second.predecessor, "sess-1")

    def test_the_fence_is_a_generation_and_never_a_machine(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = lease_store(temporary)
            first = self.acquire(store)
            other = self.acquire(store, session="sess-9", wake_id="wake-9", now=120.0)
            self.assertEqual((first.generation, other.generation), (1, 2))
            self.assertNotEqual(first.session, other.session)
            for name in ("pid", "st_dev", "st_ino", "boot_id", "hostname", "machine"):
                self.assertNotIn(name, first.to_dict())

    def test_a_superseded_generation_never_acts_and_is_never_renewed(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = lease_store(temporary)
            first = self.acquire(store, ttl_seconds=10.0)
            second = self.acquire(store, session="sess-2", wake_id="wake-2", now=20.0,
                                  ttl_seconds=10.0)
            self.assertEqual(second.generation, 2)
            for call in (lambda: store.authorise(first, now=21.0),
                         lambda: store.renew(first, now=21.0),
                         lambda: store.release(first, now=21.0)):
                with self.subTest(call=call):
                    with self.assertRaises(wake.WakeRefused) as caught:
                        call()
                    self.assertIn("superseded", str(caught.exception))
            self.assertEqual(store.authorise(second, now=21.0).generation, 2)

    def test_an_expired_holder_never_acts_even_while_it_holds_the_record(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = lease_store(temporary)
            lease = self.acquire(store, ttl_seconds=10.0)
            with self.assertRaises(wake.WakeRefused) as caught:
                store.authorise(lease, now=10.0)
            self.assertIn("expired holder never acts", str(caught.exception))

    def test_a_released_lease_is_not_live_and_the_next_join_bumps_the_generation(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = lease_store(temporary)
            lease = self.acquire(store, ttl_seconds=600.0)
            store.release(lease, now=1.0)
            self.assertFalse(store.read().live(2.0))
            nxt = self.acquire(store, session="sess-2", wake_id="wake-2", now=2.0,
                               ttl_seconds=600.0)
            self.assertEqual(nxt.generation, 2)

    def test_re_joining_as_the_same_session_renews_its_own_generation(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = lease_store(temporary)
            self.acquire(store, ttl_seconds=10.0)
            again = self.acquire(store, wake_id="wake-1b", now=5.0, ttl_seconds=10.0)
            self.assertEqual(again.generation, 1)
            self.assertEqual(again.wake_id, "wake-1b")
            self.assertEqual(store.read().generation, 1)

    def test_a_stale_wake_generation_never_takes_a_lease(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = lease_store(temporary)
            self.acquire(store, wake_id="wake-2", wake_generation=2, ttl_seconds=1.0)
            with self.assertRaises(wake.WakeRefused) as caught:
                self.acquire(store, session="sess-2", wake_id="wake-1", wake_generation=1,
                             now=5.0, ttl_seconds=10.0)
            self.assertIn("already superseded", str(caught.exception))

    def test_a_session_cannot_reuse_its_name_for_another_role(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = lease_store(temporary)
            self.acquire(store, ttl_seconds=600.0)
            with self.assertRaises(wake.WakeRefused) as caught:
                self.acquire(store, role="orchestrator", wake_id="wake-2", now=1.0,
                             ttl_seconds=600.0)
            self.assertIn("holds role 'manager'", str(caught.exception))

    def test_no_lease_field_names_a_process_or_a_filesystem(self):
        with tempfile.TemporaryDirectory() as temporary:
            lease = seam(temporary, reader=trigger_reader()).boot(request(), now=1000.0).lease
            self.assertEqual(set(lease.to_dict()), set(wake.LEASE_FIELDS))
            on_disk = json.loads((Path(temporary) / "lease.json").read_text(encoding="utf-8"))
            self.assertEqual(set(on_disk["lease"]), set(wake.LEASE_FIELDS))
            self.assertEqual(on_disk["schema"], wake.SCHEMA)

    def test_a_record_carrying_a_host_identity_is_refused_not_read(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lease.json"
            path.write_text(json.dumps({"schema": wake.SCHEMA, "lease": {
                "role": "manager", "session": "sess-1", "account": "acct-1",
                "generation": 1, "wake_generation": 1, "wake_id": "wake-1",
                "acquired_at": 0.0, "ttl_seconds": 60.0, "released_at": None,
                "predecessor": "", "pid": 4242}}), encoding="utf-8")
            with self.assertRaises(wake.WakeRefused) as caught:
                wake.LeaseStore(path).read()
            self.assertIn("does not fence", str(caught.exception))

    def test_a_corrupt_store_refuses_rather_than_granting_a_fresh_generation(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lease.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(wake.WakeRefused):
                self.acquire(wake.LeaseStore(path))

    def test_a_lease_needs_a_positive_ttl(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused):
                self.acquire(lease_store(temporary), ttl_seconds=0)

    def test_the_seam_reads_no_process_or_filesystem_identity_of_its_own(self):
        source = (ROOT / "otto" / "wake.py").read_text(encoding="utf-8")
        for forbidden in ("os.getpid", "getppid", "st_dev", "os.stat"):
            self.assertNotIn(forbidden, source)


class TakeoverTests(unittest.TestCase):
    def store(self, temporary):
        store = wake.LeaseStore(Path(temporary) / "lease.json")
        store.acquire(role="manager", session="sess-1", account="acct-1", wake_id="wake-1",
                      now=0.0, ttl_seconds=600.0)
        return store

    def idle_verdict(self):
        return wake.health_from_observations(
            [{"source": worker_health.Source.CHILD, "at": 200.0,
              "state": worker_health.Child.RUNNING},
             {"source": worker_health.Source.TASK, "at": 200.0,
              "state": worker_health.Task.FINISHED, "event_at": 0.0}], now=200.0)

    def test_a_live_incumbent_is_replaced_only_on_rt1s_own_verdict(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = self.store(temporary)
            with self.assertRaises(wake.WakeRefused) as caught:
                store.acquire(role="manager", session="sess-2", account="acct-1",
                              wake_id="wake-2", now=1.0, ttl_seconds=600.0)
            self.assertIn("RT-1", str(caught.exception))
            idle = self.idle_verdict()
            self.assertEqual(idle.state, worker_health.HealthState.IDLE)
            self.assertTrue(idle.may_terminate)
            taken = store.acquire(role="manager", session="sess-2", account="acct-1",
                                  wake_id="wake-2", now=200.0, ttl_seconds=600.0,
                                  predecessor_health=idle)
            self.assertEqual(taken.generation, 2)
            self.assertEqual(taken.predecessor, "sess-1")

    def test_a_confirmed_exit_alone_does_not_authorise_a_takeover(self):
        """RT-1 never authorises termination on an exit; it asks for verification."""
        verdict = wake.health_from_observations(
            [{"source": worker_health.Source.CHILD, "at": 1.0,
              "state": worker_health.Child.EXITED}], now=1.0)
        self.assertEqual(verdict.state, worker_health.HealthState.EXITED)
        self.assertFalse(verdict.may_terminate)
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                self.store(temporary).acquire(
                    role="manager", session="sess-2", account="acct-1", wake_id="wake-2",
                    now=1.0, ttl_seconds=600.0, predecessor_health=verdict)
            self.assertIn("does not authorise a takeover", str(caught.exception))

    def test_a_running_incumbent_is_never_replaced_on_merely_quiet_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = self.store(temporary)
            verdict = wake.health_from_observations(
                [{"source": worker_health.Source.HEARTBEAT, "at": 500.0, "state": "ok"},
                 {"source": worker_health.Source.LOG, "at": 500.0,
                  "state": worker_health.Log.PRESENT}], now=500.0)
            self.assertFalse(verdict.may_terminate)
            with self.assertRaises(wake.WakeRefused):
                store.acquire(role="manager", session="sess-2", account="acct-1",
                              wake_id="wake-2", now=500.0, ttl_seconds=600.0,
                              predecessor_health=verdict)

    def test_a_takeover_without_an_rt1_verdict_object_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = self.store(temporary)
            with self.assertRaises(wake.WakeRefused) as caught:
                store.acquire(role="manager", session="sess-2", account="acct-1",
                              wake_id="wake-2", now=1.0, ttl_seconds=600.0,
                              predecessor_health={"may_terminate": True})
            self.assertIn("RT-1", str(caught.exception))


class EnvelopeTests(unittest.TestCase):
    def envelope(self, generation=3, sender="otto-lead"):
        from otto.shared_reads import sign_event

        return sign_event(
            SECRET, account="acct-1", endpoint=f"/repos/{REPO}/issues/1/comments",
            sender=sender, delivery_id="dlv-1", generation=generation)

    def test_a_verified_envelope_carries_the_wake_generation(self):
        with tempfile.TemporaryDirectory() as temporary:
            booted = seam(temporary, reader=trigger_reader()).boot(
                request(), envelope=self.envelope(generation=3), now=1000.0)
            self.assertEqual(booted.lease.wake_generation, 3)
            self.assertEqual(booted.event["sender"], "otto-lead")
            self.assertEqual(booted.event["generation"], 3)

    def test_a_forged_envelope_is_refused_before_the_lease(self):
        forged = self.envelope()
        forged["sender"] = "stranger"
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=trigger_reader()).boot(request(), envelope=forged,
                                                             now=1000.0)
            self.assertIn("envelope was refused", str(caught.exception))
            self.assertIsNone(lease_store(temporary).read())

    def test_a_trusted_sender_rule_applies_to_the_envelope_too(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused):
                seam(temporary, reader=trigger_reader()).boot(
                    request(), envelope=self.envelope(sender="someone-else"), now=1000.0)

    def test_an_envelope_without_a_secret_refuses(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=trigger_reader(), secret=None).boot(
                    request(), envelope=self.envelope(), now=1000.0)
            self.assertIn("shared secret", str(caught.exception))

    def test_an_event_for_another_account_cannot_dispatch_this_request(self):
        """A signed event for one account never authorises another's request."""
        with tempfile.TemporaryDirectory() as temporary:
            reader = trigger_reader()
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=reader).boot(
                    request(account="acct-2"), envelope=self.envelope(), now=1000.0)
            self.assertIn("signed for account 'acct-1'", str(caught.exception))
            self.assertEqual(reader.reads, [])
            self.assertIsNone(lease_store(temporary).read())

    def test_an_event_for_another_target_cannot_dispatch_this_request(self):
        """The signed target is bound to the request's repository."""
        with tempfile.TemporaryDirectory() as temporary:
            reader = trigger_reader()
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=reader).boot(
                    request(repository="other/repo"), envelope=self.envelope(), now=1000.0)
            self.assertIn("names target 'banodoco/otto'", str(caught.exception))
            self.assertEqual(reader.reads, [])
            self.assertIsNone(lease_store(temporary).read())

    def test_an_event_naming_no_repository_target_is_refused(self):
        """An unprovable target is never accepted as a match."""
        from otto.shared_reads import sign_event
        envelope = sign_event(SECRET, account="acct-1",
                              endpoint="/installation/repositories", sender="otto-lead",
                              delivery_id="dlv-2", generation=4)
        with tempfile.TemporaryDirectory() as temporary:
            reader = trigger_reader()
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=reader).boot(request(), envelope=envelope, now=1000.0)
            self.assertIn("names no repository target", str(caught.exception))
            self.assertEqual(reader.reads, [])

    def test_an_event_for_another_issue_cannot_dispatch_this_request(self):
        """A signed /issues/{N} is bound to the request's root issue, before any read."""
        from otto.shared_reads import sign_event
        envelope = sign_event(SECRET, account="acct-1",
                              endpoint=f"/repos/{REPO}/issues/1/comments",
                              sender="otto-lead", delivery_id="dlv-issue", generation=5)
        with tempfile.TemporaryDirectory() as temporary:
            reader = trigger_reader()
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=reader).boot(
                    request(root_issue=176), envelope=envelope, now=1000.0)
            self.assertIn("names issue 1", str(caught.exception))
            self.assertEqual(reader.reads, [])
            self.assertIsNone(lease_store(temporary).read())

    def test_a_signed_issue_the_request_omits_is_confirmed_from_the_read_comment(self):
        """No --board-issue: the fetched comment's own URL must name the signed issue."""
        from otto.shared_reads import sign_event
        envelope = sign_event(SECRET, account="acct-1",
                              endpoint=f"/repos/{REPO}/issues/176/comments",
                              sender="otto-lead", delivery_id="dlv-url", generation=5)
        reader = FakeReader({f"/repos/{REPO}/issues/comments/{COMMENT_ID}":
                             comment_payload()})  # html_url names issue 1, not 176
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=reader).boot(request(), envelope=envelope, now=1000.0)
            self.assertIn("comment is on issue 1", str(caught.exception))
            self.assertIsNone(lease_store(temporary).read())

    def test_a_signed_issue_the_request_omits_but_the_comment_confirms_boots(self):
        from otto.shared_reads import sign_event
        envelope = sign_event(SECRET, account="acct-1",
                              endpoint=f"/repos/{REPO}/issues/1/comments",
                              sender="otto-lead", delivery_id="dlv-confirm", generation=5)
        with tempfile.TemporaryDirectory() as temporary:
            booted = seam(temporary, reader=trigger_reader()).boot(
                request(), envelope=envelope, now=1000.0)
            self.assertEqual(booted.lease.wake_generation, 5)

    def test_a_matching_root_issue_still_confirms_the_comment_issue(self):
        """Even when --board-issue matches the signed /issues/{N}, the fetched
        comment's own issue is confirmed: a signed event for one issue must not
        dispatch a request that wakes on a comment on another (cross-issue
        comment replay)."""
        from otto.shared_reads import sign_event
        envelope = sign_event(SECRET, account="acct-1",
                              endpoint=f"/repos/{REPO}/issues/176/comments",
                              sender="otto-lead", delivery_id="dlv-match", generation=8)

        def fake_read_board(reader_arg, **kwargs):
            return SimpleNamespace(messages=(), proposed_scan={}, segments=(1,),
                                   complete=True, coverage={}, cache_stats={})

        reader = trigger_reader()  # its comment's html_url names issue 1, not 176
        original = wake.boards.read_board
        wake.boards.read_board = fake_read_board
        try:
            with tempfile.TemporaryDirectory() as temporary:
                with self.assertRaises(wake.WakeRefused) as caught:
                    seam(temporary, reader=reader).boot(
                        request(root_issue=176, run="run-1"), envelope=envelope,
                        now=1000.0)
                self.assertIn("comment is on issue 1", str(caught.exception))
                self.assertIsNone(lease_store(temporary).read())
        finally:
            wake.boards.read_board = original

    def test_an_event_for_another_comment_cannot_dispatch_this_request(self):
        """A signed /issues/comments/{id} is bound to the request's comment, before any read."""
        from otto.shared_reads import sign_event
        envelope = sign_event(SECRET, account="acct-1",
                              endpoint=f"/repos/{REPO}/issues/comments/111",
                              sender="otto-lead", delivery_id="dlv-comment", generation=6)
        with tempfile.TemporaryDirectory() as temporary:
            reader = trigger_reader()
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=reader).boot(
                    request(comment_id=222), envelope=envelope, now=1000.0)
            self.assertIn("names comment 111", str(caught.exception))
            self.assertEqual(reader.reads, [])
            self.assertIsNone(lease_store(temporary).read())

    def test_a_signed_endpoint_with_a_traversal_or_dirty_segment_is_refused(self):
        """`..`, an empty segment, a query or a fragment never resolves a repository."""
        from otto.shared_reads import sign_event
        for endpoint in (f"/repos/{REPO}/../evil/repo/issues/1/comments",
                         f"/repos/{REPO}//issues/1/comments",
                         f"/repos/{REPO}/issues/1/comments?per_page=1",
                         f"/repos/{REPO}/issues/1/comments#frag"):
            with self.subTest(endpoint=endpoint):
                envelope = sign_event(SECRET, account="acct-1", endpoint=endpoint,
                                      sender="otto-lead", delivery_id="dlv-path",
                                      generation=7)
                with tempfile.TemporaryDirectory() as temporary:
                    reader = trigger_reader()
                    with self.assertRaises(wake.WakeRefused):
                        seam(temporary, reader=reader).boot(request(), envelope=envelope,
                                                            now=1000.0)
                    self.assertEqual(reader.reads, [])
                    self.assertIsNone(lease_store(temporary).read())
            self.assertIsNone(lease_store(temporary).read())



class SharedReadScopeTests(unittest.TestCase):
    """The wake reader's cache scope is the host's credential, never the label.

    ``otto wake-role --account`` is a caller-supplied label. If the reader's
    cache scope followed it, two different tokens claiming one account would
    share cached board bodies. The production ``_build_seam`` therefore lets
    ``default_board_reader`` derive the scope from the credential context
    (``otto/boards.py:board_credential_scope``); these cases prove it.
    """

    def args(self, **overrides):
        values = {
            "role": "manager", "session": "sess-1", "account": "acct-1", "repo": REPO,
            "comment_id": COMMENT_ID, "lease_store": Path("/tmp/wake-lease.json"),
            "ttl_seconds": wake.DEFAULT_TTL_SECONDS, "trusted_sender": ["otto-lead"],
            "cache_dir": None, "board_issue": 0, "run": "", "tail_limit": 10,
            "manifests": None, "attempt_id": "", "envelope": None,
            "event_secret_file": None, "health_observations": None, "state_dir": None,
            "exit": False,
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    def scope_for(self, token):
        with mock.patch.dict(os.environ, {"GH_TOKEN": token}):
            return wake._build_seam(self.args()).reader.scope

    def test_the_reader_scope_is_derived_from_the_credential_not_the_label(self):
        scope = self.scope_for("token-a")
        self.assertNotEqual(scope, "acct-1")
        self.assertEqual(scope, "ctx-" + hashlib.sha256(b"token-a").hexdigest()[:16])

    def test_two_tokens_claiming_one_account_get_isolated_scopes(self):
        self.assertNotEqual(self.scope_for("token-a"), self.scope_for("token-b"))


class SafeStopTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temporary, True)
        self.checkpoints = make_checkpoint(Path(self.temporary) / "checkpoints")
        self.seam = seam(self.temporary, reader=trigger_reader(),
                         checkpoint_store=self.checkpoints)
        self.booted = self.seam.boot(request(attempt_id="att-1"), now=1000.0)
        self.driver = FakeDriver({"op-1": {
            "operation_id": "op-1",
            "resource_id": "otto-ec2/i-0123456789abcdef0/job/command",
            "cluster": "i-0123456789abcdef0", "generation": 1, "state": "running"}})
        self.ack = wake.acknowledge_checkpoint(self.checkpoints, attempt_id="att-1",
                                               read_at=1000.0)

    def ownership(self, **overrides):
        values = {"operation_id": "op-1",
                  "resource_id": "otto-ec2/i-0123456789abcdef0/job/command",
                  "instance_id": "i-0123456789abcdef0"}
        values.update(overrides)
        return wake.ExclusiveOwnership(**values)

    def test_a_terminal_exit_stops_the_one_owned_instance_after_a_durable_ack(self):
        receipt = self.seam.exit(self.booted, ack=self.ack, ownership=self.ownership(),
                                 driver=self.driver, now=1001.0)
        self.assertEqual(receipt["state"], "stopped")
        self.assertEqual(len(self.driver.stops), 1)
        self.assertEqual(self.driver.stops[0]["operation_id"], "op-1")
        self.assertEqual(self.driver.stops[0]["expected_resource_id"],
                         "otto-ec2/i-0123456789abcdef0/job/command")

    def test_an_unacknowledged_checkpoint_refuses_the_stop(self):
        with self.assertRaises(wake.WakeRefused) as caught:
            wake.acknowledge_checkpoint(self.checkpoints, attempt_id="att-missing",
                                        read_at=1000.0)
        self.assertIn("no durable checkpoint", str(caught.exception))
        with self.assertRaises(wake.WakeRefused):
            self.seam.exit(self.booted, ack=None, ownership=self.ownership(),
                           driver=self.driver, now=1001.0)
        self.assertEqual(self.driver.stops, [])

    def test_an_incomplete_checkpoint_refuses_the_stop(self):
        store = worker_checkpoint.CheckpointStore(Path(self.temporary) / "checkpoints")
        assignment = worker_checkpoint.Assignment(attempt_id="att-gap", run="run-1", task="C6")
        ref = store.upload(assignment, 1, b"uncommitted\n")
        store.commit(assignment, [ref], base_revision="abc1234", next_step="finish",
                     uploaded_at="2026-12-18T00:00:00Z", status="gaps",
                     gaps=["push never confirmed"])
        with self.assertRaises(wake.WakeRefused) as caught:
            wake.acknowledge_checkpoint(store, attempt_id="att-gap", read_at=1000.0)
        self.assertIn("no durable checkpoint", str(caught.exception))
        self.assertEqual(self.driver.stops, [])

    def test_a_superseded_generation_refuses_the_stop(self):
        self.seam.release(self.booted, now=1001.0)
        successor = self.seam.leases.acquire(
            role="manager", session="sess-2", account="acct-1", wake_id="wake-2",
            now=1001.0, ttl_seconds=600.0)
        self.assertEqual(successor.generation, 2)
        with self.assertRaises(wake.WakeRefused) as caught:
            self.seam.exit(self.booted, ack=self.ack, ownership=self.ownership(),
                           driver=self.driver, now=1002.0)
        self.assertIn("superseded", str(caught.exception))
        self.assertEqual(self.driver.stops, [])

    def test_an_expired_lease_refuses_the_stop(self):
        with self.assertRaises(wake.WakeRefused) as caught:
            self.seam.exit(self.booted, ack=self.ack, ownership=self.ownership(),
                           driver=self.driver, now=1000.0 + wake.DEFAULT_TTL_SECONDS)
        self.assertIn("expired holder never acts", str(caught.exception))
        self.assertEqual(self.driver.stops, [])

    def test_a_wrong_sender_never_reaches_a_lease_let_alone_a_stop(self):
        other = seam(self.temporary, reader=trigger_reader(author="stranger"),
                     checkpoint_store=self.checkpoints)
        with self.assertRaises(wake.WakeRefused):
            other.boot(request(attempt_id="att-1"), now=1001.0)
        self.assertEqual(self.driver.stops, [])

    def test_ownership_is_read_from_the_drivers_own_record(self):
        ownership = wake.ownership_from_driver(self.driver, operation_id="op-1",
                                              expected_instance="i-0123456789abcdef0")
        self.assertTrue(ownership.exclusive)
        self.assertFalse(ownership.reassigned)
        self.assertEqual(ownership.resource_id, "otto-ec2/i-0123456789abcdef0/job/command")

    def test_a_reassigned_host_refuses_the_stop(self):
        ownership = wake.ownership_from_driver(self.driver, operation_id="op-1",
                                              expected_instance="i-0ffffffffffffffff")
        self.assertTrue(ownership.reassigned)
        with self.assertRaises(wake.WakeRefused) as caught:
            self.seam.exit(self.booted, ack=self.ack, ownership=ownership,
                           driver=self.driver, now=1001.0)
        self.assertIn("reassigned", str(caught.exception))
        self.assertEqual(self.driver.stops, [])

    def test_a_shared_host_refuses_the_stop(self):
        with self.assertRaises(wake.WakeRefused) as caught:
            self.seam.exit(self.booted, ack=self.ack, ownership=self.ownership(shared=True),
                           driver=self.driver, now=1001.0)
        self.assertIn("shared host", str(caught.exception))
        self.assertEqual(self.driver.stops, [])

    def test_a_non_exclusive_claim_refuses_the_stop(self):
        with self.assertRaises(wake.WakeRefused) as caught:
            self.seam.exit(self.booted, ack=self.ack,
                           ownership=self.ownership(exclusive=False), driver=self.driver,
                           now=1001.0)
        self.assertIn("not exclusively owned", str(caught.exception))
        self.assertEqual(self.driver.stops, [])

    def test_an_operation_with_no_retained_record_refuses_the_stop(self):
        with self.assertRaises(wake.WakeRefused) as caught:
            wake.ownership_from_driver(self.driver, operation_id="op-nope")
        self.assertIn("no retained operation record", str(caught.exception))

    def test_a_driver_refusal_is_reported_as_a_refusal_not_a_stop(self):
        class Refusing(FakeDriver):
            def stop(self, operation_id, *, reason, expected_resource_id=""):
                raise RuntimeError("the fleet refused this stop")

        with self.assertRaises(wake.WakeRefused) as caught:
            self.seam.exit(self.booted, ack=self.ack, ownership=self.ownership(),
                           driver=Refusing(self.driver.records), now=1001.0)
        self.assertIn("refused the stop", str(caught.exception))

    def test_a_lost_stop_reply_is_unresolved_not_refused_and_not_a_stop(self):
        class LostReply(Exception):
            code = "transport-error"

        class Unreachable(FakeDriver):
            def stop(self, operation_id, *, reason, expected_resource_id=""):
                raise LostReply("lost StopTask reply")

        with self.assertRaises(wake.WakeUnresolved) as caught:
            self.seam.exit(self.booted, ack=self.ack, ownership=self.ownership(),
                           driver=Unreachable(self.driver.records), now=1001.0)
        self.assertIn("never re-send it blind", str(caught.exception))
        self.assertFalse(issubclass(wake.WakeUnresolved, wake.WakeRefused))

    def test_a_record_that_still_owes_an_outcome_is_unresolved(self):
        class Stopping(FakeDriver):
            def stop(self, operation_id, *, reason, expected_resource_id=""):
                return {"operation_id": operation_id, "state": "stopping", "unresolved": True}

        with self.assertRaises(wake.WakeUnresolved) as caught:
            self.seam.exit(self.booted, ack=self.ack, ownership=self.ownership(),
                           driver=Stopping(self.driver.records), now=1001.0)
        self.assertIn("has not read back stopped", str(caught.exception))

    def test_a_settled_record_reports_the_stop(self):
        class Settled(FakeDriver):
            def stop(self, operation_id, *, reason, expected_resource_id=""):
                return {"operation_id": operation_id, "state": "stopped", "unresolved": False}

        receipt = self.seam.exit(self.booted, ack=self.ack, ownership=self.ownership(),
                                 driver=Settled(self.driver.records), now=1001.0)
        self.assertEqual(receipt["state"], "stopped")
        self.assertFalse(receipt["unresolved"])

    def test_the_driver_is_touched_from_exactly_one_place_and_never_from_a_cleanup_path(self):
        source = (ROOT / "otto" / "wake.py").read_text(encoding="utf-8")
        self.assertEqual(source.count("driver.stop("), 1)
        body = source.split("def stop_owned_instance")[1].split("\ndef ")[0]
        self.assertNotIn("finally", body)


class WarmWindowTests(unittest.TestCase):
    """WR-9: the one comparison that decides whether an idle host is stopped."""

    def test_a_workspace_that_declared_nothing_is_never_inside_a_window(self):
        self.assertFalse(wake.WarmWindow().covers(idle_since=1000.0, now=1000.0))
        self.assertFalse(wake.WarmWindow(None).covers(idle_since=0.0, now=10 ** 9))

    def test_inside_the_window_is_kept_warm_and_at_or_past_it_is_not(self):
        window = wake.WarmWindow(5)
        self.assertEqual(window.seconds, 300.0)
        self.assertTrue(window.covers(idle_since=1000.0, now=1000.0))
        self.assertTrue(window.covers(idle_since=1000.0, now=1299.5))
        self.assertFalse(window.covers(idle_since=1000.0, now=1300.0))
        self.assertFalse(window.covers(idle_since=1000.0, now=1300.5))

    def test_a_declared_zero_window_keeps_nothing_warm(self):
        self.assertFalse(wake.WarmWindow(0).covers(idle_since=1000.0, now=1000.0))

    def test_a_negative_window_is_refused_rather_than_read(self):
        with self.assertRaises(wake.WakeRefused) as caught:
            wake.WarmWindow(-1)
        self.assertIn("warm window cannot be negative", str(caught.exception))

    def test_a_window_that_is_not_a_number_is_refused_rather_than_read(self):
        for value in ("5", True, [5]):
            with self.subTest(value=value):
                with self.assertRaises(wake.WakeRefused) as caught:
                    wake.WarmWindow(value)
                self.assertIn("warm_minutes must be a number", str(caught.exception))


class WarmStopTests(unittest.TestCase):
    """WR-9: the declared window at the real wake/stop seam."""

    def setUp(self):
        self.temporary = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temporary, True)
        self.checkpoints = make_checkpoint(Path(self.temporary) / "checkpoints")
        self.clock = 1000.0
        self.driver = FakeDriver({"op-1": {
            "operation_id": "op-1",
            "resource_id": "otto-ec2/i-0123456789abcdef0/job/command",
            "cluster": "i-0123456789abcdef0", "generation": 1, "state": "running"}})
        self.ack = wake.acknowledge_checkpoint(self.checkpoints, attempt_id="att-1",
                                               read_at=self.clock)

    def ownership(self, **overrides):
        values = {"operation_id": "op-1",
                  "resource_id": "otto-ec2/i-0123456789abcdef0/job/command",
                  "instance_id": "i-0123456789abcdef0"}
        values.update(overrides)
        return wake.ExclusiveOwnership(**values)

    def declaring(self, warm_minutes=None):
        """A real workspace declaration, loaded by the one loader in otto/config.py."""

        self.root = Path(self.temporary) / "workspace"
        self.root.mkdir(exist_ok=True)
        declared = ("" if warm_minutes is None
                    else f"\n[runtime]\nwarm_minutes = {warm_minutes}\n")
        (self.root / "otto.toml").write_text(
            'version = 1\n\n[workspace]\nname = "sample"\nskill_namespace = "sample-"\n'
            + declared, encoding="utf-8")
        return load_workspace(self.root)

    def boot(self, warm_minutes):
        """Boot through the real seam, built with the declared window and a clock."""

        self.seam = seam(self.temporary, reader=trigger_reader(),
                         checkpoint_store=self.checkpoints, warm_minutes=warm_minutes,
                         clock=lambda: self.clock)
        return self.seam.boot(request(attempt_id="att-1"), now=self.clock)

    def stop(self, booted, **overrides):
        """The seam's own exit, read at the injected clock."""

        values = {"ack": self.ack, "ownership": self.ownership(), "driver": self.driver}
        values.update(overrides)
        return self.seam.exit(booted, **values)

    def test_a_declared_window_keeps_a_host_warm_inside_it_and_stops_it_after(self):
        workspace = self.declaring(warm_minutes=5)
        self.assertEqual(workspace.runtime.warm_minutes, 5)
        booted = self.boot(workspace.runtime.warm_minutes)

        self.clock += 120.0                    # the host is still inside the window
        kept = self.stop(booted)
        self.assertTrue(kept["kept_warm"])
        self.assertEqual(kept["warm_until"], 1300.0)
        self.assertEqual(self.driver.stops, [])

        self.clock += 60.0                     # 180 s in: still inside it
        self.assertTrue(self.stop(booted)["kept_warm"])
        self.assertEqual(self.driver.stops, [])

        self.clock = 1300.0                    # at its end the existing stop runs
        receipt = self.stop(booted)
        self.assertEqual(receipt["state"], "stopped")
        self.assertEqual(len(self.driver.stops), 1)
        self.assertEqual(self.driver.stops[0]["operation_id"], "op-1")
        self.assertEqual(self.driver.stops[0]["expected_resource_id"],
                         "otto-ec2/i-0123456789abcdef0/job/command")

    def test_a_window_that_has_elapsed_stops_the_host_exactly_once(self):
        booted = self.boot(self.declaring(warm_minutes=5).runtime.warm_minutes)
        self.clock = 1000.0 + 300.001
        receipt = self.stop(booted)
        self.assertEqual(receipt["state"], "stopped")
        self.assertEqual(len(self.driver.stops), 1)

    def test_a_workspace_that_declares_nothing_stops_exactly_as_it_does_today(self):
        workspace = self.declaring()
        self.assertIsNone(workspace.runtime.warm_minutes)
        booted = self.boot(workspace.runtime.warm_minutes)
        receipt = self.stop(booted)            # the clock never moved: the earliest exit
        self.assertEqual(receipt["state"], "stopped")
        self.assertEqual(len(self.driver.stops), 1)
        self.assertNotIn("kept_warm", receipt)

    def test_the_seam_holds_the_window_it_was_built_with(self):
        self.assertEqual(seam(self.temporary, reader=trigger_reader(), warm_minutes=5).warm,
                         wake.WarmWindow(5))
        self.assertEqual(seam(self.temporary, reader=trigger_reader()).warm, wake.WarmWindow())

    def test_the_wake_verb_reads_the_declared_window_from_its_workspace(self):
        self.declaring(warm_minutes=20)
        self.assertEqual(wake.declared_warm_window(self.root), wake.WarmWindow(20))
        # A directory that declares no workspace is no declaration at all.
        self.assertEqual(wake.declared_warm_window(Path(self.temporary)), wake.WarmWindow())

    def test_a_superseded_lease_still_refuses_inside_a_declared_window(self):
        booted = self.boot(self.declaring(warm_minutes=30).runtime.warm_minutes)
        self.clock += 60.0
        self.seam.release(booted, now=self.clock)
        successor = self.seam.leases.acquire(
            role="manager", session="sess-2", account="acct-1", wake_id="wake-2",
            now=self.clock, ttl_seconds=600.0)
        self.assertEqual(successor.generation, 2)
        with self.assertRaises(wake.WakeRefused) as caught:
            self.stop(booted)
        self.assertIn("superseded", str(caught.exception))
        self.assertEqual(self.driver.stops, [])

    def test_an_expired_lease_still_refuses_inside_a_declared_window(self):
        booted = self.boot(self.declaring(warm_minutes=30).runtime.warm_minutes)
        self.clock = 1000.0 + wake.DEFAULT_TTL_SECONDS
        with self.assertRaises(wake.WakeRefused) as caught:
            self.stop(booted)
        self.assertIn("expired holder never acts", str(caught.exception))
        self.assertEqual(self.driver.stops, [])

    def test_a_missing_acknowledgement_still_refuses_inside_a_declared_window(self):
        booted = self.boot(self.declaring(warm_minutes=30).runtime.warm_minutes)
        self.clock += 60.0
        with self.assertRaises(wake.WakeRefused) as caught:
            self.stop(booted, ack=None)
        self.assertIn("durable checkpoint acknowledgement", str(caught.exception))
        self.assertEqual(self.driver.stops, [])

    def test_a_shared_reassigned_or_non_exclusive_host_still_refuses_inside_a_window(self):
        booted = self.boot(self.declaring(warm_minutes=30).runtime.warm_minutes)
        self.clock += 60.0
        for ownership, reason in ((self.ownership(shared=True), "shared host"),
                                  (self.ownership(reassigned=True), "reassigned"),
                                  (self.ownership(exclusive=False), "not exclusively owned")):
            with self.subTest(reason=reason):
                with self.assertRaises(wake.WakeRefused) as caught:
                    self.stop(booted, ownership=ownership)
                self.assertIn(reason, str(caught.exception))
        self.assertEqual(self.driver.stops, [])


class HookTests(unittest.TestCase):
    def context(self):
        return wake.HookContext(role="manager", session="sess-1", account="acct-1",
                                generation=1, wake_id="wake-1", comment_id=COMMENT_ID,
                                attempt_id="att-1")

    def test_the_five_fleet_operations_contracts_are_declared_with_their_owners(self):
        self.assertEqual(sorted(wake.FLEET_HOOKS), ["RT-2", "RT-3", "RT-4", "SR-3", "SR-4"])
        self.assertEqual(wake.FLEET_HOOKS["SR-3"], "otto/hosts/worker_recovery.py")
        self.assertEqual(wake.FLEET_HOOKS["SR-4"], "otto/hosts/issue_handoff.py")
        self.assertEqual(wake.FLEET_HOOKS["RT-2"], "otto/hosts/worker_inventory.py")
        self.assertEqual(wake.FLEET_HOOKS["RT-3"], "otto/hosts/worker_drain.py")
        self.assertEqual(wake.FLEET_HOOKS["RT-4"], "otto/hosts/worker_retirement.py")

    def test_none_is_implemented_here_and_asking_for_one_refuses(self):
        hooks = wake.DeclaredHooks()
        self.assertEqual(hooks.names(), ("SR-3", "SR-4", "RT-2", "RT-3", "RT-4"))
        self.assertEqual(hooks.declared(), ())
        for name in hooks.names():
            with self.subTest(hook=name):
                with self.assertRaises(wake.WakeRefused) as caught:
                    hooks.call(name, self.context())
                self.assertIn("has no implementation here", str(caught.exception))

    def test_an_unknown_hook_name_refuses(self):
        with self.assertRaises(wake.WakeRefused) as caught:
            wake.DeclaredHooks().call("SR-9", self.context())
        self.assertIn("not a declared fleet-operations hook", str(caught.exception))

    def test_a_plugged_hook_is_called_with_the_wakes_identity(self):
        seen = []

        def rt3(context):
            seen.append(context.to_dict())
            return {"drained": True}

        with tempfile.TemporaryDirectory() as temporary:
            booted = seam(temporary, reader=trigger_reader(),
                          hooks=wake.DeclaredHooks(rt3=rt3)).boot(
                request(attempt_id="att-1"), now=1000.0)
            self.assertEqual(booted.hooks, ("RT-3",))
            self.assertEqual(booted.hook_results["RT-3"], {"drained": True})
            self.assertEqual(seen[0]["comment_id"], COMMENT_ID)
            self.assertEqual(seen[0]["generation"], 1)

    def test_a_hook_that_raises_stops_the_boot(self):
        def broken(context):
            raise RuntimeError("the drain contract refused")

        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(RuntimeError):
                seam(temporary, reader=trigger_reader(),
                     hooks=wake.DeclaredHooks(rt3=broken)).boot(request(), now=1000.0)

    def test_a_hook_that_returns_a_non_mapping_refuses(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                seam(temporary, reader=trigger_reader(),
                     hooks=wake.DeclaredHooks(rt3=lambda context: "drained")).boot(
                    request(), now=1000.0)
            self.assertIn("not a mapping", str(caught.exception))

    def test_the_seam_imports_none_of_the_fleet_operations_modules(self):
        source = (ROOT / "otto" / "wake.py").read_text(encoding="utf-8")
        imports = [line.strip() for line in source.splitlines()
                   if line.startswith(("import ", "from "))]
        self.assertEqual([line for line in imports if "hosts" in line],
                         ["from .hosts import worker_checkpoint, worker_health"])
        for name in LEASE_IMPORTS:
            with self.subTest(module=name):
                self.assertEqual([line for line in imports if name in line], [])


class CommandTests(unittest.TestCase):
    def test_the_verb_is_registered_and_refuses_without_a_trusted_sender(self):
        from otto import cli

        parser = cli._parser()
        args = parser.parse_args([
            "wake-role", "--role", "manager", "--session", "sess-1", "--account", "acct-1",
            "--repo", REPO, "--comment-id", str(COMMENT_ID),
            "--lease-store", "/tmp/wake-lease.json"])
        self.assertEqual(args.command, "wake-role")
        self.assertEqual(args.comment_id, COMMENT_ID)
        self.assertEqual(args.ttl_seconds, wake.DEFAULT_TTL_SECONDS)
        self.assertFalse(args.exit)
        self.assertEqual(cli.main([
            "wake-role", "--role", "manager", "--session", "sess-1", "--account", "acct-1",
            "--repo", REPO, "--comment-id", str(COMMENT_ID),
            "--lease-store", "/tmp/wake-lease.json", "--json"]), wake.EXIT_REFUSED)

    def test_a_cold_boot_through_the_verb_writes_the_boot_record(self):
        from otto import cli, shared_reads

        reader = trigger_reader()
        original = shared_reads.shared_board_reader
        shared_reads.shared_board_reader = lambda *a, **k: reader
        try:
            with tempfile.TemporaryDirectory() as temporary:
                status = cli.main([
                    "wake-role", "--role", "manager", "--session", "sess-1",
                    "--account", "acct-1", "--repo", REPO, "--comment-id", str(COMMENT_ID),
                    "--lease-store", str(Path(temporary) / "lease.json"),
                    "--trusted-sender", "otto-lead",
                    "--state-dir", str(Path(temporary) / "state"),
                    "--at", "1000", "--json"])
                record = json.loads((Path(temporary) / "state" / "boot.json").read_text(
                    encoding="utf-8"))
        finally:
            shared_reads.shared_board_reader = original
        self.assertEqual(status, wake.EXIT_OK)
        self.assertEqual(record["schema"], wake.SCHEMA)
        self.assertEqual(record["request"]["comment_id"], COMMENT_ID)
        self.assertEqual(record["wake"]["lease"]["generation"], 1)
        self.assertEqual(record["wake"]["brief"]["trigger"]["comment_id"], COMMENT_ID)
        self.assertEqual(reader.reads, [f"/repos/{REPO}/issues/comments/{COMMENT_ID}"])

    def test_an_untrusted_sender_through_the_verb_writes_no_state_record(self):
        from otto import cli, shared_reads

        original = shared_reads.shared_board_reader
        shared_reads.shared_board_reader = lambda *a, **k: trigger_reader(author="stranger")
        try:
            with tempfile.TemporaryDirectory() as temporary:
                status = cli.main([
                    "wake-role", "--role", "manager", "--session", "sess-1",
                    "--account", "acct-1", "--repo", REPO, "--comment-id", str(COMMENT_ID),
                    "--lease-store", str(Path(temporary) / "lease.json"),
                    "--trusted-sender", "otto-lead",
                    "--state-dir", str(Path(temporary) / "state")])
                self.assertFalse((Path(temporary) / "state" / "boot.json").exists())
        finally:
            shared_reads.shared_board_reader = original
        self.assertEqual(status, wake.EXIT_REFUSED)

    def test_the_three_exit_statuses_are_the_verbs_contract(self):
        from otto import cli

        args = cli._parser().parse_args([
            "wake-role", "--role", "manager", "--session", "sess-1", "--account", "acct-1",
            "--repo", REPO, "--comment-id", str(COMMENT_ID),
            "--lease-store", "/tmp/wake-lease.json", "--trusted-sender", "otto-lead"])

        def refuse(_args):
            raise wake.WakeRefused("nothing was done")

        def unresolved(_args):
            raise wake.WakeUnresolved("the stop was requested but not read back")

        def accept(_args):
            return wake.EXIT_OK

        original = wake._boot
        try:
            for handler, expected in ((accept, 0), (refuse, 1), (unresolved, 3)):
                with self.subTest(expected=expected):
                    wake._boot = handler
                    self.assertEqual(wake.run_wake_command(args), expected)
        finally:
            wake._boot = original
        self.assertEqual((wake.EXIT_OK, wake.EXIT_REFUSED, wake.EXIT_UNKNOWN), (0, 1, 3))

    def test_the_driver_loader_names_the_deploy_tree_it_could_not_find(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(wake.WakeRefused) as caught:
                wake.load_ec2_task_driver(deploy_root=temporary, ledger="l.json",
                                          cluster="i-0123456789abcdef0")
            self.assertIn("#502 task driver", str(caught.exception))

    def test_the_deploy_tree_is_imported_only_when_the_stop_path_asks_for_it(self):
        source = (ROOT / "otto" / "wake.py").read_text(encoding="utf-8")
        self.assertNotIn("from driver import", source.split("def load_ec2_task_driver")[0])


# --------------------------------------------------------------------------- #
# WR-6: a board message launches a fresh session (headless reachability)
# --------------------------------------------------------------------------- #

MAILBOX = "runtime-and-allocation-orchestrator"
BOARD = f"{REPO}#590"
RUN = "otto-organisations-2026-12"
BINDING = "lane:runtime-and-allocation/orchestrator"


def route_row(**overrides):
    row = {"role": "orchestrator", "run": RUN, "binding_id": BINDING, "generation": 1,
           "session": MAILBOX, "board": BOARD, "trusted": ["otto-lead"]}
    row.update(overrides)
    return row


def board_message(message_id="req-1", *, message_type="REQUEST", run=RUN,
                  to_role="orchestrator", to_session=MAILBOX,
                  body="@line: request\n@interrupt: interrupt\nwork the next card"):
    return boards.format_message(boards.BoardMessage(
        run=run, message_id=message_id, from_role="otto-lead", to_role=to_role,
        message_type=message_type, reply_to=None, body=body,
        from_session="otto-lead-mailbox", to_session=to_session))


class BoardReader:
    """The conditional reader ``watch_board`` drives: one issue, its comments."""

    def __init__(self, comments):
        self.comments = list(comments)
        self.stats = {"requests": 0, "cache_hits": 0, "cache_misses": 0}

    def get_issue(self, repository, number):
        return {"comments": len(self.comments), "body": ""}

    def get_comments_page(self, repository, number, page):
        if page != 1:
            return []
        return [
            {"id": index, "body": entry["body"],
             "user": {"login": entry["author"]},
             "html_url": f"https://github.com/{repository}/issues/{number}"
                         f"#issuecomment-{index}",
             "created_at": "2026-12-20T00:00:00Z",
             "updated_at": "2026-12-20T00:00:00Z"}
            for index, entry in enumerate(self.comments, start=1)]


class FakeJobs:
    """An injected observation of the fleet: one running job id, one state."""

    def __init__(self, running=None, default_state=wake.JOB_ABSENT):
        self.running = running
        self.default_state = default_state
        self.asked = []

    def running_job(self, route):
        return self.running

    def job_state(self, job_id):
        self.asked.append(job_id)
        return self.default_state


class FakeBackend:
    """The ``AwsEc2Backend`` seam: its own job id, and a recorded submission."""

    def __init__(self, outcome=None):
        self.real = launch_runtime.AwsEc2Backend({"instance_id": "i-0123456789abcdef0"})
        self.outcome = outcome
        self.submitted = []

    def job_id(self, request):
        return self.real.job_id(request)

    def deliver(self, request):
        self.submitted.append(request)
        if self.outcome is not None:
            return self.outcome
        return launch_runtime.DeliveryOutcome(
            "aws-ec2", "delivered", detail="brief submitted as one bounded fleet job",
            identity={"job_id": self.job_id(request)})


def brief_renderer(brief="role orchestrator\n\nwork the next card\n", **overrides):
    def render(request):
        result = {"ok": True, "brief": brief, "model": "test-model",
                  "brief_sha256": "0" * 64, "reasons": [], "layers": {"role": "orchestrator"}}
        result.update(overrides)
        return result
    return render


def adapter(temporary, *, jobs=None, backend=None, routes=None, row=None, render=None,
            state_dir=None):
    return wake.LaunchOnWake(
        route=wake.WakeRoute.from_route(row if row is not None else route_row()),
        workspace=temporary, renderer=render or brief_renderer(),
        jobs=FakeJobs() if jobs is None else jobs,
        backend=backend or FakeBackend(), routes=routes,
        state_dir=state_dir if state_dir is not None else Path(temporary) / "launch")


def comment(comment_id=7, *, logical_id="req-1", digest="d" * 64,
            body="@line: request\n@interrupt: interrupt\nwork the next card"):
    message = boards.parse_message(board_message(message_id=logical_id, body=body))
    return boards.ClassifiedComment(comment_id, 590, "otto-lead", None, boards.ACTIONABLE,
                                    "REQUEST addressed to this recipient", digest, body,
                                    message)


LANE_BRIEF = '''# Runtime and allocation

**State:** running - launched 20 December 2026

```otto-schedule
role = "orchestrator"
run = "otto-organisations-2026-12"
binding_id = "lane:runtime-and-allocation/orchestrator"
generation = 1
session = "runtime-and-allocation-orchestrator"
timezone = "UTC"
due_minutes = [0]
scope = "lane"
resource_policy = "standard"
board = "banodoco/otto#590"
trusted = ["otto-lead"]
```
'''


class WakeRouteTests(unittest.TestCase):
    def test_a_route_names_a_mailbox_label_and_never_an_instance_id(self):
        with self.assertRaises(wake.WakeRefused) as caught:
            wake.WakeRoute.from_route(route_row(session="i-0a04cbb936d0732fe"))
        self.assertIn("mailbox label", str(caught.exception))
        parsed = wake.WakeRoute.from_route(route_row())
        self.assertEqual(parsed.session, MAILBOX)
        self.assertEqual(parsed.identity, (BINDING, 1, MAILBOX))
        self.assertNotIn("i-0", json.dumps(parsed.to_dict()))

    def test_a_real_derive_routes_row_is_a_valid_route(self):
        routes = schedules.derive_routes([("dev/releases/brief.md", LANE_BRIEF)],
                                         default_check_in="3h")
        self.assertEqual(len(routes["routes"]), 1)
        parsed = wake.WakeRoute.from_route(routes["routes"][0])
        self.assertEqual(parsed.identity, (BINDING, 1, MAILBOX))
        self.assertEqual((parsed.repository, parsed.issue), (REPO, 590))
        self.assertEqual(parsed.trusted, ("otto-lead",))
        self.assertTrue(parsed.wake)
        # A projection round-trips: the adapter reads nothing the row does not carry.
        self.assertEqual(wake.WakeRoute.from_route(parsed.to_dict()), parsed)
        # The row came from a brief, so its eligibility lives in Git and must be
        # re-read; the provenance survives a round-trip.
        self.assertTrue(parsed.scheduled)
        self.assertTrue(wake.WakeRoute.from_route(parsed.to_dict()).scheduled)
        self.assertFalse(wake.WakeRoute.from_route(route_row()).scheduled)

    def test_a_brief_declaring_a_host_still_yields_an_accepted_route(self):
        # `host` is a declared schedule fact (the same-host refusal reads it), so
        # a brief that declares one must not produce a row the adapter refuses.
        brief = LANE_BRIEF.replace('resource_policy = "standard"',
                                   'resource_policy = "standard"\nhost = "i-host-1"')
        routes = schedules.derive_routes([("dev/releases/brief.md", brief)],
                                         default_check_in="3h")
        self.assertEqual(len(routes["routes"]), 1)
        self.assertEqual(routes["routes"][0]["host"], "i-host-1")
        parsed = wake.WakeRoute.from_route(routes["routes"][0])
        self.assertEqual(parsed.identity, (BINDING, 1, MAILBOX))

    def test_a_route_may_list_instance_ids_as_session_aliases_and_nothing_else(self):
        alias = "i-0a04cbb936d0732fe"
        parsed = wake.WakeRoute.from_route(route_row(session_aliases=[alias]))
        self.assertEqual(parsed.session_aliases, (alias,))
        self.assertEqual(parsed.addresses, (MAILBOX, alias))
        # An alias addresses the mailbox; it is never the route's identity.
        self.assertEqual(parsed.identity, (BINDING, 1, MAILBOX))
        self.assertEqual(wake.WakeRoute.from_route(parsed.to_dict()), parsed)
        self.assertNotIn("session_aliases", wake.WakeRoute.from_route(route_row()).to_dict())
        for bad in ("lead-seat", "i-123", alias, [alias, alias], [""], [None], [5]):
            with self.subTest(bad=bad):
                with self.assertRaises(wake.WakeRefused):
                    wake.WakeRoute.from_route(route_row(session_aliases=bad))

    def test_a_route_refuses_a_field_the_adapter_does_not_read(self):
        for field in ("instance_id", "native_id", "secret_id"):
            with self.subTest(field=field):
                with self.assertRaises(wake.WakeRefused) as caught:
                    wake.WakeRoute.from_route(route_row(**{field: "i-0123456789abcdef0"}))
                self.assertIn("no field this adapter reads", str(caught.exception))

    def test_a_route_missing_a_field_refuses_rather_than_defaulting(self):
        for missing in ("role", "run", "binding_id", "generation", "session", "board"):
            with self.subTest(missing=missing):
                row = route_row()
                row.pop(missing)
                with self.assertRaises(wake.WakeRefused) as caught:
                    wake.WakeRoute.from_route(row)
                self.assertIn(missing, str(caught.exception))

    def test_a_wake_eligible_route_needs_a_trusted_author(self):
        with self.assertRaises(wake.WakeRefused) as caught:
            wake.WakeRoute.from_route(route_row(trusted=[]))
        self.assertIn("allowlist is not a permit", str(caught.exception))
        self.assertFalse(wake.WakeRoute.from_route(route_row(trusted=[], wake=False)).wake)

    def test_a_manual_wake_owner_is_accepted_and_never_derives_a_wake(self):
        parsed = wake.WakeRoute.from_route(route_row(wake_owner="manual", wake=False))
        self.assertEqual(parsed.wake_owner, "manual")
        self.assertFalse(parsed.wake)

    def test_a_manual_wake_owner_refuses_a_derived_automatic_wake(self):
        # A manual owner is a human's act; the contradiction fails closed.
        with self.assertRaises(wake.WakeRefused) as caught:
            wake.WakeRoute.from_route(route_row(wake_owner="manual"))
        self.assertIn("manual", str(caught.exception))

    def test_a_route_board_must_be_one_owner_repo_issue(self):
        for board in ("", "banodoco/otto", "banodoco/otto#0", "otto#590"):
            with self.subTest(board=board):
                with self.assertRaises(wake.WakeRefused):
                    wake.WakeRoute.from_route(route_row(board=board))
        parsed = wake.WakeRoute.from_route(route_row())
        self.assertEqual((parsed.repository, parsed.issue), (REPO, 590))


class LaunchOnWakeTests(unittest.TestCase):
    def test_one_trusted_request_mints_one_appointment_and_one_job_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = adapter(temporary, backend=backend)
            outcome = adapter_.deliver_one(comment())
            self.assertEqual(outcome.status, "woken")
            self.assertEqual(len(backend.submitted), 1)
            appointment_id = adapter_.appointment_id("req-1", "d" * 64)
            self.assertTrue(outcome.receipt)
            self.assertEqual(outcome.receipt, adapter_.job_id("req-1", "d" * 64))
            stored = launch_runtime.AppointmentStore(Path(temporary) / "launch").get(
                appointment_id)
            self.assertIsNotNone(stored)
            self.assertEqual(stored.role, "orchestrator")
            self.assertEqual(stored.target, BINDING)
            # The job id is the backend's own derivation from that appointment.
            request = launch_runtime.LaunchRequest(
                appointment=stored, text="", brief="", workspace_root=temporary)
            self.assertEqual(outcome.receipt, backend.real.job_id(request))

    def test_the_appointment_is_derived_from_the_message_and_not_from_a_clock(self):
        with tempfile.TemporaryDirectory() as temporary:
            adapter_ = adapter(temporary)
            self.assertEqual(adapter_.appointment_id("req-1", "d" * 64),
                             adapter_.appointment_id("req-1", "d" * 64))
            self.assertNotEqual(adapter_.appointment_id("req-1", "d" * 64),
                                adapter_.appointment_id("req-2", "d" * 64))
            self.assertNotEqual(adapter_.appointment_id("req-1", "d" * 64),
                                adapter_.appointment_id("req-1", "e" * 64))

    def test_a_replay_returns_the_same_id_and_launches_nothing_again(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            jobs = FakeJobs(default_state=wake.JOB_RUNNING)
            adapter_ = adapter(temporary, backend=backend, jobs=jobs)
            first = adapter_.deliver_one(comment())
            second = adapter_.deliver_one(comment())
            self.assertEqual(first.receipt, second.receipt)
            self.assertEqual(first.status, second.status)
            self.assertEqual(len(backend.submitted), 1)

    def test_a_post_with_no_witness_is_delivered_without_a_wake(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = adapter(temporary, backend=backend)
            outcome = adapter_.deliver_one(comment(body="work the next card"))
            self.assertEqual(outcome.status, "queued")
            self.assertIn("persisted queue", outcome.reason)
            self.assertEqual(backend.submitted, [])

    def test_a_queued_witness_never_wakes_even_on_an_interrupt_type(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = adapter(temporary, backend=backend)
            outcome = adapter_.deliver_one(comment(
                body="@line: status-line\n@interrupt: queue\nwork the next card"))
            self.assertEqual(outcome.status, "queued")
            self.assertIn("status-line", outcome.reason)
            self.assertEqual(backend.submitted, [])

    def test_two_disagreeing_lines_to_one_recipient_wake_once_and_never_falsely(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = adapter(temporary, backend=backend)
            allowed = comment(1, logical_id="req-allowed",
                              body="@line: lead\n@interrupt: interrupt\nwork the next card")
            excluded = comment(2, logical_id="req-excluded",
                               body="@line: status-line\n@interrupt: queue\nwork the next card")
            first = adapter_.deliver_one(allowed)
            second = adapter_.deliver_one(excluded)
            self.assertEqual(first.status, "woken")
            self.assertEqual(second.status, "queued")
            # Exactly one wake across the two disagreeing lines; the queued line
            # is delivered without a wake and never falsely boots a second holder.
            self.assertEqual(len(backend.submitted), 1)

    def test_a_message_during_a_running_job_is_queued_on_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = adapter(temporary, backend=backend, jobs=FakeJobs(running="job-77"))
            outcome = adapter_.deliver_one(comment())
            self.assertEqual((outcome.status, outcome.receipt), ("queued", "job-77"))
            self.assertEqual(backend.submitted, [])

    def test_an_unknown_job_state_blocks_and_names_the_next_mover(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = adapter(temporary, backend=backend,
                               jobs=FakeJobs(running=wake.JOB_UNKNOWN))
            outcome = adapter_.deliver_one(comment())
            self.assertEqual(outcome.status, "unknown")
            self.assertIn(wake.NEXT_MOVER, outcome.reason)
            self.assertEqual(backend.submitted, [])

    def test_the_default_with_no_fleet_observation_refuses_to_start_a_holder(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = wake.LaunchOnWake(
                route=wake.WakeRoute.from_route(route_row()),
                workspace=temporary, renderer=brief_renderer(), jobs=None,
                backend=backend, state_dir=Path(temporary) / "launch")
            outcome = adapter_.deliver_one(comment())
            self.assertEqual(outcome.status, "unknown")
            self.assertEqual(backend.submitted, [])
            self.assertEqual(wake.UnobservedJobs().running_job(adapter_.route),
                             wake.JOB_UNKNOWN)

    def test_a_route_paused_mid_batch_launches_nothing(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            stopped = adapter(temporary, backend=backend,
                              routes=lambda: {"version": 1, "routes": []})
            outcome = stopped.deliver_one(comment())
            self.assertEqual(outcome.status, "refused")
            self.assertIn("not wake-eligible", outcome.reason)
            self.assertEqual(backend.submitted, [])
            dormant = adapter(temporary, backend=FakeBackend(),
                              row=route_row(wake=False))
            self.assertEqual(dormant.deliver_one(comment()).status, "refused")

    def test_an_unreadable_renderer_stops_the_launch(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = adapter(temporary, backend=backend,
                               render=brief_renderer(ok=False, reasons=["no lane brief"]))
            with self.assertRaises(wake.WakeRefused) as caught:
                adapter_.deliver_one(comment())
            self.assertIn("no lane brief", str(caught.exception))
            self.assertEqual(backend.submitted, [])

    def test_a_refused_submission_is_retryable_and_keeps_its_appointment(self):
        with tempfile.TemporaryDirectory() as temporary:
            refused = launch_runtime.DeliveryOutcome("aws-ec2", "refused",
                                                     detail="no instance")
            backend = FakeBackend(outcome=refused)
            adapter_ = adapter(temporary, backend=backend)
            outcome = adapter_.deliver_one(comment())
            self.assertEqual(outcome.status, "refused")
            self.assertIn("no instance", outcome.reason)
            self.assertIsNotNone(
                launch_runtime.AppointmentStore(Path(temporary) / "launch").get(
                    adapter_.appointment_id("req-1", "d" * 64)))

    def test_an_uncertain_submission_is_unknown_not_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            adapter_ = adapter(temporary, backend=FakeBackend(
                outcome=launch_runtime.DeliveryOutcome("aws-ec2",
                                                       launch_runtime.UNCERTAIN_AFTER_START,
                                                       detail="driver timed out")))
            self.assertEqual(adapter_.deliver_one(comment()).status, "unknown")

    def test_reconcile_settles_by_the_deterministic_job_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            entry = SimpleNamespace(logical_id="req-1", digest="d" * 64)
            job_id = adapter(temporary).job_id("req-1", "d" * 64)
            running = adapter(temporary, jobs=FakeJobs(default_state=wake.JOB_RUNNING))
            self.assertEqual(running.reconcile(entry),
                             boards.DeliveryOutcome("queued", receipt=job_id))
            unknown = adapter(temporary, jobs=FakeJobs(default_state=wake.JOB_UNKNOWN))
            refusal = unknown.reconcile(entry)
            self.assertEqual(refusal.status, "unknown")
            self.assertIn(wake.NEXT_MOVER, refusal.reason)
            absent = adapter(temporary)
            unlaunched = absent.reconcile(entry)
            self.assertEqual(unlaunched.status, "refused")

    def test_reconcile_only_settles_a_redeemed_appointment(self):
        # Minting is persisted before render/submit, so "appointment on disk,
        # job absent" is also what a crash or a non-landed submit leaves. Only a
        # *redeemed* appointment is evidence a holder took custody; anything
        # else refuses so the next poll retries rather than losing the message.
        with tempfile.TemporaryDirectory() as temporary:
            entry = SimpleNamespace(logical_id="req-1", digest="d" * 64)
            adapter_ = adapter(temporary)
            job_id = adapter_.job_id("req-1", "d" * 64)
            self.assertEqual(adapter_.deliver_one(comment()).status, "woken")
            store = launch_runtime.AppointmentStore(Path(temporary) / "launch")
            pending = store.get(adapter_.appointment_id("req-1", "d" * 64))
            self.assertEqual(pending.state, launch_runtime.STATE_PENDING)
            minted = adapter_.reconcile(entry)
            self.assertEqual(minted.status, "refused")
            self.assertIn("never", minted.reason)
            store.put(replace(pending, state=launch_runtime.STATE_REDEEMED,
                              redeemed_at="2026-12-20T00:00:00Z"))
            self.assertEqual(adapter_.reconcile(entry),
                             boards.DeliveryOutcome("woken", receipt=job_id))

    def test_a_scheduled_route_needs_a_projection_to_confirm_eligibility(self):
        # A route projected from a brief's otto-schedule block has its canonical
        # `**State:**` in Git, which can flip after the adapter is built. With no
        # projection injected that state is unknowable, so the launch fails
        # closed; injecting the projection restores the launch.
        with tempfile.TemporaryDirectory() as temporary:
            routes = schedules.derive_routes([("dev/releases/brief.md", LANE_BRIEF)],
                                             default_check_in="3h")
            row = routes["routes"][0]
            backend = FakeBackend()
            unpinned = wake.LaunchOnWake(
                route=wake.WakeRoute.from_route(row), workspace=temporary,
                renderer=brief_renderer(), jobs=FakeJobs(), backend=backend,
                state_dir=Path(temporary) / "launch")
            refused = unpinned.deliver_one(comment())
            self.assertEqual(refused.status, "refused")
            self.assertIn("canonical-state projection", refused.reason)
            self.assertEqual(backend.submitted, [])
            pinned = wake.LaunchOnWake(
                route=wake.WakeRoute.from_route(row), workspace=temporary,
                renderer=brief_renderer(), jobs=FakeJobs(), backend=backend,
                routes=lambda: routes, state_dir=Path(temporary) / "launch")
            self.assertEqual(pinned.deliver_one(comment()).status, "woken")
            self.assertEqual(len(backend.submitted), 1)


class LaunchOnWakeWatchTests(unittest.TestCase):
    """The watcher itself: one poll, bound to the mailbox label."""

    def test_the_watcher_delivers_one_trusted_request_and_nothing_else(self):
        comments = [
            {"author": "otto-lead", "body": board_message(message_id="status-1",
                                                          message_type="STATUS")},
            {"author": "outsider", "body": board_message(message_id="req-untrusted")},
            {"author": "otto-lead", "body": board_message(message_id="req-wrong-run",
                                                          run="another-run")},
            {"author": "otto-lead", "body": board_message(message_id="req-other-role",
                                                          to_role="manager")},
            {"author": "otto-lead", "body": board_message(
                message_id="req-other-mailbox", to_session="another-mailbox")},
            {"author": "otto-lead", "body": board_message(message_id="req-1")},
        ]
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = adapter(temporary, backend=backend)
            state_path = Path(temporary) / "board.json"
            result = adapter_.watch(BoardReader(comments), state_path)
            self.assertEqual([c.logical_id for c in result.batch], ["req-1"])
            self.assertEqual(len(backend.submitted), 1)
            self.assertEqual(result.state.recipient_session, MAILBOX)
            self.assertEqual(result.state.recipient_role, "orchestrator")
            self.assertEqual(result.state.repository, REPO)

    def test_a_second_poll_of_the_same_request_launches_nothing(self):
        comments = [{"author": "otto-lead", "body": board_message(message_id="req-1")}]
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = adapter(temporary, backend=backend)
            state_path = Path(temporary) / "board.json"
            first = adapter_.watch(BoardReader(comments), state_path)
            second = adapter_.watch(BoardReader(comments), state_path)
            self.assertEqual(len(backend.submitted), 1)
            self.assertEqual([e.state for e in second.state.journal], ["woken"])
            self.assertEqual([e.receipt for e in second.state.journal],
                             [first.state.journal[0].receipt])

    def test_the_watcher_honours_the_captured_watermark(self):
        comments = [{"author": "otto-lead", "body": board_message(message_id="req-1")}]
        with tempfile.TemporaryDirectory() as temporary:
            backend = FakeBackend()
            adapter_ = adapter(temporary, backend=backend)
            state_path = Path(temporary) / "board.json"
            result = adapter_.watch(BoardReader(comments), state_path, capture=True)
            self.assertEqual(backend.submitted, [])
            self.assertEqual(result.state.frontier_comment_id, 1)

    def test_a_delivery_state_bound_to_another_mailbox_is_refused(self):
        comments = [{"author": "otto-lead", "body": board_message(message_id="req-1")}]
        with tempfile.TemporaryDirectory() as temporary:
            state_path = Path(temporary) / "board.json"
            adapter(temporary).watch(BoardReader(comments), state_path)
            other = adapter(temporary, row=route_row(session="another-mailbox"))
            with self.assertRaises(boards.BoardReadError):
                other.watch(BoardReader(comments), state_path)

if __name__ == "__main__":
    unittest.main()
