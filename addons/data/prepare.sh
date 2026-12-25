#!/bin/bash
# Prepare the data used by the add-ons. Runs inside the container of addons/data/compose.yml.
#
#   vietnam.osm.pbf           cleaned OSM data of Vietnam, with Hoang Sa and Truong Sa named in Vietnamese
#   vietnam-admin.gpkg        country, provinces, communes and islands, for QGIS and PostGIS
#   *.geojson                 the same layers, one file each
#   country_osm_grid.sql.gz   country table for the search add-on
#   version.txt               changes when the data changes
#
# Uses region/region.osm.pbf when it exists (left by scripts/build.sh), otherwise downloads it.
# Never feed region/region.osm.pbf to a service: it is raw data, with foreign names in both archipelagos.
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=addons/data/out
export PYTHONPATH=build PYTHONDONTWRITEBYTECODE=1
log() { echo "$(date -Is) $*"; }
step() { local name=$1 t=$SECONDS; shift; log "START $name"; "$@"; log "DONE $name in $((SECONDS-t))s"; }
osm() { osmium "$@"; }
py() { python3 "$@"; }
# shellcheck source=scripts/clean-steps.sh
. scripts/clean-steps.sh

mkdir -p region "$OUT"
# The container runs as root: give the files back to the owner of the repository.
trap 'chown -R --reference=compose.yml region "$OUT" 2>/dev/null || true' EXIT
[ -f region/region.osm.pbf ] || step "download region" bash scripts/download-region.sh

# version.txt is written last: without it the output is incomplete.
rm -f "$OUT/version.txt"
clean_region region/addon-admin-labels.geojson
cut_vietnam

# Name the islands and complete the boundaries of the country, Da Nang and Khanh Hoa.
step "find sovereignty additions" py addons/data/add_sovereignty.py region/admin.geojsonseq region/admin.osm.pbf region/sovereignty.osc
DATE=$(osm fileinfo -e -g data.timestamp.last region/vietnam.osm.pbf)
step "apply sovereignty additions" osm apply-changes region/vietnam.osm.pbf region/sovereignty.osc \
  -o region/addon-vietnam.osm.pbf -O

# The places that OSM lacks, as in scripts/build.sh. See build/pick_places.py.
step "filter named objects" osm tags-filter region/addon-vietnam.osm.pbf nwr/name -o region/addon-named.osm.pbf -O
step "find extra places" py build/add_places.py build/extra-places.tsv region/addon-named.osm.pbf region/addon-extra.osm.pbf
step "add extra places" osm merge region/addon-vietnam.osm.pbf region/addon-extra.osm.pbf \
  --output-header=osmosis_replication_timestamp="$DATE" -o "$OUT/vietnam.osm.pbf" -O

step "filter Vietnamese boundaries" osm tags-filter "$OUT/vietnam.osm.pbf" r/boundary=administrative -o region/addon-admin.osm.pbf -O
step "export Vietnamese boundaries" osm export region/addon-admin.osm.pbf --geometry-types=polygon -f geojsonseq -o region/addon-admin.geojsonseq -O
step "admin layers" py addons/data/admin_layers.py region/addon-admin.geojsonseq "$OUT"
step "country grid" py addons/data/country_grid.py region/vietnam.geojson "$OUT/country_osm_grid.sql.gz"
cp region/vietnam.geojson "$OUT/coverage.geojson"

rm -f "$OUT/vietnam-admin.gpkg"
for layer in country provinces communes islands; do
  step "GeoPackage $layer" ogr2ogr -f GPKG -update -append "$OUT/vietnam-admin.gpkg" "$OUT/$layer.geojson" -nln "$layer" -nlt PROMOTE_TO_MULTI
done

step "check" py addons/tests/check_data.py "$OUT"
(cd "$OUT" && sha256sum vietnam.osm.pbf ./*.geojson | sha256sum | cut -d' ' -f1) > "$OUT/version.txt"
log "DATA READY in $OUT"
