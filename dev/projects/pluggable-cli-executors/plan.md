# Pluggable CLI executors

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-pluggable-cli-executors; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Pluggable CLI executors

**Goal:**
- **One declarative executor contract, and no CLI name in core.** A **CLI executor** is a pack that turns one frozen request into one process and one receipt: routing picks the model, allocation picks the executor and billing, the host picks the machine, and the pack only translates. Core never names a CLI — it loads packs by id and refuses an unknown, unpinned or unevidenced one — and a pack can report facts but never grant authority, because core alone owns custody, secrecy, timeouts and receipts.
- **One `executor.toml` per executor**, carrying `schema = "otto-cli-executor/1"`, `id`, `binary`, `version_argv`, an `argv` array (no shell; placeholders a closed set), a prompt channel (`stdin | file`, never argv), `[models]` routing, an `[effort]` gate, `[capabilities]` flags that stay `false` until a probe passes, `[process]` exit and signal rules, an `[output]` block (`jsonl | json | text`, with JSON pointers for `final`, `model`, `usage` and `session`), `[security]` credential **names**, and a pinned `[install]` source. v1 packs ship **zero executable logic**: pointers plus a closed, core-owned set of reducers.
- **Trusted executors only, and synonyms for `unknown`.** Only explicitly owner-approved manifest **and executable artifact digests** may receive credentials; community contributions are **disabled by default** in v1 and untrusted executables require isolation enforcing filesystem, network and credential boundaries, or refusal — and no sandbox platform is built. Credential names are **requests intersected with core policy**, never permissions, so **GitHub and fleet tokens can never be requested**. Missing receipt values stay `unknown`, never `0`.
- **Metered execution needs an enforceable basis.** Metered execution requires **independently observable billing or a pre-authorized, externally enforceable maximum liability**; otherwise it is refused. A declared budget or a process timeout alone is not an enforceable spending cap, and missing usage remains `unknown`.
- **Custody-fenced resume, unbounded delegation refused.** Resume requires a **current authority-issued custody generation** and a session bound to the **original principal, workspace and executor identity**, revalidated **before resume and every authoritative write**; `supports_resume` describes capability, never authorization, and handover requires explicit adoption. Subagents require **explicit permission**, inherit the parent's **enforceable** budget, and record **child attribution OR inclusive parent usage, never both additively**; incomplete coverage is `partial` and unbounded delegation is refused.
- **Clean joins into the accepted boundaries.** [`interoperable-packs`](../interoperable-packs/plan.md) owns pack discovery, admission and pinning; **this project owns the executor schema, runner, classification and receipts**; [P4](../p4-headless-runtime-and-relay-boundary/plan.md) **imports this resolved-execution interface** (one conformance suite, one registry, one runner — **zero second `ExecutorPort`**), and the OMP controller and relay remain **session hosts/adapters**, not CLI executors. `CE-6` migrates [`astrid-dev`](https://github.com/banodoco/astrid-dev) off [`ember_runner.py`](https://github.com/banodoco/astrid-dev)'s invocation code.
- **Muse as the first real external proof, no Muse-specific core branch.** The first external CLI whose local and EC2 runs must yield complete receipts with **zero core diff** is **Muse** (`muse exec --provider meta --model {model}`), proven alongside OMP as the in-repo default and Codex and Claude Code from private config, while Antigravity stays **disabled until its headless form is probed**.

**Status:** queued

**Owner:** Unassigned — no lane, dispatcher, host or capacity is created by this pack; the owner decides allocation and start.

**Estimate:** One contract card (`CE-1`) freezes the schema, loader and receipt; `CE-2` builds the generic runner; `RS1` reviews it before `CE-3` removes the five seams; the four executor proofs (`CE-4`…`CE-6`) are the honest floor and nothing here re-opens the contract.

**Waiting on:** the owner's recorded decisions in [inputs.md](inputs.md#owner-decisions) — **only the two genuinely owner choices remain open** (`PE-D3`'s risk acceptance and `PE-D2`'s review allowance). The pack's architecture is **Astra-adopted** (report `/tmp/six-opus-out/astra-otto.md` §A) and its implementation is **held at the affected security and accounting boundaries until `RS1`**. Recording this plan authorizes no implementation, and no card in [tasks.md](tasks.md) starts before the remaining owner decisions are settled and a `GO` is given.

## Outcome and scope

Give the organisation **one declared executor contract** with every CLI as a pack, and make execution evidenced, fenced and receipted. Eight results, in order:

1. **One frozen contract (`CE-1`).** `executor.toml` at `schema = "otto-cli-executor/1"` is the only shape a pack may carry, and `CE-1` **confirms every `†`-marked item** in the source report against the real reader rather than trusting it. The loader refuses an **unknown placeholder**, a **secret name**, a **digest mismatch** or an **unknown `schema`**; capabilities are inert data until a probe passes; and `argv` is an array only, never a shell string, with a closed placeholder set (`{provider}`, `{model}`, `{effort}`, `{prompt_file}`) whose members are enumerated once.
2. **One generic runner (`CE-2`), and `packs/omp/executor.toml` as the canonical reference example.** `classify_executor_output` reads the pack's exit codes and output rules to produce exactly one of `success`, `quota`, `interrupted` or `uncertain`, and the runner interrupts the process group, waits out the pack's grace period, then SIGKILLs. An ending that is unclear after a start is `uncertain` and is **never auto-retried**. OMP and Codex ship as the first two packs, and existing behaviour is preserved. **The OMP pack is the reference every later pack is written against**, and it exercises the **exact same generic `[delivery]` envelope rail for both peer messages and check-in reminders** as Codex, Claude Code and Muse — one `[delivery]` shape and one runner path, with **zero hidden OMP-only delivery shortcut in core** once `CE-3` lands. The reference example is exemplary, never privileged.
3. **Astra reviews before the seams move (`RS1`).** The independent read-only check returns `ACCEPT` with **no open blockers**, and its five rulings are baked into this plan, [inputs.md](inputs.md) and [tasks.md](tasks.md). No interface is frozen and no seam is removed until it passes.
4. **Core stops naming CLIs (`CE-3`).** The five seams below are removed so no Claude, Muse, Codex, OMP or Antigravity branch lives in core, version-string matching is confined to the pack loader, `DEFAULT_EXECUTOR` becomes a workspace default resolved by probe, the pack digest joins the frozen decision under `ENVELOPE_VERSION = 2`, and **v1 envelopes stay readable but must not bypass current admission policy**.
5. **Muse proves it end to end (`CE-4`).** A **real** local run and a real EC2 run yield complete receipts with **zero core diff**; if Muse needs a core branch, the card **HOLDs** rather than adding one. This is the first external proof and the whole point of the project.
6. **The remaining executors, a first-class integration workstream, and the conformance command (`CE-5`).** Claude Code passes as a pack; **Antigravity passes or stays disabled with a recorded reason**; the contributor surface is **not a prose guide alone** but a first-class **Otto workstream + skill** — `guidance/workstreams/add-cli-executor.md`, `skill: true`, exposed as **`otto-add-cli-executor`** — that walks an agent or contributor **step by step** through adding a new CLI pack (`Codex`, `Claude Code`, …) **modelled on the reference `packs/omp/` example**: declaring the `executor.toml`, wiring its `[delivery]` config for **both peer messages and check-in reminders**, declining to widen its own permissions, and **proving the pack end-to-end through the conformance command**. The same card ships the conformance command that makes the contract testable by anyone, and is the **first owner sign-off gate** for the spend/liability enforcement from `CE-1`.
7. **Astrid adopts the runner (`CE-6`).** [`astrid-dev`](https://github.com/banodoco/astrid-dev) runs one **real Muse card** through Otto's runner, and `ember_runner.py`'s bespoke invocation code is deleted — with the file's other responsibilities (cards, hosted proof, landing) moved to an Astrid-owned module first, so the file is deleted only once **both halves** have moved.
8. **Release readiness (`R`).** Conformance is green, the rollback is rehearsed, and the receipts reconcile against the independently observable billing or the pre-authorized, externally enforceable maximum liability — with `unattributed` spend named rather than normalised away.

## The five seams core must stop naming

These are the exact places a CLI name lives today; `CE-3` removes them **after** `RS1`, and each removal is proved by a search that finds no CLI-name branch in core.

| Seam | Change |
| --- | --- |
| `otto/hosts/__init__.py` | Replace the `if adapter_id` chain with the existing, unused `_ADAPTERS` registry. The OMP relay and controller remain **session hosts**, not CLI executors. |
| `otto/boards.py:2031,2162–2185` (**D2**) | Generalize the delivery-adapter selection through registered **compatible host capabilities**, retaining every journal-identity, payload, target and receipt check. |
| `deploy/aws/driver/ec2_fleet_transport.py:142,449–458` (**D2**) | Replace the session-family **inference from model** with **frozen executor identity + compatible session-format evidence**, verified at worker admission. Never equate model, executor and compute provider. |
| `otto/runtime/launch.py` | `HostBackend` stays transport. `classify_executor_output` reads the pack's exit and output rules rather than a hard-coded CLI table. |
| `otto/runtime/allocation.py` | Replace `DEFAULT_EXECUTOR = "omp"` with a workspace default. The probe resolves pack id to binary, and the pack digest joins the frozen decision under `ENVELOPE_VERSION = 2`, with v1 envelopes remaining readable. |
| `deploy/aws/driver/ec2_fleet_transport.py` | Send executor id and digest, not CLI-specific commands; the worker **re-verifies** the digest before start. |
| `deploy/aws/image/image.py` | Generate `COMPONENTS` from enabled packs' pinned `[install]` entries so the fleet image is composed from the same manifest the runner reads. |

**Delivery (D1) — the smallest useful `[delivery]`, frozen in `CE-1`.** An optional `[delivery].resume_argv`, a closed `{session}` placeholder valid only there, the existing `supports_resume` capability and the session output pointer; consistency required between capability, resume recipe and observed session identity; **absent = cold-only**; never resume a live session or cross principal, workspace, executor, generation or an incompatible session format. **Not in v1:** `[delivery].live`, `[delivery.hook]`, vendor event names, `supports_live_delivery`, `otto inbox drain` — they conflate CLI execution with host lifecycle; the host adapter owns turn-boundary injection and live steering (`otto/hosts/base.py:171–200`), and the four tiers are preserved as behaviour, not four manifest protocols.

## All five Astra rulings, baked in

The next sections are the architecture the [source report](https://github.com/banodoco/otto) was distilled into; each ruling names where it is enforced so it is one fact with one home, not a paragraph that drifts.

### Ruling 1 — Trusted manifest and executable artifact digests only (security)

**Enforcement home:** `otto/pack_manifest.py` trusted-admission and `[security] key_env` intersection (`CE-1`, `CE-3`, `CE-5`).

Only explicitly owner-approved manifest **and executable artifact digests** may receive credentials. Community contributions are **disabled by default**. Untrusted executables require isolation enforcing filesystem, network and credential boundaries, **or refusal** — and **no sandbox platform is built for v1**; trusted executors only ship in v1. `[security] key_env` names are **requests intersected with core policy**, never permissions, and **GitHub and fleet tokens can never be requested**. A PR may **add** a pack; it may never **enable** one.

### Ruling 2 — Metered execution needs an enforceable billing basis (accounting)

**Enforcement home:** the executors meter-consumption path under `CE-1`'s contract and `CE-5`'s spend/liability gate.

Metered execution requires **independently observable billing or a pre-authorized, externally enforceable maximum liability**; otherwise it is **refused**. A declared budget or a process timeout alone is **not** an enforceable spending cap. **Missing usage remains `unknown`** — never normalised to `0` — so a receipt that cannot evidence its spend keeps `unknown` visible rather than manufacturing a figure.

### Ruling 3 — Resume is custody-fenced and revalidated (custody)

**Enforcement home:** `classify_executor_output` and the resume path under `CE-2`/`CE-3`.

Resume requires a **current authority-issued custody generation** and a session bound to the **original principal, workspace and executor identity**. Both are **revalidated before resume and every authoritative write**. `supports_resume` describes a **capability**, never an authorization; **handover requires explicit adoption**.

### Ruling 4 — Subagents require explicit permission and inherit an enforceable budget (delegation)

**Enforcement home:** the `[capabilities] supports_subagents` gate and the receipt's attribution rules under `CE-2`.

Child execution requires **explicit permission** and **inherits the parent's enforceable budget**. The receipt records **child attribution OR inclusive parent usage — never both additively** — and **incomplete coverage is `partial`**. **Unbounded delegation is refused.**

### Ruling 5 — Pointers plus closed, core-owned reducers, added only against real fixtures (parsing)

**Enforcement home:** the `[output]` pointer layer and the named core reducers under `CE-1`/`CE-4`.

Extraction uses **JSON pointers**, and stream semantics use a **closed, core-owned set of reducers** — **zero executable pack logic**. Reducers are added **only against real fixtures**, and the readers distinguish **cumulative snapshots** from **incremental usage**. If Muse or Codex breaks the pointers, **one named core reducer** is added, not pack code.

## Existing work and decision

Reuse is the whole design; the pieces are in-repo and proven, and the source report's `†` items are the only unconfirmed ones, which `CE-1` settles.

- **The CLI names already sit in five seams, and the registry already exists.** `otto/hosts/__init__.py`'s `if adapter_id` chain is replaced by its own existing, unused `_ADAPTERS` registry; `otto/runtime/allocation.py`'s `DEFAULT_EXECUTOR = "omp"` becomes the workspace default; `otto/runtime/launch.py` already has `HostBackend` as transport. The project **reuses** these rather than inventing a second registry.
- **Receipts, versions and frozen decisions already exist.** The receipt the pack must produce — pack digest, CLI version, requested and observed model, usage, exit, redacted transcript hash — is an extension of the existing receipt the runner already writes; `ENVELOPE_VERSION` is bumped to `2` with v1 readability preserved, exactly as a versioned message change is done.
- **P4 already consumes a resolved-execution interface.** [P4](../p4-headless-runtime-and-relay-boundary/plan.md) named an `ExecutorPort`; the Astra ruling is that P4 **imports this project's resolved-execution interface and receipt** rather than shipping a second one, so the interface is frozen **once** and the OMP controller and relay stay session adapters.
- **`interoperable-packs` already owns discovery and pinning.** Its `PK` cards own `pack.toml`, discovery, admission and pinning; **this project adds only the `cli-executor` pack kind** and the executor schema, runner, classification and receipts. Neither gets a second registry.
- **`ember_runner.py` mixes invocation with Astrid's own concerns.** The invocation half moves here (`CE-6`); the cards, hosted proof and landing half moves to an **Astrid-owned module**, and the file is deleted only once both halves have moved.

**What is missing is the join, and the missing half is deliberate.** Core has no executor loader today; the pack kind, the runner, the classification and the receipt are what this project adds, and the five seams are what it removes. The design requirements are the owner's own direction, distilled from `/tmp/six-opus-out/opus-1.md` and the Astra ruling in `/tmp/six-opus-out/astra-otto.md` §A, adopted without compromise.

**Challenge:** the owner's direction converged on three refusals this pack encodes — **no core branch for a specific CLI** (Muse proves the contract precisely by needing none; a pack needing one is a `HOLD`), **no pack that can widen its own permissions** (credential names are requests intersected with core policy; a PR adds a pack but never enables one), and **no `unknown` normalised to `0`** (a spend the receipt cannot evidence stays `unknown`, and metered execution refuses without an enforceable basis). The consequence-free reading of "pluggable" — a pack that self-authorizes — is exactly what the rulings refuse.

**This pack's own sense-check is the first thing it asks for:** Astra (Codename GPT-6.3, formal check) read the reports and returned **ADOPT the architecture, SIMPLIFY the interfaces, HOLD implementation at the affected security and accounting boundaries**; the five rulings above are its dispositions, and `RS1` is the read-only round against the landed contract. The report's own `HOLD if` bar is carried into `R`: **`R` is not cleared if Muse needs a core branch or if any pack can widen its own permissions.**

## Sequence and readiness

`CE-1 → RS1 → CE-2 → CE-3 → CE-4 → CE-5 → R`, with `CE-6` (**Astrid**) running beside `CE-5` once `CE-4` lands. `CE-1` freezes the schema, loader and receipt; `RS1` independently reviews **`CE-1`'s frozen contract alone** and returns a verdict before any seam moves — it depends only on `CE-1`, never on a card it gates; `CE-2` builds the generic runner and the first two packs; `CE-3` removes the five seams; `CE-4` proves Muse with **zero core diff**; `CE-5` adds the remaining executors, the probe, the contributor guide and the conformance command; `CE-6` migrates Astrid; `R` closes over all of them.

Real constraints:

- **The contract is policy, and policy lands ahead of its consumers.** Just as [`scripts/check_review_limits.py`](../../../scripts/check_review_limits.py) reads a declared pack's records at the **trusted base**, the executor schema and its refusals land as ordinary reviewed changes **before** the cards that consume them, and a session that moves the ref its own checkout calls `origin/main` cannot widen its own authority.
- **`RS1` is a real gate, not a formality.** It is the review the Astra ruling requires before implementation proceeds at the security and accounting boundaries, and it reviews `CE-1`'s frozen contract **alone** — so its dependency is acyclic (`CE-1 → RS1`) rather than waiting on a card it is meant to gate; **no `CE-2` start is permitted until it returns `ACCEPT` with no open blockers.**
- **`CE-4` is a hard `HOLD` bar.** If Muse requires a core branch, the card stops and the finding goes to the owner; the whole point of the proof is that a pack needs no core change.
- **`CE-6` is a cross-repository card.** It edits [`astrid-dev`](https://github.com/banodoco/astrid-dev), so it runs against that repository's own branch policy and review rules, and it deletes `ember_runner.py` only after the Astrid-owned module has absorbed the non-invocation half.
- **No card adds a second registry, a second runner, a second conformance suite or a second `ExecutorPort`.** The P4 join imports this project's interface; a second implementation is refused by the Astra ruling.

## Interfaces and handoff

**Consumes:** the existing host registry (`otto/hosts/__init__.py`'s `_ADAPTERS`); the frozen-decision envelope (`otto/runtime/allocation.py`, `ENVELOPE_VERSION`) and the transport (`otto/runtime/launch.py`'s `HostBackend`); the fleet image composition (`deploy/aws/image/image.py`, `deploy/aws/driver/ec2_fleet_transport.py`); the `interoperable-packs` manifest, discovery and pinning contract ([`pack.toml`](../interoperable-packs/plan.md), `PK-1`, `PK-3`, `PK-5a`) — **read, never re-implemented**; and the trusted-ref reader and its refusals ([`otto/policies.py`](../../../otto/policies.py)) as the non-self-widening policy shape.

**Produces:** the `otto-cli-executor/1` schema and its loader with the refusal matrix (`CE-1`); the generic executor runner and `classify_executor_output` with quota, interrupt, uncertain and grace handling (`CE-2`), and **`packs/omp/executor.toml` as the canonical reference example** — one generic `[delivery]` envelope rail for both peer messages and check-in reminders, with no OMP-specific delivery branch left in core; the seam removals with no CLI-name branch in core and v1 envelopes still readable (`CE-3`); the Muse, OMP and Codex packs with complete receipts from real local and EC2 runs (`CE-4`), and the Claude Code pack, the Antigravity probe, the conformance command and **`guidance/workstreams/add-cli-executor.md` as a first-class workstream + skill (`otto-add-cli-executor`)** (`CE-5`).

The next consumers are [P4](../p4-headless-runtime-and-relay-boundary/plan.md), which **imports this resolved-execution interface** (zero second `ExecutorPort`), and [`astrid-dev`](https://github.com/banodoco/astrid-dev), which drops the bespoke invocation in `ember_runner.py` for this runner (`CE-6`). A workspace that enables no executor keeps today's OMP default and loses nothing.

## Completion

- **One declared executor contract resolves and refuses exactly.** A pack at `schema = "otto-cli-executor/1"` loads, and every refusal fires: an **unknown placeholder**, a **secret name that is not a request intersected with core policy**, a **digest mismatch**, an **unknown `schema`**, a **shell string where an `argv` array is required**, a **prompt passed through argv**, a **`key_env` naming a GitHub or fleet token**, and a **`[capabilities]` flag set `true` before its probe passes**. Capabilities are inert until probed, and missing receipt values read `unknown`, never `0`.
- **One generic runner classifies every ending.** OMP, Muse, Codex and Claude Code run through the same runner with no CLI-name branch in core; `classify_executor_output` yields `success`, `quota`, `interrupted` or `uncertain` from the pack's own rules; the process group is interrupted, the grace period waited out, then SIGKILL'd; and an unclear ending after a start is `uncertain` and **not** auto-retried. Timeout, interrupt and quota fixtures pass, and existing OMP/Codex behaviour is preserved. **`packs/omp/executor.toml` is the canonical reference example**: it delivers a peer message and a check-in reminder through the **identical generic `[delivery]` envelope rail** every other pack uses, and a search finds **no OMP-specific delivery branch in core** after `CE-3`.
- **The five seams are gone.** No `if adapter_id` chain, no `DEFAULT_EXECUTOR = "omp"`, no CLI-name branch in `launch.py`, `ec2_fleet_transport.py` or `image.py`; `_ADAPTERS` is the one registry; the pack digest joins `ENVELOPE_VERSION = 2`'s frozen decision, and **v1 envelopes still redeem** without bypassing current admission policy.
- **Muse is proved with zero core diff.** A real local run **and** a real EC2 run each yield a complete receipt — pack digest, CLI version, requested and observed model, usage, exit and redacted transcript hash — with **zero core diff**; if Muse needed a core branch the card HOLDs. Claude Code passes as a pack, and **Antigravity either passes or stays disabled with a recorded reason**; and the contributor surface is worked, not just written: **`otto skills build` exposes `otto-add-cli-executor`**, an actor following only `guidance/workstreams/add-cli-executor.md` produces a valid, conformant pack modelled on the reference `packs/omp/` example — including its `[delivery]` wiring for peer messages **and** check-in reminders — and proves it with the conformance command.
- **The security, accounting, custody, delegation and parsing rulings are enforced, not narrated.** Credentials are owner-approved digests only and community packs are disabled by default; metered execution requires independently observable billing or a pre-authorized, externally enforceable maximum liability and otherwise refuses, with `unknown` kept `unknown`; resume requires the current custody generation and a session bound to the original principal, workspace and executor identity, revalidated before resume and every authoritative write; subagents require explicit permission, inherit the parent's enforceable budget and record child attribution **or** inclusive parent usage (never both additively), with incomplete coverage `partial` and unbounded delegation refused; and parsing is JSON pointers plus a closed, core-owned reducer set added only against real fixtures, with **zero executable pack logic**.
- **The joins hold and nothing doubles.** [`interoperable-packs`](../interoperable-packs/plan.md) still owns discovery, admission and pinning; this project owns only the executor schema, runner, classification and receipts; **P4 imports this resolved-execution interface with zero second `ExecutorPort`**; the OMP controller and relay remain session hosts; and `CE-6` deletes `ember_runner.py`'s bespoke invocation code after its Astrid-owned half has moved.
- **Limits.** Conformance is proved on fixtures **and** on one real local and one real EC2 Muse run; the Antigravity probe may legitimately end in "disabled with a reason" rather than a pass. `R` is not cleared by reading the diff: it is cleared by the behavioural proofs recorded in [tasks.md](tasks.md), and **`R` HOLDs if Muse needs a core branch or any pack can widen its own permissions**. Cross-repository work lands under `astrid-dev`'s own branch policy and review rules; this project writes no third-party release, package pin or workspace setting without its owner.
