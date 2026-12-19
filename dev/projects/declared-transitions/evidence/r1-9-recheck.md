# R1.9 re-check — is the recorded package identity portable?

Independent re-run of R1.9's verifier on the fleet orchestrator host
(`i-0dca88d476ef46dfc`) on 19 December 2026, against the same tag the record
names. R1.9 is merged (PR #548); this note re-runs its proof, as the lane's
"prove on the exact head" discipline requires, and does not rewrite the merged
record, which is owner-signature-gated.

## Command

```sh
python3 -m venv /tmp/r19 && /tmp/r19/bin/pip install setuptools==84.2.1 wheel==0.48.0
PYTHON=/tmp/r19/bin/python bash dev/projects/declared-transitions/evidence/r1-9-build.sh
```

## Result — content identity reproduces, container digest does not

| Fact | Expected (`r1-9-provenance.md`) | Reproduced here | Match |
| --- | --- | --- | --- |
| tag commit | `31249c4d46c88c55825c4fba2be005d4b02bbcd2` | `31249c4d…` | ✅ |
| tag tree | `287113498a9322fe536df8e1d8e30f2f23faaf5e` | `287113498a…` | ✅ |
| content identity (`dist-info/RECORD`) | `18a59884334dabecc3af79110358bc94eb62b099e8dc43645fad3ad0aa5ce09d` | `18a59884…` | ✅ |
| whole-wheel SHA-256 | `9fe7ab55091ebd5fc30fc7f9185fd74aef2326834e9231cf74eec6e02266e3d4` | `4e4ed893e95a1a6aa54b54b1bac4e86ae4da91529864e48601ac4d9a259ff491` | ❌ |

`r1-9-build.sh` prints `FAIL: whole-wheel SHA-256 is not 9fe7ab55…` and exits 1,
while its three other assertions pass. So the merged verifier is **red off its
recording host**.

## The divergence is environmental, not non-determinism

Two clean exports built back-to-back in the same venv are **byte-identical**:

```
build1=4e4ed893e95a1a6aa54b54b1bac4e86ae4da91529864e48601ac4d9a259ff491
build2=4e4ed893e95a1a6aa54b54b1bac4e86ae4da91529864e48601ac4d9a259ff491
IDENTICAL
```

## Cause

- Build interpreter: Python 3.12.3, setuptools 84.2.1, wheel 0.48.0, pip 24.0,
  `zlib` **1.3** (Ubuntu 24.04); `SOURCE_DATE_EPOCH=1700000000`, clean
  `git archive` export with `tar.umask=0022`.
- The wheel's `dist-info/RECORD` stores the SHA-256 of each member's
  **uncompressed** bytes. The whole-wheel digest additionally covers the ZIP
  container's DEFLATE stream, which the build interpreter's `zlib` produces.
  zlib 1.2.x (the recording host, most likely a 20.04/22.04 image) and zlib 1.3
  emit different deflate bytes for the same input, so the container digest moves
  while every content hash — and therefore `RECORD` — stays fixed.

## Recommendation (routed to the Lead; no record rewritten here)

Treat the **content identity (`dist-info/RECORD`)** as the portable package
identity, since it is the fact that is stable across hosts, and either:

1. **narrow the claim** in `r1-9-provenance.md` so the whole-wheel SHA-256 is
   stated as *host-pinned* (name the zlib/OS), keeping the content identity as
   the reproducible identity; or
2. **relax the assertion** in `r1-9-build.sh` so it asserts commit, tree and
   content identity — the portable proof — and prints the whole-wheel digest as
   informational.

R1.9 carries an owner signature, so this orchestrator records the finding and
routes it rather than editing the provenance record or the tag.

Reproduction: any Linux host with a different `zlib` than the recording host.
