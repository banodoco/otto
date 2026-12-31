"""PK-27b failure controls: break one behaviour, expect its test to go red.

The rehearsal only means something if its assertions can fail, so each claimed
behaviour has a mutation below. Running a mutation patches the engine to break
exactly that behaviour and then runs the one test that claims to defend it: the
run *succeeds* only when that test fails.

This module is deliberately not ``test*.py`` — it is not collected by
``unittest discover`` and does not run in the acceptance command. It is a
re-runnable record of the controls quoted in
``dev/projects/interoperable-packs/pk-27b-evidence.md``.

From the repository root::

    python3 -m tests.pk27b_red_check --all
    python3 -m tests.pk27b_red_check shadow-role \\
        tests.test_pk27b_five_root_rehearsal.AdditionTests.test_desloppify_alone_selects_and_runs_offline_without_a_new_duty

Exit status is ``0`` when every selected control went red as intended.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import unittest

MODULE = "tests.test_pk27b_five_root_rehearsal"

#: mutation name -> (what it breaks, the test that must notice)
CONTROLS: dict[str, tuple[str, str]] = {
    "shadow-role": (
        "effective_items gains an undeclared roles:shadow-role",
        f"{MODULE}.AdditionTests.test_desloppify_alone_selects_and_runs_offline_without_a_new_duty"),
    "no-remove-blocker": (
        "plan_remove stops reporting blockers",
        f"{MODULE}.RemovalRollbackTests.test_a_removal_of_a_pack_another_pack_requires_is_blocked"),
    "echo-review": (
        "reviewed_packs echoes every selected pack",
        f"{MODULE}.RollingUpdateTests.test_pk24_live_review_inputs_reopen_after_a_rolling_update"),
    "silent-overwrite": (
        "plan_update drops its silent additions (a held update would apply)",
        f"{MODULE}.RollingUpdateTests.test_a_safe_move_applies_and_a_duty_activating_move_is_held"),
    "release-nothing": (
        "_release_steps releases nothing (a removal leaves the pack bytes)",
        f"{MODULE}.RemovalRollbackTests.test_both_removals_restore_the_recorded_pre_adoption_tree_hash"),
}


def mutate(name: str) -> None:
    """Break exactly one behaviour, in place."""
    if name == "shadow-role":
        import otto.inventory as inventory
        import tests.test_pk27b_five_root_rehearsal as rehearsal
        real = inventory.effective_items
        inventory.effective_items = (
            lambda manifest, select=(): tuple(real(manifest, select))
            + (("roles", "shadow-role"),))
        rehearsal.effective_items = inventory.effective_items
    elif name == "no-remove-blocker":
        import otto.pack_cli as pack_cli
        real = pack_cli.plan_remove
        pack_cli.plan_remove = lambda *a, **k: {**real(*a, **k), "blockers": []}
    elif name == "echo-review":
        import otto.pack_cli as pack_cli
        pack_cli.reviewed_packs = (
            lambda root, selections, config: tuple(sorted(entry.id for entry in selections)))
    elif name == "silent-overwrite":
        import otto.pack_cli as pack_cli
        real = pack_cli.plan_update
        pack_cli.plan_update = lambda *a, **k: {**real(*a, **k), "silent_additions": []}
    elif name == "release-nothing":
        import otto.pack_cli as pack_cli
        pack_cli._release_steps = lambda root, plan, *, released=(): []
    else:
        raise SystemExit(f"unknown mutation {name!r}; known: {', '.join(CONTROLS)}")


def check(name: str, test: str) -> bool:
    """Run ``test`` under mutation ``name``; ``True`` when it went red."""
    mutate(name)
    result = unittest.TextTestRunner(verbosity=0).run(
        unittest.TestLoader().loadTestsFromName(test))
    print(f"[red-check] mutation={name} test={test} "
          f"failures={len(result.failures)} errors={len(result.errors)}")
    return not result.wasSuccessful()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mutation", nargs="?")
    parser.add_argument("test", nargs="?")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    if args.all:
        # One fresh interpreter per control, so no mutation can taint another.
        failed = []
        for name, (_breaks, test) in CONTROLS.items():
            proc = subprocess.run(
                [sys.executable, "-m", "tests.pk27b_red_check", name, test],
                check=False)
            failed += [name] if proc.returncode else []
        for name in failed:
            print(f"[red-check] {name} did NOT go red — the assertion does not defend it")
        return 1 if failed else 0
    if not (args.mutation and args.test):
        parser.error("pass a mutation and a test, or --all")
    if args.mutation not in CONTROLS:
        parser.error(f"unknown mutation {args.mutation!r}; "
                     f"known: {', '.join(CONTROLS)}")
    return 0 if check(args.mutation, args.test) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
