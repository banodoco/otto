# Contract — packs, bindings and Semantic PRs

[Plan](plan.md) · [Inputs](inputs.md) · [Tasks](tasks.md)

**This is `PK-1`.** It fixes the formal contract every later `PK` row consumes: the
`pack.toml` v1 schema, the `[[packs]]` selection over the three origins, the three
separate decisions (install, select, execute), the tracked-versus-gitignored `.otto/`
split, version-stamped overrides, the tracked provenance shards, the provider and
adapt protocols, Facts v1 and intent spans, the declared ordered extension point,
and the thin `Inventory` protocol with its fixture contract. It is written to be
read by `RS1` and by the author of `PK-3`, `PK-4a`, `PK-5a`, `PK-6` and `PK-11a`.

Normative words (**MUST**, **MUST NOT**, **SHOULD**, **MAY**) carry their RFC 2119
meaning. Each closed surface names its **refusal site** — the single place that
decides — and a **negative example** that MUST be refused. The contract binds the
installed Otto package at the workspace pin; it never weakens the [operating
contract](../../../guidance/operating-contract.md) or the [technical
philosophy](../../technical-philosophy.md).

## 1. The three decisions

A pack is inert data until a workspace acts on it. The mechanism keeps three
decisions apart, exactly as [invariant 7](../../technical-philosophy.md#4-nine-falsifiable-sense-check-invariants)
and §2 of the [philosophy](../../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto) require:

| # | Decision | Surface | Grants |
| --- | --- | --- | --- |
| 1 | **Install** — bytes arrive | the `wheel`, `git` or `local` origin; a `git`/`local` pack's bytes vendored under `.otto/packs/<name>/`, a `wheel` pack carried in-wheel | nothing but bytes; the `sha256` is recorded |
| 2 | **Select** — data activates | `[[packs]]` in `otto.toml` | kinds, relations, checks, views, transitions, guidance, bindings, obligations — **data only** |
| 3 | **Execute** — code runs | a named authority in ref-only `.otto/trust.toml` **and** a tamper-before-execution byte check | the pack's declared tool operations only |

`otto/bootstrap/` **wires** the selected packs; it **never grants**. Installation MUST
NOT activate a tool, check, transition, skill or pass. Selection MUST NOT authorize
executable code. A `wheel` pin alone is never execution authority, for any origin.

**Refusal site:** `otto/config.py` selection resolution (decision 2) and
`otto/tool_runner.py` trust check (decision 3).
**Negative example:** a `[[packs]]` entry selects `desloppify`; `otto tool desloppify`
MUST refuse with `untrusted tool` until a matching `.otto/trust.toml` grant exists.

## 2. `pack.toml` v1 schema

Every pack carries one `pack.toml`. The schema is **closed**: an unknown top-level
key is refused by name. The version is `version = 1`.

```toml
version = 1
id = "cost-accounting"          # stable, lowercase, matches the pack folder name
name = "Cost accounting"        # human label

# Eligibility: which host templates MAY host this pack. Declarative, distinct from
# capabilities. "*" = universal.
applies_to = ["software", "hub"]

[requires]
# Host-template capabilities the pack needs. A universal pack fails closed here
# rather than naming a template.
capabilities = ["releases", "checks", "boards"]
# Versioned packs this pack needs. Resolved and checked; NEVER auto-activated.
packs = ["delivery"]
# Declared-rule names this pack's transitions rely on. Validated at declaration
# time by `otto/declarations.py` (`PK-6`); an unknown name is refused by name, never created.
rules = ["guarded-intake"]

# --- contributions: all inert until selected (decision 2) ---
[contributes.roles.accountant]
description = "Portfolio cost reconciliation, reporting to the Chairman."

[contributes.workstreams.investigate]
source = "workstreams/investigate.md"

[[contributes.obligations]]
id = "reconcile-daily"
role = "accountant"
due = "daily"
clear = "period-reconciled"

[[contributes.checks]]
id = "freshness"
kind = "provider_call"
operation = "compare-windows"

[[contributes.tools]]
id = "reconcile"
operations = ["compare-windows", "import-snapshot"]   # declared, not a CLI passthrough

[[contributes.transitions]]
id = "admit-finding"
actor = "orchestrator"
guarded = true

[[contributes.extensions]]
point = "chairman.check-in"      # the one declared ordered extension point (§10)
step = "accountant-review"
order = 500

[[bindings]]
id = "cost-drivers"
instructions = "adapt/find-cost-drivers.md"
schema = "schemas/drivers.json"
proof = "reconciles-to-source"
```

| Key | Form | Meaning | Refusal site |
| --- | --- | --- | --- |
| `applies_to` | `"*"` or `["software", ...]` | Declarative **eligibility** — which host templates may host the pack | selection resolution |
| `requires.capabilities` | `["releases", "checks", "boards"]` | What the pack **needs** from its host template | selection resolution |
| `requires.packs` | `["delivery"]` | **Versioned** pack dependencies; resolved and checked, never auto-activated | selection resolution |
| `requires.rules` | `["guarded-intake"]` | Declared-rule names the pack's transitions rely on | declaration resolution |
| `contributes.*` | tables / arrays | Data the pack activates when selected | composition |
| `[[bindings]]` | `id`, `instructions`, `schema`, `proof` | Questions the workspace answers (§9) | binding validation |
| `[[contributes.extensions]]` | `point`, `step`, `order` | Ordered insertions into a declared hook (§10) | extension resolution |

**`applies_to` is retained as declarative eligibility, distinct from
capabilities**, so invariant 7 is preserved rather than weakened. A universal pack
names no template and fails closed on a capability its host does not provide.

**Refusal site:** `otto/pack_manifest.py` (schema load) then `otto/config.py`
(selection resolution).
**Negative example:** `requires.packs = ["delivery"]` with no compatible `delivery`
selected → refused by name (`unmet requires.packs: delivery`), never auto-activated.

## 3. `[[packs]]` selection over the three origins

`otto.toml` carries exactly one selection key, a closed array of tables. There is
**no second** `.otto/packs.toml` — `[[packs]]` is its one home.

```toml
[[packs]]
id = "delivery"          # base pack: pinned by the Otto release version
origin = "wheel"         # "wheel" | "git" | "local"
select = ["software"]    # data explicitly activated; no wildcards

[[packs]]
id = "desloppify"
origin = "git"
repo = "https://example.org/team/desloppify-pack.git"  # illustrative pack root
commit = "0f3c…"         # exact commit, never a floating ref
vendor = ".otto/packs/desloppify"
sha256 = "…"             # of the vendored tree
select = ["desloppify-triage", "sweep-coordinator"]

[[packs]]
id = "astrid-local"
origin = "local"         # the workspace's own pack; authored and owned here
path = ".otto/packs/astrid-local"
select = ["release-notes"]  # declared by this illustrative local pack
```

| Origin | Pinned by | Vendored | Overwritten by upgrade |
| --- | --- | --- | --- |
| `wheel` | Otto's own release version (`delivery` and `marketing` packs) | in-wheel | with the pin, never in place |
| `git` | its own exact commit | `.otto/packs/<name>/`, `sha256`-verified | copied; no in-place edit |
| `local` | the workspace | the workspace authors it | **never** |

Rules:

- A **floating ref** (`branch`, tag, `HEAD`) is refused — the pin MUST be an exact commit.
- A **bad digest** (vendored bytes ≠ recorded `sha256`, or a symlink/escape in the
  tree) is refused.
- A **`local` pack** needs no remote and is never overwritten by an upgrade.
- An **unselected** pack contributes nothing, even if vendored.
- No **wildcards** and no **implicit activation**: selecting a pack does not select
  its `requires.packs`.
- A **public-name collision** across Otto, packs and the workspace is refused before
  any write; the composed inventory sorts by `(kind, id)`, so declaration order is
  irrelevant.

**Refusal site:** `otto/config.py` (`[[packs]]` parse + resolution),
`otto/inventory.py` (collision).
**Negative example:** two packs both declaring `roles.accountant`; the composer MUST
refuse the collision before writing a composed inventory.

## 4. The `.otto/` namespace

`.otto/` is one reserved namespace, named by `RESERVED_NAMESPACE` in `otto/config.py`
so no record kind or declared path may claim it. It has exactly one
tracked-versus-gitignored split. The workspace's tracked `bindings/<pack>/`
answers (§9) are **outside** this namespace — a separate workspace-relative path not
covered by `RESERVED_NAMESPACE` — and appear in the table below only to share the
same split:

| Path | State | Home | Purpose |
| --- | --- | --- | --- |
| `.otto/branch-policy.toml` | tracked, authored | `otto/policies.py` | The existing branch policy. |
| `.otto/trust.toml` | tracked, authored, **ref-only** | `otto/tool_runner.py` | The tool trust grant; read only from the immutable Git OID. |
| `.otto/packs/<name>/` | tracked, authored | `otto/inventory.py` | Vendored `git` bytes and the workspace's own `local` pack. |
| `.otto/overrides/<pack>.toml` | tracked, authored | `otto/adaptations.py` | Version-stamped overrides (§5). |
| `bindings/<pack>/` | tracked, authored | `otto/adaptations.py` | The workspace's answers to a pack's binding questions (§9). |
| `.otto/provenance/<pack>/<semantic>.toml` | **tracked**, authored | `otto/adaptations.py` | The lossless per-pass provenance shards replay needs (§6). |
| `.otto/state/snapshots/` | **gitignored**, runtime | `otto/adaptations.py` | The reconstructible content-addressed cache. |

The only gitignored runtime state is the **deterministically reconstructible**
snapshot cache. The lossless historical material replay needs is **tracked** at
`.otto/provenance/`, so a pass is provable after a squash, a depth-one fork checkout
or a missing `--previous-package`.

**Refusal site:** `otto/config.py` `RESERVED_NAMESPACE`; `otto/adaptations.py` shard read.
**Negative example:** a workspace declares a record kind under `.otto/` → refused
(`path reserved`). A missing provenance shard → named integrity failure, not an empty diff.

### Trust protocol (D-1)

Execution authority is granted by `.otto/trust.toml`, read **only** from the
immutable Git OID. By the owner's **D-1** decision it lands as **two pull
requests**: an owner-approved `.otto/trust.toml` grant lands on `main` first, then
the pack pin or bump PR lands. The same-PR alternative is allowed **only** when an
owner approval binds the exact head SHA through a distinct trusted approval
verifier. A **wheel pin is never implicit execution authority**: installation
authenticates bytes, selection activates data, and execution requires the named
authority plus a tamper-before-execution byte check — for **every** origin
(`wheel`, `git`, `local`). The grant protocol's verification machinery is shared
with [`standing-permissions`](../standing-permissions/plan.md) where compatible.

## 5. Version-stamped overrides

The workspace changes a pack's data through `.otto/overrides/<pack>.toml`, never by
editing vendored bytes. Every override names its **target** and the **version it was
written against**:

```toml
[[override]]
target = "checks.freshness"
against = "cost-accounting@1.4.0"    # the pack version this was authored against
set = { tolerance_hours = 6 }
```

If the target moves between the recorded version and the selected version, the
override is a **reviewable conflict**, never a silent win for either side. A moved
target does not silently apply; it is surfaced for review.

**Refusal site:** `otto/adaptations.py` override resolution.
**Negative example:** an override pinned `against = "pack@1.4.0"` applied to
`pack@1.6.0` where the target changed → conflict raised, not applied.

## 6. Provenance shards

Replay must be provable without the pack's Git source and without a prior package.
Each accepted pass writes one **tracked, lossless** shard at
`.otto/provenance/<pack>/<semantic>.toml` recording:

- the **trusted prior state** (revision + digest),
- the **target revision**,
- an **independent approval** reference,
- the **fact values** the pass bound to,
- the **inputs each binding relied on** (so unchanged inputs mean no work).

Hashing proves bytes, never authorship: a **forged-but-rehashed** shard is refused
because the shard must bind a trusted prior state, a target revision and an
independent approval. A **missing shard** is a named integrity failure. Concurrent
disjoint PRs reconcile; two edits to one owned **span** refuse or reconcile
explicitly. Only **deterministically reconstructible** snapshots live in the
gitignored cache; everything replay needs is tracked here.

**Refusal site:** `otto/adaptations.py` (shard read + forged-shard check).
**Negative example:** a shard whose recorded digest matches its bytes but whose
approval reference is absent → refused (forged-but-rehashed).

## 7. The thin `Inventory` protocol and its fixture contract

`PK-1` freezes the **thin** `Inventory` protocol so later cards start against it,
not against the finished composer. `PK-5a` implements it in `otto/inventory.py`;
every reader (`documents.py`, `builder.py`, `templates.py`, `pipelines.py`,
`config.py`) consumes it — owned by `PK-5b`. This is also the contract `P3-2` reads
for pack-scoped `--help`.

```python
from typing import Protocol, Iterable

class Inventory(Protocol):
    """One order-independent composition over the wheel, git and local origins."""

    def packs(self) -> tuple["PackRef", ...]:
        """Selected packs, sorted by (kind, id). Ties in declaration order do not count."""

    def contributions(self, capability: str) -> tuple["Contribution", ...]:
        """Active contributions of one capability (e.g. 'checks', 'views', 'roles')."""

    def binding(self, pack: str, binding_id: str) -> "BindingDecl | None":
        """The pack's declared question; the answer lives in bindings/<pack>/."""

    def digest(self) -> str:
        """Stable digest of the composed inventory. Order-independent."""

    def refusals(self) -> tuple["Refusal", ...]:
        """Every closed-surface refusal, as (site, code, detail). Empty is the only pass."""
```

The two element types are **fixed here**, not left thin, so `PK-3`, `PK-5a` and
`PK-5b` do not each invent them: `PackRef = (kind, id, origin, version, digest)` and
`Contribution = (pack, kind, id, source)`, both compared order-independently —
`packs()` sorts by `(kind, id)` and `contributions()` by `(pack, kind, id)`. The
`refusals()` triple is `(site, code, detail)`.

**Fixture contract (frozen here).** A minimal fixture set with a fixed expected
result; `PK-3`, `PK-5a`, `PK-6` and `PK-11a` build against it:

| Fixture | Contents | Expected |
| --- | --- | --- |
| `F-base` | one `wheel` pack selecting one check and one view | one check, one view, empty refusals |
| `F-reversed` | `F-base` with `[[packs]]` reversed | **identical** `digest()` and identical refusal set |
| `F-collide` | `F-base` plus a pack declaring a colliding public name | `refusals()` non-empty (`name collision`); no write |
| `F-missing-dep` | a pack with an unmet/incompatible `requires.packs` | refused by name; dependency **not** auto-activated |
| `F-unselected` | a vendored but unselected pack | contributes nothing |

The `Inventory` protocol is **pure**: constructing it makes **zero** LLM calls and
**zero** network fetches, and the composer never re-enters itself from a reader.

**Refusal site:** `otto/inventory.py` construction.
**Negative example:** reversing `[[packs]]` in `F-base` changes the digest → contract
violation.

## 8. Provider and adapt protocols

Two ports keep I/O behind a typed boundary. Neither grants execution authority.

**Provider** — an out-of-process read behind an allowlisted env, declared, not an
arbitrary CLI passthrough:

```python
class Provider(Protocol):
    id: str
    operations: tuple[str, ...]          # declared verbs; no free-form passthrough
    def call(self, operation: str, args: "ProviderArgs", *, root: str,
             outputs: tuple[str, ...]) -> "ProviderResult": ...
```

`call` MUST run only a declared `operation` and `args`, against the declared input
`root` and the declared `outputs`, with a sanitised env (no secret reaches the
child). Otto's venv is unchanged. No ambient policy (for example a workspace
`.desloppify` directory) is read.

