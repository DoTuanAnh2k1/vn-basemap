#!/bin/bash
# Download OSM data already cut to the map's coverage, so that a build does not need the 96 GB planet.
# Raw OpenStreetMap data of 7 December 2026 (ODbL 1.0), cleaned later by scripts/build.sh.
#
#   scripts/download-region.sh && scripts/build.sh --from-region
#
# Resumes after an interruption. An existing region/region.osm.pbf with other content is kept.
set -euo pipefail
cd "$(dirname "$0")/.."
URL=https://github.com/DoTuanAnh2k1/vn-basemap/releases/download/region-20261207/region.osm.pbf
SHA256=03cbad4401ea19beb6211b0d6b1d07188971440b26ec613419f04ea7f136698c
F=region/region.osm.pbf
PART=region/download-${SHA256:0:12}.part
check() { echo "$SHA256  $1" | sha256sum -c --status; }
mkdir -p region
if [ -f "$F" ]; then
  if check "$F"; then echo "$F is already up to date"; exit 0; fi
  echo "ERROR: $F already exists with other data. Move or delete it first" >&2; exit 1
fi
if ! { [ -f "$PART" ] && check "$PART"; }; then
  curl -fL --retry 10 --retry-delay 5 -C - -o "$PART" "$URL"
  check "$PART" || { echo "ERROR: checksum mismatch, file deleted" >&2; rm -f "$PART"; exit 1; }
fi
mv "$PART" "$F"
echo "DONE $F"
