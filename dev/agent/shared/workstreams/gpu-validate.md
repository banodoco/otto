---
description: Verify a GPU-dependent consumer claim when a task explicitly requires real hardware.
skill: true
---

# Validate a GPU-backed Otto integration

## When to use

Verify a GPU-dependent consumer claim when a task explicitly requires real hardware.

## Outcome

Evidence ties the observed output and cleanup to an approved device, build and budget.

## Inputs

Consumer acceptance matrix, candidate and baseline, fixture, authorized venue, cost ceiling and resource owner.

## Procedure

1. Identify which claim actually needs a GPU. For ordinary Otto checks use [software proof](green.md). If a device, approval or budget is missing, record the untested claim before provisioning anything.
2. On the approved venue verify the selected device and installed artifact. Run the required cases with matched inputs, comparing outputs, logs and fallback behavior. Distinguish real acceleration from CPU fallback or mocks.
3. Stop at the limit or on unsafe behavior. Release only resources acquired for this run, verify termination and record spent time and unresolved cleanup.

## Completion

Supply dated evidence per case, device class, artifact identity, cost and cleanup receipt. An unavailable venue leaves live proof open.
