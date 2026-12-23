#!/bin/bash
# Build the Vietnam basemap from the OSM planet file. Everything stays inside this repository:
# sources/ (planet, fonts, sprite), pt-data/ (Planetiler's auxiliary data), region/ (intermediate
# files), out/ or out-vietnam/ (result).
#
#   scripts/build.sh                : full build: download planet if there is a newer one, extract, build, check
#   scripts/build.sh --from-region  : skip planet and extraction, reuse region/region.osm.pbf
#   scripts/build.sh --vietnam-only : smaller map, neighbouring countries left blank, written to out-vietnam/
#
# The two options can be combined.
#
# Needs Docker, about 120 GB of disk (the planet alone is 96 GB) and 16 GB of RAM. Limited to
# 8 threads and a 12 GB heap so the machine stays usable. A failed check stops the build and
# leaves the output in place for inspection.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
FROM_REGION=false VIETNAM_ONLY=false OUT=out
for arg in "$@"; do
  case $arg in
    --from-region) FROM_REGION=true ;;
    --vietnam-only) VIETNAM_ONLY=true OUT=out-vietnam ;;
    *) echo "ERROR: unknown option $arg" >&2; exit 1 ;;
  esac
done
# Containers run as the current user so that the output does not belong to root.
AS_USER="$(id -u):$(stat -c %g "$ROOT")"
log() { echo "$(date -Is) $*"; }
step() { local name=$1 t=$SECONDS; shift; log "START $name"; "$@"; log "DONE $name in $((SECONDS-t))s"; }

# Tool images are built from docker/ and tagged by the hash of their Dockerfiles.
image() {  # image <name> <Dockerfiles it depends on> -> prints the tag
  local name=$1; shift
  local tag; tag="vn-basemap-$name:$(cat "$@" | sha256sum | cut -c1-12)"
  docker image inspect "$tag" >/dev/null 2>&1 || \
    docker build -q -t "$tag" -f "docker/Dockerfile.$name" --build-arg PY_IMAGE="${IMG_PY:-}" docker >/dev/null
  echo "$tag"
}
IMG_OSMIUM=$(image osmium docker/Dockerfile.osmium)
IMG_PY=$(image py docker/Dockerfile.py)
IMG_TEST=$(image test docker/Dockerfile.py docker/Dockerfile.test)
IMG_TILESERVER=maptiler/tileserver-gl:v5.6.0  # also has the node that runs the search test
in_docker() { docker run --rm -u "$AS_USER" -v "$ROOT:/w" -w /w "$@"; }
osm() { in_docker "$IMG_OSMIUM" "$@"; }
py() { in_docker "$IMG_PY" python "$@"; }
planetiler() { in_docker -e JAVA_TOOL_OPTIONS=-Xmx12g ghcr.io/onthegomap/planetiler:0.11.2 "$@"; }

mkdir -p pt-data/sources region/tmp "$OUT"
# Planetiler's auxiliary data (coastline, Natural Earth, lakes) is downloaded on the first run.
FETCH_AUX=false; [ -f pt-data/sources/water_polygons.parquet ] || FETCH_AUX=true

if [ $FROM_REGION = false ]; then
  step "download planet" scripts/download-planet.sh
  step "extract region" osm extract -p build/coverage.geojson sources/planet-latest.osm.pbf -o region/region.osm.pbf -O
fi
[ -f region/region.osm.pbf ] || { log "ERROR: region/region.osm.pbf not found, run scripts/download-region.sh or build without --from-region"; exit 1; }

# 1. Clean Hoang Sa and Truong Sa. sovereignty-areas.geojson MUST hold a single MultiPolygon:
#    osmium only reads the first feature.
step "extract sovereignty areas" osm extract -s complete_ways -p build/sovereignty-areas.geojson region/region.osm.pbf -o region/inside.osm.pbf -O
step "clean" py build/clean_osm.py build/sovereignty-areas.geojson region/inside.osm.pbf region/clean.osc region/clean-report.json
step "apply cleaning" osm apply-changes region/region.osm.pbf region/clean.osc -o region/islands-clean.osm.pbf -O
# Same for foreign names in the open sea around them.
step "extract East Sea" osm extract -s complete_ways -p build/east-sea.geojson region/islands-clean.osm.pbf -o region/sea.osm.pbf -O
step "filter seas and bays" osm tags-filter -R region/islands-clean.osm.pbf nwr/place=sea,ocean nwr/natural=bay,strait -o region/waters.osm.pbf -O
step "clean East Sea" py build/clean_sea.py build/east-sea.geojson region/sea.osm.pbf region/waters.osm.pbf region/sea.osc
step "apply sea cleaning" osm apply-changes region/islands-clean.osm.pbf region/sea.osc -o region/region-clean.osm.pbf -O

