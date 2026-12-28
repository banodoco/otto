# P3-4a — a workspace template is a pack selection with starter values

Card: `dev/projects/p3-strata-cli-and-pack-composition/tasks.md` → P3-4a.
Branch: `lane/p3-4a-template-to-pack`.

## What changed

`OrganisationTemplate` (`software`, `hub`, `marketing`, `projects`) was a Core
literal: `_SOFTWARE_V1`/`_SOFTWARE_REPLACEABLE`/`_PROJECTS_V1`/`_HUB_V1`/
`_MARKETING_V1` lived in `otto/templates.py`, and one `if selection.name ==
"software"` branch in `workspace_files` projected the software starter set.

Now each template is a **declaration in the pack that ships it**, under the
existing contribution table:

| template | pack | wheel bytes |
| --- | --- | --- |
| `software` | `otto/packs/delivery` | `templates/delivery/**` |
| `hub` | `otto/packs/delivery` | — |
| `projects` | `otto/packs/guidance` | — |
| `marketing` | `otto/packs/marketing` | — |

```toml
[contributes.organisation_templates.software]
version = "1"
project_templates = ["standard", "loop"]
starter_paths = [...]
documents = ["templates/delivery/**/*.md"]
replaceable = [...]
# declarations / copies / seeds / appends name the workspace's own files
```

Core keeps no list: `organisation_templates(*packs)` reads the packs through
`otto/pack_manifest.load_pack` — **the one loader** (`PK-5a`/`PK-5b`) — and
`ORGANISATION_CATALOGUE` is derived from that walk at import. `organisation_bundle(name, packs=[...])`
layers a caller's composed pack directories over the wheel's own, so a `git` or
`local` pack a workspace selects ships a workspace template with no Core change
(`tests/test_p3_4a_template_to_pack.py::ThirdPartyPackTests`). Declared paths
resolve pack-first, then against the wheel's resource root, so a pack that ships
its own bytes wins for its own template only.

## Why the contribution table, not a new manifest key

The manifest schema is closed and `contributes.<kind>` is the existing inert-data
seam for "this pack contributes an artefact the engine reads". A second
top-level key would be a second convention for the same idea, and `PK-14`/`PK-17`
own the repo-root `packs/` layout; `otto/packs/<id>` remains the shipped
collection.

## Parity gate (T1)

`dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-4a-t1-parity.json`
records the pre-conversion facts (selections, resource digests, entry fields,
`workspace_files` starter bytes, resolved settings, `may_replace`, legacy pins).
`tests/test_p3_4a_template_to_pack.py` replays them: **0 mismatches** — the
selection digests, the 31/25/19/19 starter files, the effective guidance under
overrides (including which override a pin refuses) and the replaceable answers
are byte-identical.

The witness is re-derived, never hand-edited, by
`tests/record_p3_4a_pre_conversion.py`: it loads the **pre-conversion** reader
from a pinned revision (`git show b98bd550:otto/templates.py`) and runs it over
the working tree's own resource bytes. Merging that `main` moved the bytes under
`guidance/**` and `templates/**` the digests cover, so re-deriving on the merged
tree keeps the comparison a proof — the converted code is compared against the
reader it replaced, on identical inputs — instead of a tautology re-recorded
from the converted code. The generator reproduced the original witness
byte-for-byte when run at the branch base, the check that it re-records the same
facts and not a new set. A fresh `otto new --template <name>` writes exactly the
projection for every non-view path, and the views pass still owns `README.md`.

Direct-pin skipping is unchanged: a pin naming the installed bundle resolves
both ends of `otto upgrade` without `--previous-package`, while `projects@1` —
whose digest omits its inherited inventory — still cannot be certified that way
(`UpgradePreviewTests`).

## Strata DAG

`otto/templates.py` → `otto/pack_manifest.py` is `engine → engine`: one new
same-stratum import edge, no new cycle; `tests/test_strata_dag.py` keeps its
SCC count and stale-entry baseline.

## Not done / open

- **No astrid-marketing checkout on this host** (`/home/ec2-user` holds only
  `astrid/astrid-dev`, `astrid/astrid-dev.release`, `astrid/astrid-releases`), so
  the third-party *Git* replay was not run. A replay needs a workspace whose
  `otto.toml` selects such a pack; `compose_workspace(...).packs` then feeds
  `organisation_bundle(..., packs=[...])`. `ThirdPartyPackTests` covers the same
  path with a `local` pack.
- `otto/cli/__init__.py` (`_upgrade_bundles`) and `otto/config.py` still pass no
  composed packs when they resolve a template; a workspace-selected pack's
  template is therefore only reachable for callers that thread `packs`. Both
  files are outside this card's custody boundary.
