---
description: Deliver an authorized task to an existing or newly assigned ChatGPT conversation through a bound relay.
---

# Use a ChatGPT browser relay

## When to use

Deliver an authorized task to an existing or newly assigned ChatGPT conversation through a bound relay.

## Outcome

The intended conversation receives the exact message once and its receipt is recoverable.

## Inputs

Authorized host, conversation identity, task, expected sender, permitted message and [host distinctions](../../../hosts/README.md).

## Procedure

1. Match the [OMP host](otto:references/hosts/omp) and [ChatGPT target](otto:references/hosts/chatgpt) to the current assignment. Compare the last message before sending.
2. Use the assigned relay only. Read back the conversation identity and delivered content. If the reply is lost, inspect that same target before retrying.
3. For a missing or disputed target preserve the attempt and return its last receipt to the host owner. Never commandeer another lane's tab.

## Completion

Record the verified destination and receipt or the exact delivery uncertainty. Keep task completion separate.
