#!/bin/bash
# Render a few images from tileserver-gl running with NO network (--network none), to prove that
# the map does not need the Internet.
#   scripts/render-offline.sh <image-dir> [out-vietnam]     (run after scripts/package.sh)
# The container exposes no port: images are fetched by node inside it and written to stdout.
set -euo pipefail
IMAGES=${1:?image directory}
mkdir -p "$IMAGES"; IMAGES=$(cd "$IMAGES" && pwd)
PKG=${2:-out}/package
cd "$(dirname "$0")/.."
[ -f "$PKG/config.json" ] || { echo "ERROR: $PKG not found, run scripts/package.sh first" >&2; exit 1; }
C=vn-basemap-offline-$$
CFG=$(mktemp)
trap 'docker rm -f "$C" >/dev/null 2>&1; rm -f "$CFG"' EXIT
# The package turns static images off; this script needs them. Paths are relative to the config
# file, which lives outside /data here.
sed 's/"serveStaticMaps": false/"serveStaticMaps": true/; s#"root": ""#"root": "/data"#' "$PKG/config.json" > "$CFG"
chmod 644 "$CFG"
docker run -d --name "$C" --network none -v "$PWD/$PKG:/data:ro" -v "$CFG:/config.json:ro" \
  maptiler/tileserver-gl:v5.6.0 --config /config.json >/dev/null
ready=0
for _ in $(seq 1 60); do
  if docker exec "$C" node -e 'fetch("http://127.0.0.1:8080/health").then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))' 2>/dev/null; then
    ready=1; break
  fi
  [ "$(docker inspect -f '{{.State.Running}}' "$C")" = true ] || break
  sleep 1
done
[ "$ready" = 1 ] || { echo "ERROR: tileserver did not start" >&2; docker logs "$C" >&2; exit 1; }
while read -r name lon lat z w h; do
  docker exec "$C" node -e 'fetch(process.argv[1]).then(async r=>{if(!r.ok){console.error(r.status);process.exit(1)}process.stdout.write(Buffer.from(await r.arrayBuffer()))})' \
    "http://127.0.0.1:8080/styles/vn/static/$lon,$lat,$z/${w}x${h}.png" < /dev/null > "$IMAGES/$name.png"
  echo "$name $(stat -c %s "$IMAGES/$name.png") bytes"
done <<'VIEWS'
vietnam 109.5 15.5 5 900 1000
hoang-sa 111.9 16.4 7 900 650
truong-sa 114.2 9.6 7 900 750
bac-bo 105.8 21.0 7 900 650
ha-noi 105.84 21.03 13 900 650
VIEWS
