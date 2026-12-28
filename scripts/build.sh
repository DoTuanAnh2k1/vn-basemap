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
# shellcheck source=scripts/clean-steps.sh
. scripts/clean-steps.sh
planetiler() { in_docker -e JAVA_TOOL_OPTIONS=-Xmx12g ghcr.io/onthegomap/planetiler:0.11.2 "$@"; }

mkdir -p pt-data/sources region/tmp "$OUT"
# First, so that a server that is down stops the build at once and not at its end.
step "download fonts, sprite and MapLibre" scripts/download-assets.sh
# Planetiler's auxiliary data (coastline, Natural Earth, lakes) is downloaded on the first run.
FETCH_AUX=false; [ -f pt-data/sources/water_polygons.parquet ] || FETCH_AUX=true

if [ $FROM_REGION = false ]; then
  step "download planet" scripts/download-planet.sh
  step "extract region" osm extract -p build/coverage.geojson sources/planet-latest.osm.pbf -o region/region.osm.pbf -O
fi
[ -f region/region.osm.pbf ] || { log "ERROR: region/region.osm.pbf not found, run scripts/download-region.sh or build without --from-region"; exit 1; }

# 1-2. Clean the data, build the administrative labels. See scripts/clean-steps.sh.
clean_region "$OUT/admin-labels.geojson"

# 3. Offline search and commune lookup, the same for both maps: only places in Vietnam
step "extract places" osm extract -p region/vietnam.geojson region/final.osm.pbf -o region/places.osm.pbf -O
# Besides names: house numbers, and the kinds in UNNAMED of build/place_index.py.
step "filter named objects" osm tags-filter region/places.osm.pbf nwr/name nwr/addr:housenumber \
  nwr/amenity=fuel,charging_station,atm,pharmacy,parking,toilets -o region/named.osm.pbf -O
# Places that OSM lacks, see build/pick_places.py. addons/data/prepare.sh does the same.
step "find extra places" py build/add_places.py build/extra-places.tsv region/named.osm.pbf region/extra.osm.pbf
step "add to the places" osm merge region/named.osm.pbf region/extra.osm.pbf -o region/named-all.osm.pbf -O
step "add to the map" osm merge region/final.osm.pbf region/extra.osm.pbf -o region/final-all.osm.pbf -O
mv region/final-all.osm.pbf region/final.osm.pbf
step "place index" py build/place_index.py region/admin.geojsonseq $OUT/admin-labels.geojson region/named-all.osm.pbf build/sovereignty-areas.geojson build/sovereignty-labels.geojson $OUT/files
cp web/files/* "$OUT/files/"
step "check places" in_docker --entrypoint node "$IMG_TILESERVER" tests/check_places.mjs "$OUT/files"

DATA=region/final.osm.pbf
NATURAL_EARTH=pt-data/sources/natural_earth
CHECK_ARGS=()
if [ $VIETNAM_ONLY = true ]; then
  cut_vietnam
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
rm -rf "$OUT/fonts" "$OUT/sprites" && mkdir -p "$OUT/fonts" "$OUT/sprites/vn"
unzip -q -o sources/fonts/noto-sans.zip "Noto Sans Regular/*" "Noto Sans Bold/*" "Noto Sans Italic/*" -d "$OUT/fonts"
cp sources/maplibre/* "$OUT/files/"
# Most of the size of the fonts is Chinese, Japanese and Korean: keep the characters that the map has.
step "trim fonts" py build/trim_fonts.py "$DATA" "$OUT/fonts"
for f in ofm.json ofm.png ofm@2x.json ofm@2x.png; do cp "sources/sprite/$f" "$OUT/sprites/vn/${f/ofm/sprite}"; done

# 5. Check
step "check" in_docker "$IMG_TEST" python tests/check_basemap.py $OUT/vn.pmtiles $OUT/reefs.pmtiles $OUT/style.json build/sovereignty-areas.geojson build/east-sea.geojson $OUT "${CHECK_ARGS[@]}"
step "check dark style" in_docker "$IMG_TEST" python tests/check_dark_style.py $OUT/style.json $OUT/style-dark.json
log "BUILD COMPLETE"
