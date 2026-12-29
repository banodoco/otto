"""Focused tests for the pure ownership, adapter, Facts and due core (PK-11a).

Covers the closed per-pass state machine, the one due matrix (``select``,
``update``, ``base``, ``fact``, ``binding``, ``remove``, ``drift``,
``missing-history``), the lossless ownership map, the per-format target
adapters, the byte-checked Facts block, the canonical spelling of a shard's
unprefixed ``facts``/``chunk`` inputs (PK-15-F1) and the module's purity.
"""
from __future__ import annotations

import ast
import contextlib
import shutil
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otto import adaptations as A

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE = REPO_ROOT / "otto" / "adaptations.py"


class StateMachineTests(unittest.TestCase):
    def test_the_state_and_event_vocabularies_are_closed_and_total(self):
        self.assertEqual(set(A.STATES),
                         {"selected", "applied", "declined", "superseded", "retiring"})
        self.assertEqual(set(A.EVENTS),
                         {"apply", "decline", "reopen", "supersede", "retire", "release"})
        for (state, event), target in A.TRANSITIONS.items():
            self.assertIn(state, A.STATES)
            self.assertIn(event, A.EVENTS)
            self.assertIn(target, A.STATES)

    def test_a_decline_and_a_zero_edit_result_are_both_representable(self):
        self.assertEqual(A.advance("selected", "decline"), "declined")
        # A zero-edit result re-applies cleanly: applied --apply--> applied.
        self.assertEqual(A.advance("applied", "apply"), "applied")

    def test_a_reopened_pass_returns_to_selected(self):
        self.assertEqual(A.advance("applied", "reopen"), "selected")
        self.assertEqual(A.advance("declined", "reopen"), "selected")

    def test_retirement_is_core_owned_and_releases_to_superseded(self):
        for state in ("selected", "applied", "declined"):
            self.assertEqual(A.advance(state, "retire"), "retiring")
        self.assertEqual(A.advance("retiring", "release"), "superseded")

    def test_an_illegal_transition_is_refused_rather_than_ignored(self):
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.advance("superseded", "apply")
        self.assertEqual(caught.exception.code, "illegal-transition")
        self.assertIn("closed machine", str(caught.exception))

    def test_an_unknown_state_or_event_is_refused_by_name(self):
        with self.assertRaises(A.AdaptationRefused) as bad_state:
            A.advance("nonsense", "apply")
        self.assertEqual(bad_state.exception.code, "pass-state")
        with self.assertRaises(A.AdaptationRefused) as bad_event:
            A.advance("selected", "nonsense")
        self.assertEqual(bad_event.exception.code, "pass-event")


