# A private day across workspaces

Use `otto.dated_portfolio.portfolio` to combine **explicitly selected local
sources for one audience**. Each source approves its own display labels, keys
and dates. Reading this view cannot accept work, dispatch an agent, resolve a
foreign dependency or change a source. The [local contract](dated-work-contract.md)
covers those boundaries. A time snapshot or another portfolio cannot be an input.

## Rehearse an owner agenda

Use a private temporary directory with a copy of the fictional
[Lantern walk workspace](../examples/dated-work/README.md) at `studio/`.
Keep registries and grants private. They contain real names and locations when
used outside this example. The hashes below are placeholders. Calculate them
locally from the exact selected files, including line endings.

**1. Select the records.** Starting in that private directory, the following
expression gives the input revision for this selection. It includes `otto.toml`,
both companions and their Markdown sources. Keep the raw bundle local.

```python
from pathlib import Path
from otto.dated_source import read_sources

paths = ["documents/commitments.toml", "projects/launch/commitments.toml"]
revision = read_sources(Path("studio"), paths)["revision"]
```

**2. Specify what can leave the source.** In
`studio/.dated-grants/owner.toml`, substitute that revision for
`INPUT_REVISION`. The two records are needed for local evaluation. Only one
question and its deadline are permitted in this view.

```toml
schema = "otto.dated-grant.v1"
workspace = "studio"
audience = "owner"
actor = "person:owner"
alias = "desk"
revision = "INPUT_REVISION"
observed_at = "2027-01-11T08:30:00Z"
expires_at = "2027-01-11T11:00:00Z"
paths = ["documents/commitments.toml", "projects/launch/commitments.toml"]

[[item]]
ref = "studio::document:brief::A"
id = "opening"
summary = "Choose an opening"
fields = ["state", "deadline"]
```

**3. Pin the approved grant.** Calculate the lowercase hexadecimal SHA-256
of the reviewed grant itself. Include every byte. Put that value in place of
`GRANT_DIGEST` in the private `registry.toml` beside `studio/`.

```python
from hashlib import sha256

grant_digest = sha256(Path("studio/.dated-grants/owner.toml").read_bytes()).hexdigest()
```

```toml
schema = "otto.dated-registry.v1"
audience = "owner"
actor = "person:owner"
max_age_seconds = 3600

[[source]]
workspace = "studio"
root = "studio"
parents = []
grant_sha256 = "GRANT_DIGEST"
```

**4. Inspect the synthetic day.** The fixture fixes the trusted clock. In a
live host, omit `observed_at` to use current UTC. A viewer may choose `at` and
`zone`. Keep control of the audience, registry, roots and observation clock
with the trusted host. An audience string is only a selector. The host must
authenticate the viewer and keep access to source files restricted.

```python
from otto.dated_portfolio import portfolio

day = portfolio(Path("registry.toml"), at="2027-01-11T09:00:00Z", zone="UTC",
                audience="owner", observed_at="2027-01-11T09:00:00Z")
```

The result has `partial = false`, `dispatch = false` and one visible entry.

```json
{"workspace":"desk","id":"opening","summary":"Choose an opening","state":"proposed","deadline":"2027-01-11T10:00:00Z","date_flags":["today"]}
```

For a registry with currently valid grants, use
`otto work portfolio registry.toml --audience owner --zone UTC`.
Add `--json` for structured output or `--week 2027-01-11` for a seven-day
index. The CLI always checks grants against the current clock. Changing
`--at` or `--day` cannot activate the fixed example grant outside its window.

## Plan tomorrow across a collection

The existing registry also works with `otto plan`. To share planning details,
the source owner can change the **grant** schema above to
`otto.dated-grant.v2`, keep the registry at `otto.dated-registry.v1` and
replace the example item with this one.

~~~toml
[[item]]
ref = "studio::document:brief::A"
id = "opening"
summary = "Choose an opening"
initiative = "winter"
project = "edition"
block = "proofs"
fields = ["state", "deadline", "kind", "priority"]
~~~

