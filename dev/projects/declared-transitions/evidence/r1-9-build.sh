#!/usr/bin/env bash
# R1.9 — reproducible retrieval of the v0.5.0 package identity.
#
# Exports the tagged commit to a clean directory, builds the wheel with the
# recorded toolchain and SOURCE_DATE_EPOCH, and asserts the whole-wheel
# SHA-256 and the wheel-internal RECORD content identity against the values in
# r1-9-provenance.md.
#
# Requirements: git, tar, unzip, and a Python with the build backend present
# (setuptools 84.2.1). For example:
#     python3 -m venv /tmp/r19 && /tmp/r19/bin/pip install setuptools==84.2.1 wheel==0.48.0
#     PYTHON=/tmp/r19/bin/python bash r1-9-build.sh
#
# Usage: bash r1-9-build.sh          (offline; nothing is published)
set -eu

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
TAG="${TAG:-v0.5.0}"
PYTHON="${PYTHON:-python3}"
SDE="${SOURCE_DATE_EPOCH:-1700000000}"

EXPECT_COMMIT="31249c4d46c88c55825c4fba2be005d4b02bbcd2"
EXPECT_TREE="287113498a9322fe536df8e1d8e30f2f23faaf5e"
EXPECT_WHOLE="9fe7ab55091ebd5fc30fc7f9185fd74aef2326834e9231cf74eec6e02266e3d4"
EXPECT_RECORD="18a59884334dabecc3af79110358bc94eb62b099e8dc43645fad3ad0aa5ce09d"

SRC="$(mktemp -d)"
OUT="$(mktemp -d)"
trap 'rm -rf "$SRC" "$OUT" "${BUILD_LOG:-}"' EXIT

commit="$(git -C "$REPO_ROOT" rev-parse "${TAG}^{commit}")"
tree="$(git -C "$REPO_ROOT" rev-parse "${TAG}^{commit}^{tree}")"
echo "tag:     $TAG"
echo "commit:  $commit"
echo "tree:    $tree"

# Clean export with ordinary 0644/0755 modes (RELEASING.md#package-identities).
git -C "$REPO_ROOT" -c tar.umask=0022 archive "$TAG" | tar -x -C "$SRC"

BUILD_LOG="$(mktemp)"
if ! ( cd "$SRC" && umask 022 && SOURCE_DATE_EPOCH="$SDE" \
        PYTHONWARNINGS=ignore \
        "$PYTHON" -m pip wheel --no-deps --no-build-isolation -w "$OUT" . ) >"$BUILD_LOG" 2>&1; then
    echo "FAIL: build failed"; cat "$BUILD_LOG"; rm -f "$BUILD_LOG"; exit 1
fi
rm -f "$BUILD_LOG"

WHEEL="$(ls "$OUT"/banodoco_otto-*.whl)"
whole="$(sha256sum "$WHEEL" | awk '{print $1}')"
record="$(unzip -p "$WHEEL" '*.dist-info/RECORD' | sha256sum | awk '{print $1}')"
echo "wheel:   $(basename "$WHEEL")"
echo "whole:   $whole"
echo "record:  $record"

rc=0
[ "$commit" = "$EXPECT_COMMIT" ] || { echo "FAIL: commit is not $EXPECT_COMMIT"; rc=1; }
[ "$tree" = "$EXPECT_TREE" ]     || { echo "FAIL: tree is not $EXPECT_TREE"; rc=1; }
[ "$whole" = "$EXPECT_WHOLE" ]   || { echo "FAIL: whole-wheel SHA-256 is not $EXPECT_WHOLE"; rc=1; }
[ "$record" = "$EXPECT_RECORD" ] || { echo "FAIL: content identity is not $EXPECT_RECORD"; rc=1; }
[ "$rc" = 0 ] && echo "OK: v0.5.0 package identity reproduced"
exit "$rc"
