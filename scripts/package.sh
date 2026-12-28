#!/bin/bash
# Package the output of scripts/build.sh as a directory and a tar.gz that tileserver-gl and serve.py read directly.
#
#   scripts/package.sh <version>                : package out/, version like 2026.1222.1
#   scripts/package.sh <version> out-vietnam    : package the Vietnam-only map
#
# The package is the tileserver's /data directory:
#   config.json  data/vn.pmtiles  data/reefs.pmtiles  styles/vn/style.json
#   styles/vn-dark/style.json  fonts/  sprites/  files/ (search, web page)  index.html
#   serve.py  VERSION.txt
set -euo pipefail
cd "$(dirname "$0")/.."
V=${1:?version, e.g. 2026.1222.1}
[[ "$V" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "ERROR: version must look like number.number.number" >&2; exit 1; }
OUT=${2:-out}
[ -f "$OUT/vn.pmtiles" ] || { echo "ERROR: $OUT/vn.pmtiles not found, run scripts/build.sh first" >&2; exit 1; }
P=$OUT/package
rm -rf "$P" && mkdir -p "$P/data" "$P/styles/vn" "$P/styles/vn-dark"
cp "$OUT/vn.pmtiles" "$OUT/reefs.pmtiles" "$P/data/"
cp "$OUT/style.json" "$P/styles/vn/style.json"
cp "$OUT/style-dark.json" "$P/styles/vn-dark/style.json"
cp -r "$OUT/fonts" "$OUT/sprites" "$OUT/files" "$P/"
cp web/files/* "$P/files/"
cp web/index.html serve.py "$P/"
cp LICENSES/maplibre-gl.md "$P/files/maplibre-gl.LICENSE.txt"
# Same text as ATTRIBUTION in build/build_style.py, for clients that read the TileJSON files.
CREDIT='© <a href=\"https://openmaptiles.org/\" target=\"_blank\">OpenMapTiles</a>, <a href=\"https://www.openstreetmap.org/copyright\" target=\"_blank\">OpenStreetMap</a>, <a href=\"https://github.com/DoTuanAnh2k1/vn-basemap\" target=\"_blank\">chronical</a>'
cat > "$P/config.json" <<JSON
{
  "options": {
    "paths": {"root": "", "styles": "styles", "fonts": "fonts", "sprites": "sprites", "pmtiles": "data",
              "files": "files"},
    "frontPage": "index.html",
    "serveStaticMaps": false
  },
  "styles": {
    "vn": {"style": "vn/style.json", "serve_rendered": true, "serve_data": true,
           "tilejson": {"attribution": "$CREDIT"}},
    "vn-dark": {"style": "vn-dark/style.json", "serve_rendered": true, "serve_data": true,
                "tilejson": {"attribution": "$CREDIT"}}
  },
  "data": {
    "vn": {"pmtiles": "vn.pmtiles", "tilejson": {"attribution": "$CREDIT"}},
    "reefs": {"pmtiles": "reefs.pmtiles", "tilejson": {"attribution": "$CREDIT"}}
  }
}
JSON
cat > "$P/VERSION.txt" <<TXT
version=$V
planet_etag=$(cat sources/planet.etag 2>/dev/null || echo unknown)
commit=$(git rev-parse HEAD 2>/dev/null || echo unknown)
license=Map data (c) OpenStreetMap contributors, ODbL 1.0. Some places (c) Overture Maps Foundation, CDLA-Permissive 2.0, https://cdla.dev/permissive-2-0/. Schema and style (c) OpenMapTiles, BSD 3-Clause / CC-BY 4.0. Noto Sans, SIL OFL 1.1. MapLibre GL JS, BSD 3-Clause.
TXT
# The tileserver container runs as an unprivileged user.
chmod -R a+rX "$P"
NAME=vn-basemap${OUT#out}-$V.tar.gz
F=$OUT/$NAME
# Fixed order, owner and time: the same content always gives the same sha256.
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime='2000-01-01 00:00Z' -C "$P" -cf - . | gzip -9n > "$F"
SHA=$(sha256sum "$F" | cut -d' ' -f1)
echo "$SHA  $NAME" > "$F.sha256"
ls -l "$F"
echo "sha256 $SHA"