**Adapter** — a per-format target adapter for a Semantic PR's owned spans:

```python
class TargetAdapter(Protocol):
    format: str                          # e.g. "markdown", "toml"
    def spans(self, text: str) -> tuple["Span", ...]: ...
    def replace(self, text: str, span: "Span", body: str) -> str: ...
```

The adapter is lossless: it round-trips unchanged bytes exactly.

**Refusal site:** `otto/tool_runner.py` (provider allowlist), `otto/adaptations.py`
(adapter). **Negative example:** `otto tool reconcile -- pass-through-anything` →
refused (`operation not declared`).

## 9. Bindings — packs ask, the workspace answers

A pack declares `[[bindings]]` (§2); the workspace's **tracked** answers live in
`bindings/<pack>/`. An answer is a fact the workspace owns; a pack upgrade never
overwrites it. Changing a fact re-opens **only** the bindings whose recorded inputs
changed. A new starter file does not overwrite an answer. An answer that fails its
declared `schema` or `proof` is refused.

**Refusal site:** `otto/adaptations.py` (binding validation + input-change
detection). **Negative example:** an answer that does not validate against
`schemas/drivers.json` → refused; the prior answer is preserved.

## 10. The declared ordered extension point

A pack may insert **exactly one removable step** into a declared hook. The only
hook this contract fixes is `chairman.check-in`.

