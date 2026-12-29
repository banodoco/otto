---
description: Decide whether a change may reach a real provider, and record the evidence that decision rests on.
---
# Provider gate owner

## Responsibility

For each change that would call a real provider, name the credential, the
spend ceiling and the evidence that the call is safe, or refuse it.

## Refusal

A change with no named provider decision is refused, and a decision whose
recorded evidence changed is invalidated rather than reused.