class DueMatrixTests(unittest.TestCase):
    """One due matrix covers every trigger class, deterministically ordered."""

    def test_the_matrix_covers_exactly_the_closed_trigger_set(self):
        self.assertEqual(set(A.TRIGGERS),
                         {"select", "update", "base", "fact", "binding", "remove",
                          "drift", "missing-history"})
        self.assertEqual(set(A.due_matrix()), set(A.TRIGGERS))

    def workspace(self, **kwargs):
        settings = dict(base="software",
                        revisions={"software": "v2", "delivery": "0f3c"},
                        facts={"currency": "eur"},
                        targets={"docs/costs.md": "bbb"},
                        selected=frozenset({"software", "delivery"}))
        settings.update(kwargs)
        return A.Workspace(**settings)

    def test_select_fires_once_for_a_declared_pass_that_never_ran(self):
        due = A.evaluate(A.Pass("delivery", "s1"), self.workspace())
        self.assertEqual(due.triggers, ("select",))
        self.assertTrue(due.due)

    def test_update_fires_when_a_stacked_pack_revision_moved(self):
        pass_ = A.Pass("delivery", "s1", state="applied",
                       inputs=(A.Input("pack:delivery", "aaaa"),))
        self.assertEqual(A.evaluate(pass_, self.workspace()).triggers, ("update",))

    def test_base_fires_when_the_base_revision_moved(self):
        pass_ = A.Pass("software", "s1", state="applied",
                       inputs=(A.Input("base:software", "v1"),))
        self.assertEqual(A.evaluate(pass_, self.workspace()).triggers, ("base",))

    def test_fact_fires_when_a_bound_fact_value_changed(self):
        pass_ = A.Pass("delivery", "s1", state="applied",
                       inputs=(A.Input("fact:currency", "usd"),))
        self.assertEqual(A.evaluate(pass_, self.workspace()).triggers, ("fact",))

    def test_binding_fires_when_a_declared_binding_is_new(self):
        pass_ = A.Pass("delivery", "s1", state="applied")
        workspace = self.workspace(declarations={"cost-drivers": "d1"})
        self.assertEqual(A.evaluate(pass_, workspace).triggers, ("binding",))

    def test_binding_fires_when_a_declaration_changed(self):
        pass_ = A.Pass("delivery", "s1", state="applied",
                       inputs=(A.Input("binding:cost-drivers", "d1"),))
        workspace = self.workspace(declarations={"cost-drivers": "d2"})
        self.assertEqual(A.evaluate(pass_, workspace).triggers, ("binding",))

    def test_remove_retires_a_deselected_packs_passes(self):
        due = A.evaluate(A.Pass("gone", "s1", state="applied"), self.workspace())
        self.assertEqual(due.triggers, ("remove",))
        self.assertEqual(due.state, "retiring")

    def test_drift_fires_when_an_owned_target_moved(self):
        pass_ = A.Pass("delivery", "s1", state="applied",
                       inputs=(A.Input("target:docs/costs.md", "aaa"),))
        self.assertEqual(A.evaluate(pass_, self.workspace()).triggers, ("drift",))

    def test_missing_history_is_a_named_integrity_failure_not_an_empty_diff(self):
        pass_ = A.Pass("delivery", "s1", state="applied",
                       inputs=(A.Input("pack:delivery", "0f3c"),))
        due = A.evaluate(pass_, self.workspace(), history=False)
        self.assertEqual(due.triggers, ("missing-history",))
        self.assertTrue(due.due)

    def test_unchanged_inputs_make_no_work(self):
        pass_ = A.Pass("delivery", "s1", state="applied",
                       inputs=(A.Input("pack:delivery", "0f3c"),
                               A.Input("fact:currency", "eur")))
        due = A.evaluate(pass_, self.workspace())
        self.assertEqual(due.triggers, ())
        self.assertFalse(due.due)
        self.assertEqual(due.state, "applied")

    def test_a_vanished_input_reopens_the_pass(self):
        pass_ = A.Pass("delivery", "s1", state="applied",
                       inputs=(A.Input("fact:gone", "x"),))
        self.assertIn("fact", A.evaluate(pass_, self.workspace()).triggers)

    def test_triggers_are_reported_in_the_frozen_order(self):
        pass_ = A.Pass("software", "s1", state="applied",
                       inputs=(A.Input("pack:software", "old"),))
        ws = self.workspace(revisions={"software": "v2", "delivery": "0f3c"},
                            base="delivery")
        due = A.evaluate(pass_, ws)
        self.assertEqual(due.triggers, ("update",))
        self.assertEqual(tuple(due.triggers),
                         tuple(t for t in A.TRIGGERS if t in due.triggers))


class RecordedFactInputTests(unittest.TestCase):
    """PK-15-F1: a shard records ``facts``/``chunk`` unprefixed, and the due core
    keys a trusted fact as ``fact:<name>``.

    ``otto.pack_cli`` resolves every recorded name through
    :func:`otto.adaptations.canonical_input_name` before it reaches the due core,
    so these prove the resolution cannot hide movement: a changed fact, a changed
    chunk and a vanished input each still re-open the pass.
    """

    def inputs(self):
        return tuple(A.Input(A.canonical_input_name(name), "d" * 64)
                     for name in (A.FACTS_FACT, A.CHUNK_FACT))

    def pass_(self):
        return A.Pass("desloppify", "adopt-desloppify", state="applied",
                      inputs=self.inputs())

    def workspace(self, **facts):
        return A.Workspace(facts=facts, selected=frozenset({"desloppify"}))

    def test_a_bare_name_is_the_fact_class_and_a_classed_name_is_kept(self):
        self.assertEqual(A.canonical_input_name(A.FACTS_FACT), "fact:facts")
        self.assertEqual(A.canonical_input_name(A.CHUNK_FACT), "fact:chunk")
        for name in ("pack:delivery", "base:software", "binding:cost-drivers",
                     "target:docs/costs.md"):
            self.assertEqual(A.canonical_input_name(name), name)

    def test_unchanged_recorded_facts_make_no_work(self):
        due = A.evaluate(self.pass_(), self.workspace(facts="d" * 64, chunk="d" * 64))
        self.assertFalse(due.due)
        self.assertEqual(due.triggers, ())
        self.assertEqual(due.state, "applied")

    def test_a_changed_fact_digest_reopens_the_pass(self):
        due = A.evaluate(self.pass_(), self.workspace(facts="moved", chunk="d" * 64))
        self.assertTrue(due.due)
        self.assertIn("fact", due.triggers)
        self.assertEqual(due.changed, ("fact:facts",))

    def test_a_changed_chunk_digest_reopens_the_pass(self):
        due = A.evaluate(self.pass_(), self.workspace(facts="d" * 64, chunk="moved"))
        self.assertTrue(due.due)
        self.assertIn("fact", due.triggers)
        self.assertEqual(due.changed, ("fact:chunk",))

    def test_a_vanished_recorded_input_reopens_the_pass(self):
        due = A.evaluate(self.pass_(), self.workspace(facts="d" * 64))
        self.assertTrue(due.due)
        self.assertIn("fact", due.triggers)
        self.assertEqual(due.changed, ("fact:chunk",))


