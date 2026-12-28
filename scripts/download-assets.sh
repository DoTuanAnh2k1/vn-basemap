#!/usr/bin/env bash
# Download the style's fonts and sprite, and the library of the map page, pinned by sha256 so every build uses the same files.
#   Fonts:  Noto Sans Regular/Bold/Italic as PBF glyphs, openmaptiles/fonts v2.0 (SIL OFL 1.1).
#   Sprite: OpenFreeMap's OSM Bright icons (ofm_f384), from openmaptiles/osm-bright-gl-style
#           (design CC-BY 4.0, Maki icons CC0).
#   MapLibre GL JS: the version that tileserver-gl v5.6.0 has (BSD 3-Clause).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p sources/fonts sources/sprite sources/maplibre

fetch() {  # fetch <url> <file> <sha256>
  if [ -f "$2" ] && echo "$3  $2" | sha256sum -c --quiet 2>/dev/null; then return; fi
  curl -sSfL --retry 5 --retry-delay 10 --retry-all-errors -o "$2.part" "$1" || { echo "ERROR: cannot download $1" >&2; exit 1; }
  echo "$3  $2.part" | sha256sum -c --quiet || { echo "ERROR: sha256 mismatch for $2"; rm -f "$2.part"; exit 1; }
  mv "$2.part" "$2"
}

fetch https://github.com/openmaptiles/fonts/releases/download/v2.0/noto-sans.zip sources/fonts/noto-sans.zip \
  d117316544b43a5dde7ee761b36e17701e9f85574e181d76a74814240fdbaf34
S=https://tiles.openfreemap.org/sprites/ofm_f384
fetch $S/ofm.json      sources/sprite/ofm.json      73e75e58d8c7bb62cc25d9d150660500552f4d04f6eac5efa4e236076773c356
fetch $S/ofm.png       sources/sprite/ofm.png       8996a519d218dc5f98015267709dae272a77bb74ef0ecc5a0992dcf276c1be4c
fetch $S/ofm@2x.json   sources/sprite/ofm@2x.json   82a4aaeed2c5ce6e98553915754dbe394ee66fd9a2aacc4318d25cdd74e8730b
fetch $S/ofm@2x.png    sources/sprite/ofm@2x.png    3793faf7dc47960636e4b6b1039978fa6925e6c90a7cb49ef23b37e153635c9b
M=https://cdn.jsdelivr.net/npm/maplibre-gl@5.22.0/dist
fetch $M/maplibre-gl.js  sources/maplibre/maplibre-gl.js  2e3fc89bc9bbbe9fedc6f4bebbdfca31114474b7641db3064324a89a1dfaffc9
fetch $M/maplibre-gl.css sources/maplibre/maplibre-gl.css 761a1130f0960ea369d917ec843f7d1af5ca1dcf27701aef1d9d59821b3bab25
echo "DONE fonts, sprite and MapLibre"
