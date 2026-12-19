"""C8-2 focused proof: the operator host profile and its readiness gate.

The gate lives in ``otto/host_profile.py``; the profile reader it judges stays
``otto.runtime.launch.load_host_profile``. What is asserted here, in the order
the contract names it:

* with no profile present the default host is the owner's own logical machine
  (``local``) and nothing is refused;
* ``aws`` is selected only when all four readiness criteria are proven;
* a criterion that is unproven with ``fallback = "deny"`` yields ``deny`` — a
  refusal, never a silent local run — and reports exactly which criterion is
  missing;
* ``fallback = "allow"`` is the operator's explicit choice to run locally
  instead, and the resolution says so;
* ``default_host`` is the profile's spelling of the same choice as
  ``default_backend`` (``aws`` resolves to the canonical ``aws-ec2``);
* a malformed declaration (an unknown criterion, a non-boolean, a foreign
  ``fallback``) is refused rather than ignored;
* the verb returns 0 for a resolution and 1 for a refusal.

No AWS call is made and no credential is read: the gate judges a declaration.
"""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

from otto.host_profile import (
    AWS_HOST,
    LOCAL_HOST,
    READINESS_CRITERIA,
    HostRefused,
    judge_readiness,
    resolve_default_host,
    run_host_profile_command,
)

CRITERION_NAMES = tuple(name for name, _ in READINESS_CRITERIA)

ALL_PROVEN = "\n".join(f"{name} = true" for name in CRITERION_NAMES)


def write_profile(body: str) -> Path:
    """Write one profile file into a fresh temp dir and return its path."""

    directory = tempfile.mkdtemp()
    path = Path(directory).resolve() / "host-profile.toml"
    path.write_text(body, encoding="utf-8")
    return path


class AbsentProfileTests(unittest.TestCase):
    """A missing profile is the owner's own machine, never an error."""

    def test_absent_profile_resolves_local(self):
        missing = Path(tempfile.mkdtemp()).resolve() / "host-profile.toml"
        resolution = resolve_default_host(missing)
        self.assertEqual(resolution.decision, LOCAL_HOST)
        self.assertEqual(resolution.host, LOCAL_HOST)
        self.assertTrue(resolution.ok)

    def test_profile_declaring_local_needs_no_proof(self):
        path = write_profile('default_host = "local"\n')
        resolution = resolve_default_host(path)
        self.assertEqual(resolution.decision, LOCAL_HOST)
        self.assertEqual(resolution.readiness.missing(), CRITERION_NAMES)


class ReadinessGateTests(unittest.TestCase):
    """``aws`` is selected only when all four criteria are proven."""

    def test_all_criteria_proven_selects_aws(self):
        path = write_profile(
            'default_host = "aws"\nfallback = "deny"\n\n'
            f"[readiness]\n{ALL_PROVEN}\n")
        resolution = resolve_default_host(path)
        self.assertEqual(resolution.decision, AWS_HOST)
        self.assertEqual(resolution.host, AWS_HOST)
        self.assertTrue(resolution.ok)
        self.assertEqual(resolution.readiness.missing(), ())

    def test_missing_criterion_with_deny_refuses_and_never_runs_local(self):
        proven = "\n".join(f"{name} = true" for name in CRITERION_NAMES[:-1])
        path = write_profile(
            'default_host = "aws"\nfallback = "deny"\n\n'
            f"[readiness]\n{proven}\n")
        resolution = resolve_default_host(path)
        self.assertEqual(resolution.decision, "deny")
        self.assertEqual(resolution.host, "")
        self.assertFalse(resolution.ok)
        self.assertEqual(resolution.readiness.missing(), (CRITERION_NAMES[-1],))
        self.assertIn(CRITERION_NAMES[-1], resolution.reasons[0])

    def test_false_and_absent_criteria_are_both_unproven(self):
        proven = "\n".join(f"{name} = false" for name in CRITERION_NAMES)
        path = write_profile(
            'default_host = "aws"\nfallback = "deny"\n\n'
            f"[readiness]\n{proven}\n")
        self.assertEqual(resolve_default_host(path).readiness.missing(), CRITERION_NAMES)

    def test_missing_criterion_with_allow_degrades_to_local_and_says_so(self):
        path = write_profile(
            'default_host = "aws"\nfallback = "allow"\n\n'
            "[readiness]\nservice_identity = true\n")
        resolution = resolve_default_host(path)
        self.assertEqual(resolution.decision, LOCAL_HOST)
        self.assertTrue(resolution.ok)
        self.assertIn("fallback=allow", resolution.reasons[0])

    def test_default_host_and_default_backend_are_the_same_choice(self):
        path = write_profile(
            'default_backend = "aws-ec2"\nfallback = "deny"\n\n'
            f"[readiness]\n{ALL_PROVEN}\n")
        resolution = resolve_default_host(path)
        self.assertEqual(resolution.decision, AWS_HOST)
        self.assertEqual(resolution.requested, "aws-ec2")

    def test_profile_without_readiness_table_is_denied_when_aws_requested(self):
        path = write_profile('default_host = "aws"\nfallback = "deny"\n')
        resolution = resolve_default_host(path)
        self.assertEqual(resolution.decision, "deny")
        self.assertEqual(resolution.readiness.missing(), CRITERION_NAMES)

    def test_resolution_serialises_for_a_reader(self):
        path = write_profile(
            'default_host = "aws"\nfallback = "deny"\n\n'
            f"[readiness]\n{ALL_PROVEN}\n")
        payload = resolve_default_host(path).to_dict()
        self.assertEqual(payload["decision"], AWS_HOST)
        self.assertEqual(payload["missing"], [])
        self.assertTrue(all(payload["readiness"][name] for name in CRITERION_NAMES))


class MalformedDeclarationTests(unittest.TestCase):
    """A declaration the gate cannot trust is refused, never silently ignored."""

    def test_unknown_criterion_is_refused(self):
        path = write_profile(
            'default_host = "aws"\n\n[readiness]\nvibes = true\n')
        with self.assertRaises(HostRefused) as caught:
            resolve_default_host(path)
        self.assertIn("vibes", str(caught.exception))

    def test_non_boolean_criterion_is_refused(self):
        path = write_profile(
            'default_host = "aws"\n\n[readiness]\nservice_identity = "yes"\n')
        with self.assertRaises(HostRefused):
            resolve_default_host(path)

    def test_foreign_fallback_is_refused_by_the_reader(self):
        path = write_profile('default_host = "aws"\nfallback = "maybe"\n')
        with self.assertRaises(ValueError):
            resolve_default_host(path)

    def test_judge_readiness_accepts_an_empty_table(self):
        self.assertEqual(judge_readiness(None).missing(), CRITERION_NAMES)


class HostProfileCommandTests(unittest.TestCase):
    """``otto host-profile resolve``: exit 0 for a resolution, 1 for a refusal."""

    def run_command(self, path: Path, *, as_json: bool = False):
        stream = io.StringIO()
        args = SimpleNamespace(profile=path, json=as_json)
        with redirect_stdout(stream):
            code = run_host_profile_command(args)
        return code, stream.getvalue()

    def test_local_resolution_exits_zero(self):
        code, out = self.run_command(write_profile('default_host = "local"\n'))
        self.assertEqual(code, 0)
        self.assertIn(LOCAL_HOST, out)

    def test_denied_resolution_exits_one_with_json(self):
        code, out = self.run_command(write_profile('default_host = "aws"\nfallback = "deny"\n'),
                                     as_json=True)
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["decision"], "deny")


if __name__ == "__main__":
    unittest.main()
