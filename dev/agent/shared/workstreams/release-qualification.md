---
description: Judge whether a particular integrated candidate meets the release's promised behavior.
applies_to: leader, orchestrator, manager
---

# Qualify an Otto release

## When to use

Judge whether a particular integrated candidate meets the release's promised behavior.

## Outcome

A reproducible verdict identifies supported claims and what still blocks publication.

## Inputs

Release criteria, baseline, exact commit and tree, dependencies, required environments and repository-root RELEASING.md.

## Procedure

1. Map every required claim to its source, installed artifact or live venue. Verify declared reviews and outstanding holds.
2. For a package follow RELEASING.md to build from the clean commit. Record the toolchain, wheel hashes and installed RECORD. Verify import origin outside the checkout and exercise a real workspace upgrade and refusal case.
3. Compare results with baseline, including relevant consumers and recovery. Rerun affected checks after any candidate change. Separate unavailable hardware, host and publication claims.

## Completion

Issue an evidence-linked verdict for the exact candidate. Request the separate publication decision only when its required evidence is complete.