class SpanMapTests(unittest.TestCase):
    def key(self, occurrence: str) -> A.OwnershipKey:
        return A.OwnershipKey("cost-accounting", "cost-drivers", "main", "1", occurrence)

    def test_the_ownership_key_is_round_tripped_through_its_string(self):
        key = self.key("2")
        self.assertEqual(str(key), "cost-accounting/cost-drivers/main/1/2")
        self.assertEqual(A.OwnershipKey.parse(str(key)), key)

    def test_a_malformed_ownership_key_is_refused(self):
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.OwnershipKey.parse("too/few")
        self.assertEqual(caught.exception.code, "span-conflict")

    def test_before_and_after_bytes_are_kept_for_a_lossless_replay(self):
        owned = A.OwnedSpan(self.key("1"), "docs/costs.md", 10, 20,
                            before="old bytes", after="new bytes", format="markdown")
        span_map = A.SpanMap([owned])
        self.assertEqual(span_map.get(self.key("1")), owned)
        self.assertEqual(span_map.get(self.key("1")).before, "old bytes")

    def test_two_passes_editing_one_span_differently_are_refused(self):
        span_map = A.SpanMap([A.OwnedSpan(self.key("1"), "docs/costs.md", 0, 10, after="x")])
        with self.assertRaises(A.AdaptationRefused) as caught:
            span_map.add(A.OwnedSpan(self.key("2"), "docs/costs.md", 5, 15, after="y"))
        self.assertEqual(caught.exception.code, "span-conflict")
        self.assertIn("two passes edit one owned span", str(caught.exception))

    def test_an_identical_edit_reconciles_instead_of_conflicting(self):
        span_map = A.SpanMap([A.OwnedSpan(self.key("1"), "docs/costs.md", 0, 10, after="x")])
        span_map.add(A.OwnedSpan(self.key("2"), "docs/costs.md", 5, 15, after="x"))
        self.assertEqual(len(span_map), 2)

    def test_disjoint_spans_never_conflict(self):
        span_map = A.SpanMap([A.OwnedSpan(self.key("1"), "docs/costs.md", 0, 10, after="x")])
        span_map.add(A.OwnedSpan(self.key("2"), "docs/other.md", 0, 10, after="y"))
        span_map.add(A.OwnedSpan(self.key("3"), "docs/costs.md", 10, 20, after="z"))
        self.assertEqual(len(span_map), 3)

    def test_the_same_key_with_different_bytes_is_refused(self):
        span_map = A.SpanMap([A.OwnedSpan(self.key("1"), "docs/costs.md", 0, 10, after="x")])
        with self.assertRaises(A.AdaptationRefused) as caught:
            span_map.add(A.OwnedSpan(self.key("1"), "docs/costs.md", 0, 10, after="y"))
        self.assertEqual(caught.exception.code, "span-conflict")


