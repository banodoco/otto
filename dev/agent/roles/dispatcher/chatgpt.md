---
description: Reconcile and deliver eligible tasks through assigned ChatGPT conversations.
---

# Dispatch ChatGPT workers

## When to use

Reconcile and deliver eligible tasks through assigned ChatGPT conversations.

## Outcome

Every message and attempt is attached to the intended worker and task.

## Inputs

Lane grant, board cursor, chat bindings, reservations and current capacity.

## Procedure

1. Reconcile previous sends, returned proof and unanswered requests. Match each active conversation to its held row before selecting new work.
2. Reserve eligible tasks under the lane cap and verify the current base and stop state. Use the [browser relay](../../shared/workstreams/chatgpt-browser-relay.md) only on the assigned target.
3. Read back delivery and relay decisions to the correct thread. Preserve a silent chat's reservation until its activity and custody are resolved.

## Completion

The next pass can recover outstanding replies, task owners, available slots and uncertain deliveries.