```toml
[[contributes.extensions]]
point = "chairman.check-in"
step = "accountant-review"
order = 500
```

Rules:

- A `point` that is not declared is refused; an extension **never invents a hook**.
- A duplicate `step` name is refused (`name collision`).
- `order` is a stable integer; ties are refused rather than silently ordered.
- The inserted step is **removable**: deselecting the pack removes exactly that one
  step and nothing else, **including when the workspace overrides the procedure** —
  the extension composes onto the effective procedure, not the base one.
- Packs declare inert **obligations** (`id`, `role`, `due`, `clear`) — never a
  queue or a scheduler. Comms owns line/session resolution; the runtime owns wakes
  and leases.

**Refusal site:** `otto/declarations.py` (extension resolution).
**Negative example:** two packs both inserting `step = "review"` into
`chairman.check-in` → refused; the workspace keeps the unmodified procedure.

## 11. Templates are named pack selections plus starter values

A pack MAY publish several templates. A template proposes a named selection and starter values. Keep `Core → Packs → Workspace`. Use the same manifest and contribution readers for wheel, Git and local sources. Otto ships `software` in `delivery` and `marketing` in its own pack. The current creation command is `otto new TEAM --template software`. The pinned declaration uses `[organisation]` with `name`, `version` and `sha256`.

