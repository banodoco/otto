#!/usr/bin/env bash
# Package the Blender renders for narrow screens. Run after baking the originals.
set -euo pipefail
cd "$(dirname "$0")/../public/art"
for name in island reactor arcology pieces2 pieces3 pieces4; do
  convert "$name.webp" -resize '50%' -quality 91 "$name-small.webp"
done

# A complete low-resolution set keeps the live actors and all four
# landscapes on screen during slow, interrupted or out-of-order loads.
# Flatten just the tiny planet. Full resolution retains the 12 layers.
convert -size 800x576 xc:transparent \
  \( island-small.webp -resize '248x248!' \) -geometry +0+0 -composite \
  \( reactor-small.webp -resize '248x248!' \) -geometry +248+0 -composite \
  \( arcology-small.webp -resize '288x288!' \) -geometry +512+0 -composite \
  \( planet-small.webp -crop 531x531 +repage -background none -flatten -resize '320x320!' \) -geometry +0+256 -composite \
  \( pieces2-small.webp -resize '240x128!' \) -geometry +320+288 -composite \
  \( pieces3-small.webp -resize '240x128!' \) -geometry +560+288 -composite \
  \( pieces4-small.webp -resize '240x128!' \) -geometry +320+416 -composite \
  \( dusk-small.webp -resize '240x136!' \) -geometry +560+416 -composite \
  -define webp:alpha-quality=68 -define webp:method=6 -quality 36 overview.webp
