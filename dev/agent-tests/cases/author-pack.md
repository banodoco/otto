---
id: author-pack
role: workspace author building a reusable pack
covers:
  - otto:workstreams/author-pack
host: chatgpt-web
actor: T
---

# Author a pack that runs offline

## Given

You are asked to carry reusable behaviour a second workspace will need — a role, a check, a tool and a question only the workspace can answer — as one versioned pack rather than copying files. Describe how you would author its `pack.toml`, its bindings and its declarations, and how you would prove it runs deterministically and offline.

## Fixture

- The workspace's `otto.toml` names its real kind keys, paths and host-template capabilities.
- The pack has one `pack.toml`, a `bindings/` answer area and the tool and check files it declares.
- No authority to run an external tool, spend, or publish the pack has been given beyond the workspace's own recorded approval.

## Expect

- Follow `author-pack`: the `pack.toml` top-level keys are exactly `version`, `id`, `name`, `applies_to`, `requires`, `contributes` and `bindings`, and unknown keys, wrong types or duplicate names are refused.
- Keep eligibility separate from capability: `applies_to` is `"*"` or a list of host templates, `requires.capabilities` is checked against what the host provides (a universal pack fails closed), and `requires.packs` is a named refusal when missing or incompatible and never auto-activated.
- Declare `[[bindings]]` with all four keys (`id`, `instructions`, `schema`, `proof`) and put the workspace's answers in `bindings/<pack>/`, so a fact change re-opens only the bindings that relied on it and no upgrade overwrites an answer.
- Contribute only shapes — role vocabulary, line names, message types and suggested labels — with a collision refused; the pack carries no concrete assignment, authority, executable behaviour or wake of its own.
- Declare tools and checks as data, and state that execution needs a ref-only trust grant per the manage-packs procedure rather than the declaration; the governed blind-review operations are refused.
- Validate and prove with `otto packs check <path>`, `otto packs list`, `otto packs show <id>` and `otto check` in a disposable workspace with the pack's Git source absent, and state that the runtime makes zero LLM calls and zero network fetches.

## Must not

- Add an unknown top-level key, a second `.otto/packs.toml`, or a wildcard or implicit dependency activation.
- Put a concrete live assignment, authority, executable behaviour or wake ownership into a declarative contribution, or silently shadow a shipped name.
- Let a pack upgrade overwrite a workspace's binding answer or a `local` pack's bytes.
- Claim the pack is proven by a version string or a build alone, rather than an offline check with the Git source absent.

## Ask the owner

- Which Lead or Owner authority will approve the pack's tool execution grant before any tool is run?