### Upgrade requirements for PK-19 through PK-28

The following extends the acceptance contract. The [reproductions](inputs.md#workspace-upgrades-and-manual-edits) show where current builds still fall short.

- **Identity.** Record the publishing pack and origin, template name, author-declared version, exact source revision and resolved catalogue digest. Keep the existing declaration and pack pins as the source of truth. The manifest schema number, engine commit, template version and optional pack revisions are separate. A local source needs recoverable workspace history and a digest. A template MAY retain its version across compatible fixes. Compare target content and publisher identity even when versions match. The section 5 version stamp alone cannot clear a changed, renamed or masked target. Invalidate outdated approval before applying. Increment the template version for a breaking change to required inputs, defaults or ownership. Require a reviewed migration or stay pinned. Never infer compatibility by sorting Git hashes.
- **Selection.** Show the preset and companions before creation. Persist accepted contributions with unambiguous pack, kind and ID. Translate old selections against the verified old content. If an omitted or empty selection meant all, preserve exactly that old set, including the empty case. Never interpret it as consent to future additions. An ambiguous bare ID MUST be resolved explicitly or refused. Inventory the previously effective bindings too, including bindings coupled to selected contributions outside the old ID list. Preserve existing answers and review state. Unselected bindings, hooks, tools and obligations MUST stay inactive. A new recommendation is opt-in. Creation, preview and every effective reader MUST agree.
- **Ownership.** Operational defaults follow the accepted pin. Seed records become editable on creation. Workspace answers, Markdown, code, tests, local packs and historic records stay with the team. Ordinary local edits require no pack manifest or Semantic PR. Apply [manual reconciliation](reconcile-workspace.md) to uncertain ownership, conflicting instructions, hidden changes or detached copies. Protect earlier text and evidence during removal.
- **Selection and upgrade refusal.** The composer MUST reject missing or incompatible dependencies, capabilities or unavailable sources, conflicting declarations and ambiguous targets before writes. The upgrade planner MUST verify prior content, compare effective results and reject drift since preview. A missing prior digest, a new duty sharing an active role's name, or a stale override cannot advance silently. Recheck executable grants independently under section 4. A changed pin never grants execution.

## 12. Facts v1 and intent spans

A Semantic PR carries **Facts v1** and **intent spans**:

- A generated, byte-checked `<!-- otto-facts:start -->` block lists the upstream
  diff, every changed target and every stale target left unchanged.
- An **intent span** is an owned region of a target file, recorded in the tracked
  provenance shard. A foreign-span edit is refused; a shard transition on a
  non-adaptation PR is refused.
- The independent `review` route signs off on the **chunk digest** and the **Facts
  digest**. A false fact branch fails; an out-of-target edit fails.

**Refusal site:** `otto/checks.py` (`packs-isolation`, `adapt-facts`).
**Negative example:** an adaptation PR editing a span it does not own → refused
(`foreign-span edit`).

## 13. The finding-to-card lifecycle

A selected pack reader normalises pinned structured output into **read-only finding
records**. Only a **guarded Otto intake transition** admits findings to the
six-column `tasks.md` table.

- Intake binds the **full source identity** (repository + detector, namespaced) to a
  **stable Otto task ID** on the card or its linked evidence.
- Scope, dependencies, route, human edits, claims and proof are preserved on replay.
- **Ambiguous matches are refused** and write nothing; **recurrence** is
  re-triaged against the original card, never a new tick.
- A duplicate merge receipt does not advance a cadence; the **fourth distinct**
  merge raises exactly one comparison obligation.
- A missing finding never ticks a card. `otto task queue` alone dispatches; engine
  `plan`, `next`, `plan.json`, triage and commit tracking neither order work nor
  post progress.

**Refusal site:** `otto/declarations.py` (guarded intake transition).
**Negative example:** two cards match a finding's source identity → refused without
writing; the human resolves the match.

## 14. Refusal catalogue

Every closed surface names its one refusal site and a negative example. A surface
with no entry here is **not** closed and MUST NOT be presented as if it were.

| Closed surface | Refusal site | Negative example (must refuse) |
| --- | --- | --- |
| Unknown `pack.toml` key | `pack_manifest.py` load | `foo = 1` at top level |
| Missing/incompatible `requires.packs` | selection resolution | `requires.packs=["delivery"]`, none compatible |
| Missing `requires.capabilities` | selection resolution | pack needs `boards`, host lacks it |
| Unknown `requires.rules` name | `declarations.py` | `rules = ["made-up"]`, host exports no such rule |
| `applies_to` mismatch | selection resolution | `applies_to=["hub"]` hosted by `software` |
| Floating ref | `[[packs]]` parse | `branch = "main"` |
| Bad digest / symlink / escape | vendoring | vendored bytes ≠ recorded `sha256` |
| Public-name collision | `inventory.py` | two packs declare `roles.accountant` |
| Reserved `.otto/` path | `config.py` `RESERVED_NAMESPACE` | a record kind under `.otto/` |
| Untrusted execution | `tool_runner.py` | `otto tool` with no `.otto/trust.toml` grant |
| Undeclared tool operation | `tool_runner.py` | `-- pass-through` not in `operations` |
| Override target moved | `adaptations.py` | `against` version ≠ target shape |
| Missing provenance shard | `adaptations.py` | shard absent → named integrity failure |
| Forged-but-rehashed shard | `adaptations.py` | digest matches, approval absent |
| Binding fails schema/proof | `adaptations.py` | answer ≠ `schemas/*.json` |
| Undeclared extension point | `declarations.py` | `point = "made-up"` |
| Duplicate extension step | `declarations.py` | two packs insert `review` |
| Ambiguous finding match | guarded intake | two cards match one finding |
| Foreign-span edit | `checks.py` | adaptation edits an unowned span |
| Wildcard selection | selection resolution | `select = ["*"]` |
| Template with no pack selection | `config.py` organisation lowering | `name = "made-up"` under `[organisation]` with no matching contribution |
| Extension `order` tie | `declarations.py` | two steps both at `order = 500` |
| Shard transition off an adaptation PR | `checks.py` (`packs-isolation`) | a shard flips on a PR with no adaptation trigger |
| Edited/forged Facts block | `checks.py` (`adapt-facts`) | `<!-- otto-facts:start -->` bytes ≠ the recorded Facts digest |
| False fact branch | `checks.py` (`adapt-facts`) | the Facts block asserts a branch the chunk digest contradicts |
| Out-of-target edit | `checks.py` (`packs-isolation`) | a PR edits a file outside its declared targets |
| Span conflict on one owned span | `adaptations.py` | two passes edit the same intent span |
| Absent role binding | `declarations.py` | an obligation names role `auditor`, never contributed |
| Duplicate schedule identity | `adaptations.py` | two obligations share one `(id, role, due)` identity |

## 15. Accounting example (required)

`packs/cost-accounting/` is the required contract example. It exercises role
contribution, a check-in extension and scheduled work as one reversible adoption:

```toml
version = 1
id = "cost-accounting"
applies_to = ["software", "hub"]
[requires]
capabilities = ["releases", "checks", "boards"]
packs = ["delivery"]

[contributes.roles.accountant]
description = "Portfolio cost reconciliation, reporting to the Chairman."

[[contributes.obligations]]
id = "reconcile-daily"
role = "accountant"
due = "daily"
clear = "period-reconciled"
[[contributes.obligations]]
id = "review-weekly"
role = "accountant"
due = "weekly"
clear = "week-reviewed"

[[contributes.extensions]]
point = "chairman.check-in"
step = "accountant-review"
order = 500

[[contributes.tools]]
id = "reconcile"
operations = ["compare-windows", "import-snapshot"]

[[contributes.checks]]
id = "freshness"
kind = "provider_call"
operation = "compare-windows"

[[bindings]]
id = "cost-drivers"
instructions = "adapt/find-cost-drivers.md"
schema = "schemas/drivers.json"
proof = "reconciles-to-source"
```

Per [Plan](plan.md) and [Inputs](inputs.md), the example MUST yield, from one pack
bound to **two unlike fixture workspaces** (a monorepo-shaped multi-role Hub and a
solo repo), two different **true** answers out of `bindings/cost-accounting/`. It
MUST produce exactly **one** Accountant role, **exactly one removable** Chairman
check-in step (even when the workspace overrides the procedure), and **one
obligation per due period**. A workspace that selects only receipt capture MUST
**never** schedule a second portfolio Accountant. Adding the pack without selection
changes nothing; deselecting stops future obligations and removes only owned changes
while retaining evidence and open investigations. Schedule identity (`id`),
responsible role, period (`due`) and required host capabilities
(`requires.capabilities`) are declared in the manifest and the obligation (§10);
the check-in **procedure** is the host procedure the §10 extension composes onto
(not a manifest key), and the **time zone** belongs to the separate host schedule
binding. The existing host planner accepts hourly slots only, so `PK-17` proves a
period-aware due rule against authorized wakes or extends the planner — never
silently substituting hourly work. No live collection, timer installation,
credential or
publication is granted by this example.

## 16. What this contract does not decide

Deliberately left to later rows or to the owner: the settled form of the
`semantic-prs/` grammar (`PK-12`), the release-gate wiring (`PK-9b`), the
Desloppify pack contents (`PK-14`), adoption and publication (owner only), and
`PK-16` in `astrid-dev` (Astrid authorizes it separately). Nothing here authorizes
spend, credentials, timers, a live Hub pin or publication.