class AdapterTests(unittest.TestCase):
    def test_an_unknown_format_is_refused_by_name(self):
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.adapter_for("parquet")
        self.assertEqual(caught.exception.code, "adapter")

    def test_the_format_registry_is_closed(self):
        self.assertEqual(set(A.FORMATS), {"markdown", "toml", "text"})
        for fmt in A.FORMATS:
            self.assertEqual(A.adapter_for(fmt).format, fmt)

    def test_the_markdown_adapter_locates_owned_spans_by_its_own_grammar(self):
        text = ("intro\n"
                "<!-- otto:span cost-accounting/cost-drivers/main/1/1 -->\n"
                "owned body\n"
                "<!-- otto:end cost-accounting/cost-drivers/main/1/1 -->\n"
                "outro\n")
        spans = A.adapter_for("markdown").spans(text)
        self.assertEqual([s.body for s in spans], ["owned body\n"])
        self.assertEqual(spans[0].key, "cost-accounting/cost-drivers/main/1/1")

    def test_every_adapter_round_trips_unchanged_bytes_exactly(self):
        text = "keep me\n<!-- otto:span k -->\nold\n<!-- otto:end k -->\ntail\n"
        adapter = A.adapter_for("markdown")
        for span in adapter.spans(text):
            self.assertEqual(adapter.replace(text, span, span.body), text)

    def test_the_markdown_adapter_rewrites_exactly_the_owned_bytes(self):
        text = "keep me\n<!-- otto:span k -->\nold\n<!-- otto:end k -->\ntail\n"
        adapter = A.adapter_for("markdown")
        span = adapter.spans(text)[0]
        rewritten = adapter.replace(text, span, "new\n")
        self.assertEqual(rewritten, text.replace("old\n", "new\n"))
        self.assertTrue(rewritten.startswith("keep me"))
        self.assertTrue(rewritten.endswith("tail\n"))

    def test_an_unclosed_markdown_span_is_refused(self):
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.adapter_for("markdown").spans("<!-- otto:span k -->\nbody\n")
        self.assertEqual(caught.exception.code, "span-conflict")

    def test_the_toml_adapter_uses_a_sidecar_ownership_record(self):
        text = ("tolerance_hours = 3\n\n"
                "[contributes.roles.accountant]\n"
                'description = "reconcile"\n\n'
                "[contributes.roles.auditor]\n"
                'description = "check"\n')
        adapter = A.adapter_for("toml", paths={"k1": "contributes.roles.accountant"})
        spans = adapter.spans(text)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].key, "k1")
        self.assertIn("[contributes.roles.accountant]", spans[0].body)
        self.assertIn("description", spans[0].body)
        self.assertNotIn("auditor", spans[0].body)
        self.assertEqual(adapter.replace(text, spans[0], spans[0].body), text)

    def test_the_plain_text_adapter_owns_the_whole_file(self):
        adapter = A.adapter_for("text")
        spans = adapter.spans("anything\n")
        self.assertEqual(spans, (A.Span("text", 0, 9, "anything\n"),))

    def test_a_span_out_of_range_is_refused(self):
        adapter = A.adapter_for("text")
        with self.assertRaises(A.AdaptationRefused) as caught:
            adapter.replace("short", A.Span("x", 0, 99), "y")
        self.assertEqual(caught.exception.code, "span-conflict")


class UnwindTests(unittest.TestCase):
    """Reverting a pack's owned intent spans to their ``before`` bytes (§12)."""

    def target(self, edited: str, *, lead: str = "Human prose.\n",
               sibling: str = "") -> tuple[str, "A.OwnedSpan"]:
        key = A.OwnershipKey("cost-accounting", "cost-drivers", "main", "1", "0")
        text = (f"{lead}<!-- otto:span {key} -->\n{edited}"
                f"<!-- otto:end {key} -->\n{sibling}")
        span = A.adapter_for("markdown").spans(text)[0]
        return text, A.OwnedSpan(key, "docs/costs.md", span.start, span.end,
                                 "Prior prose.\n", span.body, "markdown")

    def test_a_revert_moves_only_the_owned_bytes(self):
        text, owned = self.target("Adapted prose.\n")
        unwound = A.unwind_text(text, [owned])
        self.assertEqual(unwound, text.replace("Adapted prose.\n", "Prior prose.\n"))
        self.assertTrue(unwound.startswith("Human prose.\n"))

    def test_a_sibling_packs_span_is_byte_identical_afterwards(self):
        sibling = ("<!-- otto:span other/pass/main/1/0 -->\n"
                   "<!-- otto:end other/pass/main/1/0 -->\n")
        text, owned = self.target("Adapted prose.\n", sibling=sibling)
        unwound = A.unwind_text(text, [owned])
        self.assertEqual(unwound, text.replace("Adapted prose.\n", "Prior prose.\n"))
        self.assertIn(sibling, unwound)

    def test_a_second_revert_changes_nothing(self):
        text, owned = self.target("Adapted prose.\n")
        once = A.unwind_text(text, [owned])
        self.assertEqual(A.unwind_text(once, [owned]), once)

    def test_a_span_that_is_not_yet_unwound_is_refused_by_name(self):
        text, owned = self.target("Adapted prose.\n")
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.unwind_text(text.replace("Adapted prose.\n", "Tampered.\n"), [owned])
        self.assertEqual(caught.exception.code, "unwind")
        self.assertIn("not yet unwound", str(caught.exception))

    def test_a_recorded_range_is_reverted_when_the_format_has_no_inline_grammar(self):
        owned = A.OwnedSpan(A.OwnershipKey("p", "s", "main", "1", "0"), "cfg.toml",
                            0, 8, "prior", "recorded", "text")
        once = A.unwind_text("recorded tail\n", [owned])
        self.assertEqual(once, "prior tail\n")
        self.assertEqual(A.unwind_text(once, [owned]), once)

    def test_an_unknown_format_is_refused_by_name(self):
        owned = A.OwnedSpan(A.OwnershipKey("p", "s", "main", "1", "0"), "f.x", 0, 1,
                           "a", "b", "parquet")
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.unwind_text("b", [owned])
        self.assertEqual(caught.exception.code, "adapter")

    def test_a_removal_releases_a_pass_through_retire_then_release(self):
        for state in A.STATES:
            self.assertEqual(A.released_state(state), "superseded")
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.released_state("nonsense")
        self.assertEqual(caught.exception.code, "pass-state")


