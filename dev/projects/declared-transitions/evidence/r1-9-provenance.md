# Package provenance record, 0.5.0

Record that closes **R1.9** (package provenance and candidate CI). The Lead's
ruling of 14 December ([#174, 7714850594](https://github.com/banodoco/otto/issues/174#issuecomment-7714850594))
places it in the D1 handover; its template was committed as PR
[#390](https://github.com/banodoco/otto/pull/390). The `v0.5.0` tag is cut, so
the fields below are claims.

The record binds three identities to one another: the commit the package is
built from, the tree that commit contains, and the wheel that is built from it.
DT-7 then repeats each consumer proof on the released wheel.

## The record

| Field | Value |
| --- | --- |
| Source repository | `banodoco/otto` |
| Source commit | `31249c4d46c88c55825c4fba2be005d4b02bbcd2` — `Merge pull request #399 from banodoco/project/declared-transitions` ([PR #399](https://github.com/banodoco/otto/pull/399), merged 2026-12-15T09:53:02Z) |
| Tree | `287113498a9322fe536df8e1d8e30f2f23faaf5e` (`git rev-parse v0.5.0^{commit}^{tree}`) |
| Package tag | `v0.5.0`, annotated tag object `bbeef755593fe36a27c5ec94d08288b82b8fa4d5`, tagger 2026-12-15T13:07:00Z, peeling to the source commit |
| Wheel file name | `banodoco_otto-0.5.0-py3-none-any.whl` |
| Wheel SHA-256 | `9fe7ab55091ebd5fc30fc7f9185fd74aef2326834e9231cf74eec6e02266e3d4` |
| Wheel content identity | SHA-256 of the wheel-internal `banodoco_otto-0.5.0.dist-info/RECORD`: `18a59884334dabecc3af79110358bc94eb62b099e8dc43645fad3ad0aa5ce09d` |
| Build command | `SOURCE_DATE_EPOCH=1700000000 python -m pip wheel --no-deps --no-build-isolation -w "$OUT" .`, run in a clean export `git -c tar.umask=0022 archive v0.5.0 \| tar -x -C "$SRC"` |
| Build toolchain | `setuptools` 84.2.1, `wheel` 0.48.0; verified on Python 3.12.3 and 3.13.18 |
| CI at the source commit | `Tests` run [49512455101](https://github.com/banodoco/otto/actions/runs/49512455101) — success; `dev workspace` run [49512455105](https://github.com/banodoco/otto/actions/runs/49512455105) — success; `Push on main` run [49512453629](https://github.com/banodoco/otto/actions/runs/49512453629) — success; `Otto release tag version` run [49547114599](https://github.com/banodoco/otto/actions/runs/49547114599) — success on tag `v0.5.0` |
| Build host and time | `ip-172-31-14-206` (EC2 `i-0dca88d476ef46dfc`), 2026-12-19T01:10Z |

## What the record must show

- **The tag is at the source commit.** `git rev-parse v0.5.0^{commit}` is
  `31249c4d46c88c55825c4fba2be005d4b02bbcd2`, equal to the source commit. The
  annotated tag object `bbeef755…` peels to it. **Met.**
- **CI ran at that commit.** `Tests` run 49512455101 passed on `31249c4d`, with
  `dev workspace` and `Push on main` green on the same commit. A run at any
  other commit does not close R1.9. **Met.**
- **The wheel is built from that commit.** Rebuilding `v0.5.0` from a clean
  export by the build command above yields a wheel whose SHA-256 is
  `9fe7ab55…`, with content identity `18a59884…`. Reproduced from four fresh
  exports across two interpreters; see Verification. **Met.**
- **The consumers ran on this wheel.** Astrid Marketing's pinned landing
  (banodoco/astrid-marketing#29) proved and merged on this exact wheel digest
  ([`dt-7-landing.md`](dt-7-landing.md), [`dt-7-recovery.json`](dt-7-recovery.json)
  `smoke_results_on_released_wheel.wheel_sha256_used`). **Partly met, with a
  named remaining claim:** astrid-dev's pinned smoke was stopped on a real
  failure and is DT-7.1's scope, not this record's.

The record's build-input claim is the released identity itself: `v0.5.0` is the
merge of `project/declared-transitions` into main (`#399`), and the reviewed
candidate `c564c49…` is its ancestor, with only the accepted R-finding fixes
(R1.1, R1.2, R1.5, R1.6, DT-S.1) between them. So the packaged tree is the
reviewed candidate plus the accepted corrections, and the repository suite that
names its head is run 49512455101.

## Verification (lane-attested, 19 December 2026)

Run by `transitions-dispatch-orchestrator` on an isolated host (`ip-172-31-14-206`),
from a fresh clone of `banodoco/otto`; nothing was published.

```sh
TAG_SHA=31249c4d46c88c55825c4fba2be005d4b02bbcd2
SRC="$(mktemp -d)"; OUT="$(mktemp -d)"
git -c tar.umask=0022 archive "$TAG_SHA" | tar -x -C "$SRC"
( cd "$SRC" && umask 022 && SOURCE_DATE_EPOCH=1700000000 \
    python -m pip wheel --no-deps --no-build-isolation -w "$OUT" . )
sha256sum "$OUT"/banodoco_otto-0.5.0-py3-none-any.whl
unzip -p "$OUT"/banodoco_otto-0.5.0-py3-none-any.whl '*.dist-info/RECORD' | sha256sum
```

Results:

| Check | Result |
| --- | --- |
| Whole-wheel SHA-256 | `9fe7ab55…` — four fresh exports, identical every time |
| Content identity (`RECORD`) | `18a59884…` |
| Builders tried | Python 3.12.3 and Python 3.13.18, setuptools 84.2.1, wheel 0.48.0 — identical wheel |
| Clean install smoke | `pip install --no-index --no-deps` into a fresh venv → `otto --version` prints `otto 0.5.0` |
| Installed `RECORD` (one install) | `8972bd0a9862e8faeb428216ed8106ceb6c39deba4d8ddd05e225ed26115d363` |

**Reproducibility note.** The whole-wheel digest is stable for the recorded
`SOURCE_DATE_EPOCH`, the exported file modes (`0644`/`0755`) and the setuptools
version, and only for a *clean* export. Building twice in a source directory
that already holds a `banodoco_otto.egg-info/` or a `build/` from a prior
in-place build changes the digest, because setuptools reads the stale tree; the
recorded command therefore exports to a fresh directory each time. This matches
[RELEASING.md](../../../../RELEASING.md#package-identities).

A re-runnable form of this check is in [`r1-9-build.sh`](r1-9-build.sh).

Signed, at the tag, by the owner.
