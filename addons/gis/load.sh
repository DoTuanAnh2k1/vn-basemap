#!/bin/bash
# Load data into PostGIS. Runs in the `load` service of addons/gis/compose.yml.
#
#   load.sh                    : data of the data add-on, skipped when this version is already loaded
#   load.sh <file> <table>     : a file of addons/gis/import/ (any format GDAL reads) into public.<table>
set -euo pipefail
sql() { psql -v ON_ERROR_STOP=1 -qAt "$@"; }
# In schema $SCHEMA, or public. Not -lco SCHEMA: -overwrite would still drop the table of that name in public.
pg() { ogr2ogr -f PostgreSQL "PG:${SCHEMA:+active_schema=$SCHEMA}" "$@" -overwrite -lco GEOMETRY_NAME=geom -lco FID=gid -t_srs EPSG:4326 --config PG_USE_COPY YES; }

if [ $# -gt 0 ]; then
  [ $# -eq 2 ] || { echo "Usage: load <file in addons/gis/import> <table>" >&2; exit 1; }
  [[ "$2" =~ ^[a-z][a-z0-9_]*$ ]] || { echo "ERROR: table name: lower-case letters, digits and _ only" >&2; exit 1; }
  FILE=/import/$1 OPTIONS=()
  case "${1,,}" in
    *.zip) FILE=/vsizip/$FILE ;;
    # GDAL neither guesses the coordinate columns nor knows what system they are in.
    *.csv) OPTIONS=(-s_srs EPSG:4326 -oo "X_POSSIBLE_NAMES=lon,lng,long,longitude" -oo "Y_POSSIBLE_NAMES=lat,latitude") ;;
  esac
  pg "$FILE" -nln "public.$2" -nlt PROMOTE_TO_MULTI "${OPTIONS[@]}"
  echo "Loaded $1 into public.$2. Restart the services to publish it: restart features tiles"
  exit 0
fi

[ -f /data/version.txt ] || { echo "ERROR: no data. Run: docker compose -f addons/data/compose.yml run --rm prepare" >&2; exit 1; }
VERSION=$(cat /data/version.txt)
sql -f /sql/vn2000.sql   # before the version check: databases of earlier versions need it too
sql -c "CREATE TABLE IF NOT EXISTS vn.data_version (version text)"
if [ "$(sql -c "SELECT version FROM vn.data_version")" = "$VERSION" ]; then
  echo "Data already loaded"; exit 0
fi
sql -c "TRUNCATE vn.data_version" -c "DROP FUNCTION IF EXISTS postgisftw.locate, postgisftw.nearby" \
  -c "DROP TABLE IF EXISTS osm.points, osm.lines, osm.multipolygons"
for layer in country provinces communes islands; do
  echo "Loading vn.$layer"
  pg /data/vietnam-admin.gpkg "$layer" -nln "vn.$layer"
done
echo "Loading OpenStreetMap"
SCHEMA=osm pg /data/vietnam.osm.pbf points lines multipolygons -lco COLUMN_TYPES=other_tags=hstore \
  --config OSM_MAX_TMPFILE_SIZE 1000
sql -f /sql/functions.sql -c "ANALYZE"
if [ "$(sql -c "SELECT to_regclass('vn.population_blocks') IS NOT NULL")" = t ]; then
  echo "Adding up the population of the new boundaries"
  sql -1 -f /sql/population.sql
fi
sql -c "INSERT INTO vn.data_version VALUES ('$VERSION')"
echo "Data loaded"
