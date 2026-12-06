# Releasing Otto

A package release is an immutable Git tag for the Otto source/distribution; an organizational release may require several package milestones. Use the selected release's qualification and authorized publication decision. A tag or version alone is not qualification.

## Prepare a candidate

1. Agree the exact proposed package version and candidate scope with the release lead. In a bounded reviewed change, update the literal __version__ in otto/__init__.py and the README install example together. Do not change any consumer pin as a side effect. Keep the existing tag/version pair immutable.
2. Run the applicable source checks and declared independent reviews. Merge by the repository's normal accepted contribution route. Reverify the exact merged commit and tree; do not tag an earlier branch or an unreviewed tree.
3. Build the candidate wheel from that exact clean commit as in [Package identities](#package-identities) and record its content identity, its whole-wheel SHA-256 with the `SOURCE_DATE_EPOCH` and toolchain used, and the commit/tree. In a separate clean environment install that exact artifact, record the installed RECORD digest as evidence of that one install, with import origin, version, actual checks and venue. Reconcile the current planning source and required gate claims. A source build or version string is not an installation or released-artifact receipt.
4. Hand the owner or actual authorized release delegate the exact commit/tree, proposed v-prefixed tag, version, artifact/install identities, planning source, qualified evidence and remaining claims. Name the old consumer pin, proposed new pin and receiver. Obtain the actual publication decision at the applicable gate; a qualified candidate alone authorizes no tag or pin.

## Package identities

Build the wheel with `SOURCE_DATE_EPOCH` set to the commit time of the exact commit to be tagged, from source files with ordinary `0644`/`0755` modes, using a recorded toolchain:

~~~sh
export SOURCE_DATE_EPOCH="$(git log -1 --format=%ct "$CANDIDATE_SHA")"
SRC="$(mktemp -d)"; OUT="$(mktemp -d)"
git -c tar.umask=0022 archive "$CANDIDATE_SHA" | tar -x -C "$SRC"
(cd "$SRC" && python -m pip wheel --no-deps --no-build-isolation -w "$OUT" .)
unzip -p "$OUT"/banodoco_otto-*.whl '*.dist-info/RECORD' | sha256sum   # content identity
sha256sum "$OUT"/banodoco_otto-*.whl                                    # whole-wheel SHA-256
python -c 'import sys, setuptools; print(sys.version.split()[0], setuptools.__version__)'
~~~

- **Content identity:** the SHA-256 of the wheel-internal `*.dist-info/RECORD` file. It lists the digest and size of every file in the wheel, and does not depend on build time, file modes or install location. The build backend writes its version into `dist-info/WHEEL`, so record the setuptools version with it and build with that version. Between setuptools 80.9.0 and 84.2.1 only that line differed; other versions may also change `METADATA`.
- **Whole-wheel SHA-256:** reproducible only for the same `SOURCE_DATE_EPOCH`, source file modes and toolchain. Record it only together with the `SOURCE_DATE_EPOCH` used. Without `SOURCE_DATE_EPOCH`, two builds of one commit differ.
- **Installed RECORD:** the site-packages `*.dist-info/RECORD` also covers the `bin/otto` script, whose shebang names the venv, and `direct_url.json`, which names the install source. It is evidence of one install in one venv, not a cross-machine identity.
- **Consumers installing from the git tag** do not match a whole-wheel SHA-256 built elsewhere. They build the tag themselves with `SOURCE_DATE_EPOCH` set to the tagged commit's time and the recorded setuptools, for example `python -m pip wheel --no-deps --no-build-isolation -w "$OUT" "git+https://github.com/banodoco/otto@$TAG"`, and verify the wheel-internal RECORD digest of that build against the recorded content identity.

The setup preview's `resources_sha256` and preview ID bind the absolute install path and the installed RECORD, so they identify one install, not a package. Packaged guidance identity is each document's `content_sha256` (`otto guidance list --json`).

## Publish only with the recorded decision

From the exact accepted checkout, an authorized publisher uses the following preflight. The variables must come from the recorded decision, not a guessed next version.

~~~sh
git status --porcelain
git rev-parse HEAD HEAD^{tree}
python3 scripts/check_release_version.py "$TAG"
git ls-remote --tags origin "refs/tags/$TAG" "refs/tags/$TAG^{}"
~~~

Require an empty status, exact accepted commit/tree, passing version check and a successful remote query showing the proposed tag absent. If the tag exists, never move it: stop and reconcile the existing immutable identity or obtain a new version decision. After independently confirming the exact local and remote refs and authority, the authorized publisher creates and pushes the one approved tag (not all tags):

~~~sh
git tag -a "$TAG" "$CANDIDATE_SHA" -m "Otto $TAG"
git push origin "refs/tags/$TAG"
~~~

Verify the published tag, including the peeled commit for an annotated tag, and the actual result of the tag-version workflow. A failed or missing check is a publication qualification failure, not permission to move/delete the tag. A necessary correction uses a newly reviewed immutable successor. The workflow only checks version consistency; it does not publish to a registry, certify installed behavior, approve a release or promote consumers.

## Handoff

Record actual publication/tag/commit/tree/version and evidence, independently verify the released install against the approved identity, then give the named consumer the exact old and new pin and reviewed adoption proposal. Use the consumer's existing pin/ownership/validation route and record its separate apply and no-op receipts. Otto dev's workspace-delivery M1 and M2 are separate immutable package milestones; neither depends on its subsequent adoption, and neither alone closes that organizational release.
