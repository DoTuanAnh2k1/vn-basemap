#!/bin/bash
# Rebuild build/extra-places.tsv from a release of Overture Maps (https://docs.overturemaps.org/release/latest/).
# The file is committed: this is only needed for newer places or other rules (build/pick_places.py).
# It is replaced as a whole: compare it with git diff, and repeat corrections made by hand.
# Needs Docker and the output of scripts/build.sh, for the communes and streets.
#
#   scripts/update-extra-places.sh 2026-12-16.0 [out-vietnam]
set -euo pipefail
cd "$(dirname "$0")/.."
RELEASE=${1:?release of Overture, e.g. 2026-12-16.0}
[[ "$RELEASE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}\.[0-9]+$ ]] || { echo "ERROR: not a release: $RELEASE" >&2; exit 1; }
FILES=${2:-out}/files
[ -f "$FILES/search/index.json" ] || { echo "ERROR: $FILES/search not found, run scripts/build.sh first" >&2; exit 1; }
mkdir -p region
docker run --rm -i -v "$PWD:/w" -w /w -e RELEASE="$RELEASE" -e FILES="$FILES" python:3.12-slim bash -euo pipefail <<'SH'
pip install -q --root-user-action=ignore duckdb==1.4.2
python - <<'PY'
import os
import duckdb
c = duckdb.connect()
c.execute("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET s3_region = 'us-west-2'")
c.execute(f"""COPY (
    SELECT * EXCLUDE (geometry), ST_X(geometry) AS lon, ST_Y(geometry) AS lat
    FROM read_parquet('s3://overturemaps-us-west-2/release/{os.environ["RELEASE"]}/theme=places/type=place/*')
    WHERE bbox.xmin BETWEEN 102 AND 110 AND bbox.ymin BETWEEN 8 AND 23.5
      AND coalesce(addresses[1].country, 'VN') = 'VN'
) TO 'region/overture.json.gz' (FORMAT json, COMPRESSION gzip)""")
PY
python build/pick_places.py region/overture.json.gz "$FILES" addons/address/table.json build/extra-places.tsv
SH