class FactsTests(unittest.TestCase):
    def facts(self) -> A.Facts:
        return A.Facts(upstream="origin@v1 -> origin@v2",
                       changed=("docs/a.md", "docs/b.md"),
                       stale=("docs/c.md",),
                       chunk=A.chunk_digest([("docs/a.md", "aa"), ("docs/b.md", "bb")]))

    def test_the_block_round_trips_losslessly(self):
        facts = self.facts()
        self.assertEqual(A.parse_facts(A.render_facts(facts)), facts)

    def test_the_block_is_byte_checked_against_its_signed_digest(self):
        block = A.render_facts(self.facts())
        signed = A.facts_digest(block)
        self.assertEqual(A.verify_facts(block, expected=signed), self.facts())
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.verify_facts(block + "tampered\n", expected=signed)
        self.assertEqual(caught.exception.code, "forged-facts")

    def test_a_false_chunk_branch_is_refused(self):
        block = A.render_facts(self.facts())
        honest = A.chunk_digest([("docs/a.md", "aa"), ("docs/b.md", "bb")])
        self.assertEqual(A.verify_facts(block, chunk=honest), self.facts())
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.verify_facts(block, chunk=A.chunk_digest([("docs/a.md", "aa")]))
        self.assertEqual(caught.exception.code, "forged-facts")

    def test_a_missing_block_is_refused(self):
        with self.assertRaises(A.AdaptationRefused):
            A.parse_facts("no facts here\n")


