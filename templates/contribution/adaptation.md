Project: REPLACE_WITH_CANONICAL_WORKSPACE_RELATIVE_PROJECT_RECORD
Pack: REPLACE_WITH_CANONICAL_PACK_ID
Pass: REPLACE_WITH_CANONICAL_SEMANTIC_PASS_ID
Review request: adaptation

## Adaptation PR — one pass, one record, one proof of scope

One pass, one pull request. An adaptation PR carries the record of a single pack pass: the generated Facts v1 block, the intent spans it owns and the one trigger that opened it. The pass writes that record once, through `otto.adaptations.record`, and the merge-time proof of scope is read back from it — never asserted in prose, never reconstructed from memory.

| Carried | Written to | Proved by |
| --- | --- | --- |
| Facts v1 block | `semantic-prs/<pack>/<semantic>.md` | the `adapt-facts` check (`pr`) |
| Intent spans | `.otto/provenance/<pack>/<semantic>.toml` | the `packs-isolation` check (`pr`) |
| Facts digest | the shard's `facts` fact | the `adapt-facts` check (`pr`) |
| Chunk digest | the shard's `chunk` fact | the `adapt-facts` check (`pr`) |

Both checks are `pr` checks: run them the way the repository runs every pull request, with the base revision named.

```
otto check --base REPLACE_WITH_THE_BASE_REVISION
```

**1. One trigger.** The shard records exactly the trigger that opened this pass — `select`, `update`, `base`, `fact`, `binding`, `remove`, `drift` or `history`. A shard that flips with no trigger is a shard transition on a non-adaptation PR, and the `packs-isolation` check refuses it. `REPLACE_WITH_THE_TRIGGER` `[ ] author` `[ ] reviewer`

**2. Declared targets only.** The PR touches its declared targets, its tracked shard and its Semantic PR document, and nothing else. The `packs-isolation` check refuses any other file by name, including the pin, the vendor tree and the generated views, which belong to a pin PR. `[ ] author` `[ ] reviewer`

**3. Owned spans only.** Inside a declared target, every changed region is an intent span this pass owns; an edit outside every owned span is refused as a foreign-span edit. An honest edit that needs a new region records a new span rather than widening an old one. `[ ] author` `[ ] reviewer`

**4. Byte-checked Facts.** The Facts block is generated, not written by hand. `record` derives the changed targets from the owned spans and the chunk digest from the bytes on disk, so a block whose bytes no longer hash to the shard's recorded Facts digest — or that asserts a chunk the tree contradicts — is refused by the `adapt-facts` check. Regenerate rather than edit. `[ ] author` `[ ] reviewer`

**5. Independent sign-off.** The `review` route signs the chunk digest and the Facts digest; it is not the pass's own route. Record the ACCEPT and its digests here: `REPLACE_WITH_THE_REVIEW_RECORD` `[ ] author` `[ ] reviewer`

**6. Unwind over delete.** Retiring or removing the adaptation releases only spans already unwound: human prose and sibling-pack spans survive, and the retirement runs through the one multi-file transaction rather than a second commit engine. `[ ] author` `[ ] reviewer`

The record is the PR's own; the checks are Otto's. Do not hand-edit the generated block, the shard or the packet digest to make a check pass — a forge that rehashes still fails the independent route, and hashing proves bytes, never authorship.
