# RS3 finding 8 — both `astrid-marketing` consumer replays

Card: `dev/projects/p3-strata-cli-and-pack-composition/tasks.md` → P3-4a.
Finding: [`rs3-round-1.md`](rs3-round-1.md) §Finding 8. Branch
`lane/p3-f8-consumer-replays`.

Finding 8's two join conditions were that no consumer replay exists (only the
abstract four-template control) and that no upgrade preview was recorded. This
directory now holds both: `rs3-f8-consumer-replay.json` is the pinned reader's
derivation for the consumer's two recorded baselines,
`tests/fixtures/p3_4a_consumer_replay/` is the consumer's own bytes, and
`tests/test_p3_4a_consumer_replay.py` requires the converted reader and the
pinned one to reproduce it field by field.

## Inputs, exactly

Consumer repository: `https://github.com/banodoco/astrid-marketing`.

| baseline | Otto release the declaration pins | declaring commits | replayed from | `otto.toml` sha256 |
| --- | --- | --- | --- | --- |
| `v0.3.0` | `2c444949cf8a691431345c2199ca7df08ca8b65c` | `1cb7edd0…`, `854d82c5…` | `1cb7edd02b7cd36f7064ddae2f3276b37e3abf36` | `4addc00c38413c9a8dc5d1660cd5fd9e1b575b9aba707c18ab7c158f54c8e22c` |
| `v0.5.0` | `31249c4d46c88c55825c4fba2be005d4b02bbcd2` | `1bb5fda7…`, `908f5799…` | `908f579920be7ebb7713527dcb038bd50b2e0c15` | `3650c576061d1fb762666af4b7d96b30929caf5f409a0e2bb50d126560ef71cc` |

The two Otto commits are Otto's own (`banodoco/otto`); the consumer commits are
where `astrid-marketing` declares them. The consumer is a hand-declared
workspace — no `[organisation]`, no `[[packs]]` — so its organisation surface
resolves through the wheel's own catalogue and nothing else.

Vendored under `tests/fixtures/p3_4a_consumer_replay/astrid-marketing-<pin>/`,
four files per baseline: `otto.toml`, the owner record
`projects/into-the-minkhole/README.md`, the intake record, and the workspace's
own adapter module `scripts/workspace.py` / `scripts/candidate_adapter.py`.
Every one of those bytes is compared with
`git show <replayed_from>:<path>` in a live clone by
`LiveConsumerTests.test_the_vendored_bytes_are_the_consumer_s_live_blobs`, so a
substituted input fails rather than replaying a workspace that is not this
consumer's.

Readers compared:

* **PK-5b** — `b98bd550:otto/templates.py` (`git show`), loaded beside this tree
  exactly as the T1 witness loads it. It holds the catalogue as a Core literal
  and takes no pack composition.
* **the conversion** — this tree's `otto/templates.py`, which resolves the same
  catalogue through the composed packs.

Both read the working tree's own resource bytes, so the comparison is the
conversion versus the reader it replaced on identical inputs.

## Commands and results

Re-derive the two witnesses (the recorder never calls the converted reader for
the consumer replay; it loads the pinned module and refuses a ref that already
carries the conversion):

```
python3 tests/record_p3_4a_pre_conversion.py --consumer --consumer-out /tmp/replay.json
python3 tests/record_p3_4a_pre_conversion.py --out /tmp/witness.json
```

Both reproduced their committed evidence **byte-for-byte** on this tree
(`diff` empty for `rs3-f8-consumer-replay.json` and `p3-4a-t1-parity.json` at
`b98bd550849519757cda30e461ecd7e48d7e2a9e`).

Replay both baselines through both readers:

```
python3 -m unittest discover -s tests -p 'test_p3_4a_consumer_replay.py' -v
```

```
Ran 17 tests in 152.285s
OK
```

(the three `LiveConsumerTests` clone `astrid-marketing` and fetch its four
declaring commits). The same command with GitHub unreachable
(`https_proxy=http://127.0.0.1:9 http_proxy=… HTTPS_PROXY=… HTTP_PROXY=…`) exits
0 in 61 s:

```
Ran 17 tests in 60.580s
OK (skipped=3)
```

The replay itself is offline and deterministic; only the "these bytes are the
live blobs" class needs the network, and it skips rather than errors.

## What the recorded evidence proves

`rs3-f8-consumer-replay.json` — for each baseline, what the **pinned** reader
derived: catalogue names, resolved selections, entry declarations and their
field sets, `workspace_files` starter digests per path, the vision-off
projection, effective guidance under three override sets (including the pin that
refuses one), `may_replace` over the declared anchors plus three unlisted ones,
`legacy_selection`, and the four complete `otto upgrade --preview` payloads.

