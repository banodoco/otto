---
description: Record proof receipts for exact candidates with actual inner outcomes and limitations.
---

# Proof receipt

Record each proof's exact command, candidate SHA/tree, relevant inputs/environment, actual inner command status and diagnostic output, result, and limitations. Judge the inner build/test/install command, not a wrapper's transport status. Interpret statuses such as 125 or 127 only according to the runner and command's documented semantics; they are not universal meanings. Use `PASS`, `FAIL`, `RETRYING` (infrastructure retry in progress), and `NO-RESULT` (missing evidence). A pass applies only to the exact candidate and inputs it names.

Record [route provenance](../hand-over.md#route-provenance) and follow [exact proof](../../operating-contract.md#exact-proof). A green wrapper is not proof of the work itself.
