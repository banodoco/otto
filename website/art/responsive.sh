#!/usr/bin/env bash
# Package the Blender renders for narrow screens. Run after baking the originals.
set -euo pipefail
cd "$(dirname "$0")/../public/art"
for name in island reactor arcology planet pieces2 pieces3 pieces4; do
  convert "$name.webp" -resize '50%' -quality 91 "$name-small.webp"
done