class ContextPacketTests(unittest.TestCase):
    """PK-12: the deterministic context packet, its digests and the record."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "docs").mkdir()
        (self.root / "docs" / "a.md").write_text("# A\none\n", encoding="utf-8")
        (self.root / "docs" / "b.md").write_text("# B\ntwo\n", encoding="utf-8")

    def span(self, target: str, start: int, end: int, before: str, after: str,
             iteration: str = "1") -> A.OwnedSpan:
        return A.OwnedSpan(
            A.OwnershipKey("demo", "cost-drivers", "main", iteration, "1"),
            target, start, end, before, after, "markdown")

    def shard(self, spans, triggers=("select",)) -> A.Shard:
        return A.Shard(pack="demo", semantic="cost-drivers", state="applied",
                       prior_revision="origin@v1", prior_digest="d" * 64,
                       target_revision="origin@v2", approval="review:1",
                       spans=tuple(spans), triggers=tuple(triggers))

    def record(self, root=None) -> A.ContextPacket:
        shard = self.shard((self.span("docs/a.md", 0, 6, "# A\n", "# A2\n"),))
        return A.record(root or self.root, shard, upstream="origin@v1 -> origin@v2",
                        stale=("docs/b.md",))

    def test_the_packet_digest_is_stable_across_identical_runs(self):
        first = self.record()
        document = (self.root / "semantic-prs/demo/cost-drivers.md").read_text(
            encoding="utf-8")
        # A second, independent run over byte-identical inputs.
        other = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, other, True)
        shutil.copytree(self.root / "docs", other / "docs")
        second = self.record(root=other)
        self.assertEqual(A.packet_digest(first), A.packet_digest(second))
        self.assertEqual(A.render_packet(first), A.render_packet(second))
        self.assertEqual(A.render_packet(first), document)
        self.assertEqual(A.parse_packet(document), first)

    def test_the_recorded_digests_match_the_document_and_the_tree(self):
        packet = self.record()
        document = (self.root / "semantic-prs/demo/cost-drivers.md").read_text(
            encoding="utf-8")
        shard = A.load_shard(self.root, "demo", "cost-drivers")
        self.assertEqual(A.recorded_fact(shard, A.FACTS_FACT),
                         A.facts_digest(A.facts_block(document)))
        self.assertEqual(A.recorded_fact(shard, A.CHUNK_FACT), packet.facts.chunk)
        self.assertEqual(A.recorded_fact(shard, A.CHUNK_FACT),
                         A.tree_chunk(self.root, ("docs/a.md",)))

    def test_the_declared_targets_come_from_the_owned_spans(self):
        shard = self.shard((self.span("docs/a.md", 0, 6, "# A\n", "# A2\n"),
                            self.span("docs/b.md", 0, 6, "# B\n", "# B2\n", "2")))
        packet = A.record(self.root, shard, upstream="u")
        self.assertEqual(packet.targets(), ("docs/a.md", "docs/b.md"))
        self.assertEqual(packet.facts.changed, ("docs/a.md", "docs/b.md"))

    def test_a_foreign_region_is_one_no_owned_span_covers(self):
        spans = (self.span("docs/a.md", 0, 5, "# A\n", "# A2\n"),)
        self.assertEqual(A.changed_regions("# A\n", "# A2\n"), ((0, 5),))
        self.assertEqual(A.foreign_regions("# A\none\n", "# A2\none\n", spans), ())
        self.assertEqual(A.foreign_regions("# A\none\n", "# A2\none\nextra\n", spans),
                         ((9, 15),))

    def test_a_missing_block_is_refused_by_name(self):
        with self.assertRaises(A.AdaptationRefused) as caught:
            A.facts_block("no block here\n")
        self.assertEqual(caught.exception.code, "forged-facts")


class PurityTests(unittest.TestCase):
    """Constructing state and adapters makes zero LLM calls and zero fetches."""

    def test_constructing_state_and_adapters_reads_spawns_and_fetches_nothing(self):
        silences = [
            mock.patch.object(subprocess, "Popen", side_effect=AssertionError("spawn")),
            mock.patch.object(socket, "create_connection",
                              side_effect=AssertionError("net")),
            mock.patch.object(Path, "read_text", side_effect=AssertionError("read")),
            mock.patch.object(Path, "read_bytes", side_effect=AssertionError("read")),
            mock.patch.object(Path, "write_text", side_effect=AssertionError("write")),
            mock.patch.object(Path, "write_bytes", side_effect=AssertionError("write")),
            mock.patch("builtins.open", side_effect=AssertionError("open")),
        ]
        with contextlib.ExitStack() as stack:
            for silence in silences:
                stack.enter_context(silence)
            workspace = A.Workspace(base="software", revisions={"software": "v1"},
                                    selected=frozenset({"software"}))
            span_map = A.SpanMap([A.OwnedSpan(
                A.OwnershipKey("p", "s", "main", "1", "1"), "f.md", 0, 1, after="x")])
            adapters = [A.adapter_for(fmt) for fmt in ("markdown", "toml", "text")]
            due = A.evaluate(A.Pass("software", "s1"), workspace)
            rendered = A.render_shard(A.Shard(
                pack="p", semantic="s", prior_revision="r", prior_digest="d",
                target_revision="t", approval="review:1"))
            blocks = A.render_facts(A.Facts(upstream="a->b"))
        self.assertEqual(workspace.current(), {"base:software": "v1"})
        self.assertEqual(len(span_map), 1)
        self.assertEqual([a.format for a in adapters], ["markdown", "toml", "text"])
        self.assertEqual(due.triggers, ("select",))
        self.assertTrue(rendered.startswith('pack = "p"'))
        self.assertIn(A.FACTS_START, blocks)

    def test_the_module_does_not_re_implement_the_frozen_inventory_fixtures(self):
        tree = ast.parse(MODULE.read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
            elif isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
        self.assertNotIn("inventory", imported)
        self.assertNotIn("otto.inventory", imported)
        for name in ("compose", "Inventory", "PackSelection", "PackRef", "Contribution"):
            self.assertFalse(hasattr(A, name), f"adaptations must not define {name}")


if __name__ == "__main__":
    unittest.main()
