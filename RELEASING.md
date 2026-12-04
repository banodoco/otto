# Releasing Otto

A package release is an immutable Git tag for the Otto source/distribution; an organizational release may require several package milestones. Use the selected release's qualification and authorized publication decision. A tag or version alone is not qualification.

## Prepare a candidate

1. Agree the exact proposed package version and candidate scope with the release lead. In a bounded reviewed change, update the literal __version__ in otto/__init__.py and the README install example together. Do not change any consumer pin as a side effect. Keep the existing tag/version pair immutable.
2. Run the applicable source checks and declared independent reviews. Merge by the repository's normal accepted contribution route. Reverify the exact merged commit and tree; do not tag an earlier branch or an unreviewed tree.
3. Build the candidate distribution from that exact clean commit and record its SHA-256. In a separate clean environment install that exact artifact, record distribution identity/RECORD digest, import origin, version, actual checks and venue. Reconcile the current planning source and required gate claims. A source build or version string is not an installation or released-artifact receipt.
4. Hand the owner or actual authorized release delegate the exact commit/tree, proposed v-prefixed tag, version, artifact/install identities, planning source, qualified evidence and remaining claims. Name the old consumer pin, proposed new pin and receiver. Obtain the actual publication decision at the applicable gate; a qualified candidate alone authorizes no tag or pin.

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