# 2. Administrative units: labels from the current boundaries, former province nodes removed
step "filter boundaries" osm tags-filter region/region-clean.osm.pbf r/boundary=administrative -o region/admin.osm.pbf -O
step "export boundaries" osm export region/admin.osm.pbf --geometry-types=polygon -f geojsonseq -o region/admin.geojsonseq -O
step "admin labels" py build/admin_labels.py region/admin.geojsonseq $OUT/admin-labels.geojson region/admin-report.json
step "filter province nodes" osm tags-filter region/region-clean.osm.pbf n/place=state,province -R -o region/province-nodes.osm.pbf -O
step "find former provinces" py build/drop_old_province_labels.py region/admin.geojsonseq region/province-nodes.osm.pbf region/old-provinces.osc
step "drop former provinces" osm apply-changes region/region-clean.osm.pbf region/old-provinces.osc -o region/final.osm.pbf -O

# 3. Offline search and commune lookup, the same for both maps: only places in Vietnam
step "Vietnam outline" py build/vietnam_area.py region/admin.geojsonseq build/sovereignty-areas.geojson region/vietnam.geojson region/band.geojson
step "extract places" osm extract -p region/vietnam.geojson region/final.osm.pbf -o region/places.osm.pbf -O
step "filter named objects" osm tags-filter region/places.osm.pbf nwr/name -o region/named.osm.pbf -O
step "place index" py build/place_index.py region/admin.geojsonseq $OUT/admin-labels.geojson region/named.osm.pbf build/sovereignty-areas.geojson build/sovereignty-labels.geojson $OUT/files
cp web/files/* "$OUT/files/"
step "check places" in_docker --entrypoint node "$IMG_TILESERVER" tests/check_places.mjs "$OUT/files"

DATA=region/final.osm.pbf
NATURAL_EARTH=pt-data/sources/natural_earth
CHECK_ARGS=()
if [ $VIETNAM_ONLY = true ]; then
  step "extract border band" osm extract -s smart -S types=multipolygon,boundary -p region/band.geojson region/final.osm.pbf -o region/band.osm.pbf -O
  step "find neighbours" py build/trim_neighbours.py region/vietnam.geojson region/band.osm.pbf region/trim.osc
  step "trim neighbours" osm apply-changes region/final.osm.pbf region/trim.osc -o region/trimmed.osm.pbf -O
  step "extract Vietnam" osm extract -p region/vietnam.geojson region/trimmed.osm.pbf -o region/vietnam.osm.pbf -O
  # Planetiler downloads its auxiliary data itself, but here it is needed before that.
  if [ $FETCH_AUX = true ]; then
    step "download auxiliary data" planetiler openmaptiles --only-download --osm-path=/w/region/vietnam.osm.pbf \
      --water-polygons-path=/w/pt-data/sources/water_polygons.parquet \
      --lake-centerlines-path=/w/pt-data/sources/lake_centerline.parquet \
      --natural-earth-path=/w/pt-data/sources/natural_earth --download=true
    FETCH_AUX=false
  fi
  NATURAL_EARTH=region/natural-earth-vietnam
  step "clip Natural Earth" py build/clip_natural_earth.py region/vietnam.geojson pt-data/sources/natural_earth $NATURAL_EARTH
  DATA=region/vietnam.osm.pbf
  CHECK_ARGS=(region/vietnam.geojson)
fi

# 4. Tiles and styles
step "base tiles" planetiler openmaptiles --osm-path=/w/$DATA --output=/w/$OUT/vn.pmtiles --force \
  --polygon=/w/build/coverage.poly --languages=vi,en --threads=8 --tmpdir=/w/region/tmp \
  --water-polygons-path=/w/pt-data/sources/water_polygons.parquet \
  --lake-centerlines-path=/w/pt-data/sources/lake_centerline.parquet \
  --natural-earth-path=/w/$NATURAL_EARTH --download=$FETCH_AUX
step "reef tiles" planetiler /w/build/reefs.yml --osm_path=/w/$DATA --output=/w/$OUT/reefs.pmtiles --force \
  --maxzoom=14 --threads=8 --tmpdir=/w/region/tmp
step "style" py build/build_style.py build/base-style.json build/sovereignty-labels.geojson $OUT/admin-labels.geojson $OUT/style.json $OUT/style-dark.json

# Self-hosted fonts and sprite
step "download fonts and sprite" scripts/download-assets.sh
rm -rf "$OUT/fonts" "$OUT/sprites" && mkdir -p "$OUT/fonts" "$OUT/sprites/vn"
unzip -q -o sources/fonts/noto-sans.zip "Noto Sans Regular/*" "Noto Sans Bold/*" "Noto Sans Italic/*" -d "$OUT/fonts"
for f in ofm.json ofm.png ofm@2x.json ofm@2x.png; do cp "sources/sprite/$f" "$OUT/sprites/vn/${f/ofm/sprite}"; done

# 5. Check
step "check" in_docker "$IMG_TEST" python tests/check_basemap.py $OUT/vn.pmtiles $OUT/reefs.pmtiles $OUT/style.json build/sovereignty-areas.geojson build/east-sea.geojson $OUT "${CHECK_ARGS[@]}"
step "check dark style" in_docker "$IMG_TEST" python tests/check_dark_style.py $OUT/style.json $OUT/style-dark.json
log "BUILD COMPLETE"