The three grouping labels are optional public aliases in lowercase kebab
case. They group visible rows without granting access to related work.
`kind` distinguishes tasks, requests, blocks and whole records. `priority`
shares the effective rank when set, without its origin. Each field needs
explicit approval per item.
Existing v1 grants keep their original scope. Older readers omit v2 sources
and report partial coverage.

Use the reviewed source revision and current approval window. Recompute
the grant digest in step 3 after any edit. With a matching actor already
bound in the registry and grants, try this from the registry directory.

~~~sh
otto plan tomorrow --collection registry.toml --audience owner \
  --actor person:owner --zone UTC --org desk --project edition --sort priority
~~~

Add `--json` for an agent. The actor must match the registry exactly.
Filters use only granted values. A deadline without a shared kind may
belong to a whole project or block. Check `partial` before treating an
empty result as evidence of a clear day.

## Extend the selection safely

- Each additional `[[source]]` names a unique local workspace, a unique
  registry-relative directory and the precise digest of its grant for this
  audience. Use `root = "."` to include work owned beside the registry once.
  Supply a grant there too. Paths must stay inside their own workspace.
  Symlinks, linked control files, upward traversal and nested child inputs
  selected as local work are refused.
- Optional `parents` lists registered workspace names. Unknown parents,
  duplicates and cycles invalidate the registry. A source with two parents
  appears once. Moving it between parents changes no grant. Explicit flat
  selection also works. A parent relationship alone confers no rights.
- For a personal agenda use the same typed `actor` in the registry and each
  grant. It filters approved keys by effective next actor, using `next_actor`
  then `assignee`. Follow-up ownership alone never includes a row. A separate
  audience needs its own registry and source grants. Omit `actor` on both
  sides for an explicitly selected list across actors.
- Use lowercase kebab-case audience and alias names. Each `[[item]]` names
  one exact source key, a unique display ID within that source, a reviewed
  single-line label and `state` plus any permitted dates from `plan_day`,
  `target`, `deadline`, `not_before` and `check_at`. An explicit `item = []`
  shares nothing. No wildcard or fallback title exists. Choose neutral labels
  without private content. A label is displayed exactly as approved.
- A civil deadline, target, start or check also needs `source_zone` in that
  item's approved fields to resolve its time. Grant it only if the IANA zone
  may be visible with that civil date. Without it the day label is retained
  and time flags say `unresolved_time`. An instant with an explicit offset
  and a literal `plan_day` need no source zone. A zone alone is never exported.
- Rows sort by public workspace alias and ID. Flags use only approved dates.
  A withheld start can leave an item waiting without revealing when it opens.
  The view contains no dependency graph, raw paths, receipts, actor names,
  per-source diagnostics or counts of hidden work.

## Freshness and failure

The trusted observation must be at or after the grant observation, strictly
before expiry and younger than `max_age_seconds`. Browsing another date never
changes that test. The status of each visible item is evaluated at the trusted
`observed_at`. Only approved date fields respond to the display instant `at`
and display zone. Browsing a day cannot probe a hidden start or the instant
when a private prerequisite received an answer. Historical status would
require separately authorised historical data.

Each read checks the grant, audience, current input revision and exact
selection again. A changed grant needs a new reviewed digest. Changed source
bytes need a fresh grant for the new revision. Removing the grant withdraws
access on refresh. Sources are rechecked individually. A revocation racing
the final read may take effect at the next refresh. Recheck at the source
before making any decision. No results are cached here. Keep prior exports private.

An invalid registry or request fails as a whole. A missing, denied, expired,
incompatible or changed source leaves other permitted rows intact. Colliding
public workspace aliases are withheld together. `partial = true` signals a
coverage gap without naming its cause. An empty partial result cannot establish
an empty day. Even a complete result covers only the approved selection.
