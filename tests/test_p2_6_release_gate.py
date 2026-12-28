"""P2-6 F4: a selected release gate is resolved exactly once per publication.

Deterministic; the disposable remotes come from ``TrainTestCase``. The RED
control is a provider whose *first* import raises ``ImportError``: the pre-fix
loader resolved it a second time, so the transient failure was lost. These tests
assert the one resolution's case and diagnostic are retained and publication
stops on that failure.
"""
import importlib.util
import sys
import types
import unittest
from unittest import mock

import importlib.util as importlib_util

from otto.packs.delivery import release_train
from otto.packs.delivery.release_graph import dumps as graph_dumps
from otto.packs.delivery.release_train import GRAPH_GATE, SCOPE_GATE, dumps, publish
from tests.test_release_train import TrainTestCase


def flaky_import(module, *, fail_first=True, gate_result=()):
    """An ``import_module`` stand-in failing the first import, succeeding after."""
    calls = {"count": 0}

    def import_module(name):
        calls["count"] += 1
        if fail_first and calls["count"] == 1:
            raise ImportError("provider module is momentarily unimportable")
        module.release_train_gate = lambda manifest, graph: list(gate_result)
        return module

    return import_module, calls


class ReleaseGateResolutionTests(TrainTestCase):
    def test_a_present_provider_that_raises_import_error_once_is_refused(self):
        manifest, text = self.frozen(gates=(SCOPE_GATE,))
        module = types.ModuleType("otto.packs.delivery.landing_scope")
        import_module, calls = flaky_import(module)
        spec = importlib.util.spec_from_loader("otto.packs.delivery.landing_scope", loader=None)
        with mock.patch.object(importlib_util, "find_spec", lambda name: spec), \
                mock.patch.object(release_train.importlib, "import_module", import_module):
            sys.modules.pop("otto.packs.delivery.landing_scope", None)
            result = publish(dumps(manifest), graph_text=text,
                             approval=self.approval(manifest), done=self.everything_done())
        self.assertFalse(result["published"])
        self.assertEqual(calls["count"], 1, "the gate must be resolved exactly once")
        self.assertIn(f"{SCOPE_GATE}: gate {SCOPE_GATE!r} is declared by the manifest "
                      "but no implementation is installed", result["problems"])
        verdict = next(g for g in result["gates"] if g["name"] == SCOPE_GATE)
        self.assertEqual(verdict["case"], "broken")

    def test_a_present_provider_without_the_attribute_is_refused(self):
        manifest, text = self.frozen(gates=(SCOPE_GATE,))
        module = types.ModuleType("otto.packs.delivery.landing_scope")  # exports no release_train_gate
        spec = importlib.util.spec_from_loader("otto.packs.delivery.landing_scope", loader=None)
        with mock.patch.object(importlib_util, "find_spec", lambda name: spec), \
                mock.patch.object(release_train.importlib, "import_module",
                                  lambda name: module):
            sys.modules.pop("otto.packs.delivery.landing_scope", None)
            result = publish(dumps(manifest), graph_text=text,
                             approval=self.approval(manifest), done=self.everything_done())
        self.assertFalse(result["published"])
        self.assertIn(f"{SCOPE_GATE}: gate {SCOPE_GATE!r} is declared by the manifest "
                      "but no implementation is installed", result["problems"])

    def test_an_absent_provider_is_refused(self):
        manifest, text = self.frozen(gates=(SCOPE_GATE,))
        with mock.patch.object(importlib_util, "find_spec", lambda name: None):
            sys.modules.pop("otto.packs.delivery.landing_scope", None)
            result = publish(dumps(manifest), graph_text=text,
                             approval=self.approval(manifest), done=self.everything_done())
        self.assertFalse(result["published"])
        self.assertIn(f"{SCOPE_GATE}: gate {SCOPE_GATE!r} is declared by the manifest "
                      "but no implementation is installed", result["problems"])

    def test_an_explicitly_unselected_gate_is_skipped(self):
        resolution = release_train.resolve_gate(SCOPE_GATE, selected=False)
        self.assertEqual(resolution.status, "unselected")
        self.assertTrue(resolution.may_skip)
        verdict, problems = release_train.gate_problems(
            SCOPE_GATE, {}, {}, selected=False)
        self.assertTrue(verdict["skipped"])
        self.assertEqual(problems, [])

    def test_a_supplied_gate_is_used_without_resolution(self):
        manifest, text = self.frozen(gates=(GRAPH_GATE, SCOPE_GATE))
        result = publish(dumps(manifest), graph_text=text,
                         gates={GRAPH_GATE: lambda m, g: [],
                                SCOPE_GATE: lambda m, g: ["web: outside scope"]},
                         approval=self.approval(manifest), done=self.everything_done())
        self.assertFalse(result["published"])
        self.assertIn(f"{SCOPE_GATE}: web: outside scope", result["problems"])


if __name__ == "__main__":
    unittest.main()