The four preview shapes cover what finding 8 asked for:

| shape | declaration | outcome |
| --- | --- | --- |
| `as-declared` | the consumer's own file | adopt; no organisation, no changes, no inherited changes |
| `direct-pin` | `marketing@1`, the installed bundle | resolves with **no previous bytes** and `changes == []` — the direct pin skips the previous-package diff |
| `legacy-pin-without-previous` | `projects@1` | refuses (`upgrade-refused`, "predates its inherited guidance inventory; supply `--previous-package`") |
| `legacy-pin-with-previous` | `projects@1` against the `b98bd550` package bytes | organisation/manifests/resources changes, inherited changes, and exactly two effects: create `model-allocation.example.yaml`, update `otto.toml` |

`tests/test_p3_4a_consumer_replay.py` is the proof, not the witness:
`ReplayTests` replays the vendored root through **both** readers and requires
each to equal the recording field by field, and `PreviewTests` requires
`converted == pinned == recorded` for all four shapes. A witness re-recorded
from the converted code could not pass the pinned half.

## Corrections to this harness

The snapshot this branch started from failed four of its own tests:

* the preview projection carried dataclass tuples while the recording is JSON,
  so every tuple field read as a difference between the two readers (`40`
  type-only mismatches on one baseline). The projection is now normalised once,
  where it is built.
* `test_a_legacy_pin_resolves_against_the_pk_5b_previous_bytes` pinned one
  effect where the pin decides two. It now asserts the two `(state, path)`
  decisions and that the starter create has no `before`.
* `pinned_reader` loaded the pinned revision without materialising it, which
  errors in a shallow Actions checkout; it now fetches exactly that commit and
  skips when it cannot.
* the live check compared an excerpt of the facts and only `otto.toml` of the
  inputs; both now compare the full recorded surface.

## Limits

* The consumer's declared releases (`v0.3.0` `2c444949…`, `v0.5.0` `31249c4d…`)
  are **not executed**: they name the two baselines. What is compared is PK-5b
  and this tree, which is what finding 8 asks for.
* Previews run on a materialised root (declaration + the two records + the
  adapter) inside a fresh git repo, not on the whole checkout; the whole
  checkout is replayed for the catalogue, starter, guidance and replacement
  facts, at all four declaring commits.
* The witness is bound to this tree's resource bytes: moving `guidance/**` or
  `templates/**` that the digests cover requires re-deriving it with the
  recorder, exactly as for `p3-4a-t1-parity.json`.
* No `otto` CLI process is started: the replay calls
  `otto.bootstrap.workspace_setup.upgrade_workspace` with the pinned reader's
  resolution functions patched in, which is the same file and the same call
  sites the CLI reaches.

## Check scope for the vendored fixtures (orchestrator ruling, before/after)

**Before:** the fixtures sat at
`dev/projects/p3-strata-cli-and-pack-composition/evidence/rs3-f8-inputs/**`,
inside the checked `dev/` root, and `check (source)` and `check (pinned)` both
failed `otto check` with `markdown-links` ERRORs, every one inside them — for
example `projects/into-the-minkhole/README.md:28 ->
../../templates/video-production/README.md`, a link the consumer's own tree
resolves and this fixture set deliberately does not copy. The first pass
narrowed the scope at the check's own configuration instead: `dev/otto.toml`
declared

```toml
[check_policies.markdown-links]
exclude = ["projects/p3-strata-cli-and-pack-composition/evidence/rs3-f8-inputs/**"]
```

with no `files` key and no other path excluded, so `CheckPolicy.includes` left
every authored document link-checked. That worked, but `dev/otto.toml` is a
CODEOWNERS path (`@peteromallet`), so the workspace edit was itself a merge
obstacle — and these bytes are byte-verified replay fixtures, not authored
prose, so no exception is owed at all once they sit outside the checked root.

**After:** the fixtures moved verbatim to `tests/fixtures/p3_4a_consumer_replay/`
(`git mv`; the two `astrid-marketing-<pin>/` subtrees and all eight files are
byte-identical), and `tests/test_p3_4a_consumer_replay.py` reads them from
`REPO / "tests/fixtures/p3_4a_consumer_replay"`. `otto check` never walks
`tests/`, so **no `check_policies` exclusion is needed and `dev/otto.toml` is
untouched — byte-identical to `main`** (`git diff origin/main -- dev/otto.toml`
prints nothing). `cd dev && otto skills build && otto check` exits 0 with no
`markdown-links` finding (run here as
`python3 -c "from otto.cli import main; sys.exit(main())" check` with this
checkout on `PYTHONPATH`, because the worker image has no `otto` console
script), and `python3 -m unittest tests.test_p3_4a_consumer_replay -v` still
reports `Ran 17 tests` / `OK`.
