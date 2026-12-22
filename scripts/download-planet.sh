#!/bin/bash
# Download the latest OSM planet from AWS (osm-pds, updated weekly) over several connections, one
# byte range each, resuming after an interruption. Requests are pinned to the ETag: if the file
# changes on AWS midway, the server answers 412 instead of mixing two versions.
#
#   scripts/download-planet.sh          : downloads again if the planet on AWS has changed
#   N=8 scripts/download-planet.sh      : number of connections (default 8)
#
# Result: sources/planet-latest.osm.pbf and sources/planet.etag.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
DIR=$PWD/sources
URL=https://osm-pds.s3.amazonaws.com/planet-latest.osm.pbf
F=$DIR/planet-latest.osm.pbf
PARTS=$DIR/parts
N=${N:-8}
log() { echo "$(date -Is) $*"; }
mkdir -p "$DIR"

HEAD=$(curl -sSfI "$URL") || { log "ERROR: cannot reach $URL"; exit 1; }
ETAG=$(printf '%s\n' "$HEAD" | awk 'tolower($1)=="etag:"{sub(/\r$/,"");print $2}')
TOTAL=$(printf '%s\n' "$HEAD" | awk 'tolower($1)=="content-length:"{printf "%.0f", $2}')
[ -n "$ETAG" ] && [ "${TOTAL:-0}" -gt 0 ] || { log "ERROR: missing ETag or size"; exit 1; }

if [ -f "$DIR/planet.etag" ] && [ "$(cat "$DIR/planet.etag")" = "$ETAG" ] && [ -f "$F" ] \
   && [ "$(stat -c %s "$F")" -eq "$TOTAL" ]; then
  log "planet is already the latest ($ETAG)"
  exit 0
fi
# Discard a partial download that belongs to another version or used another number of connections.
WANT="$ETAG $N"
if [ "$(cat "$DIR/planet.partial" 2>/dev/null)" != "$WANT" ]; then
  rm -rf "$F" "$PARTS" "$DIR/planet.etag"
  echo "$WANT" > "$DIR/planet.partial"
fi
log "planet $ETAG size=$TOTAL connections=$N"
mkdir -p "$PARTS"
STEP=$(( (TOTAL+N-1)/N ))

fetch() {  # fetch <part> <first byte> <last byte>
  local i=$1 a=$2 b=$3 f=$PARTS/$1 have need try
  need=$((b-a+1))
  for try in $(seq 1 60); do
    have=$( [ -f "$f" ] && stat -c %s "$f" || echo 0 )
    [ "$have" -eq "$need" ] && { log "part $i done ($need bytes)"; return 0; }
    [ "$have" -gt "$need" ] && { log "ERROR: part $i is too long"; return 1; }
    curl -sS --fail -H "If-Match: $ETAG" -r $((a+have))-"$b" "$URL" >> "$f" && continue
    log "part $i failed (attempt $try), retrying in 20s"; sleep 20
  done
  return 1
}

if [ ! -f "$PARTS/merging" ]; then
  for k in $(seq 0 $((N-1))); do
    a=$((k*STEP)); b=$((a+STEP-1)); [ $b -ge "$TOTAL" ] && b=$((TOTAL-1))
    [ $a -le $b ] && fetch "$(printf %02d "$k")" $a $b &
  done
  wait
  SUM=0; for f in "$PARTS"/[0-9]*; do SUM=$((SUM+$(stat -c %s "$f"))); done
  [ "$SUM" -eq "$TOTAL" ] || { log "ERROR: parts add up to $SUM, expected $TOTAL. Run again to resume"; exit 1; }
  : > "$F"
  touch "$PARTS/merging"
fi

# Merge part by part, deleting each one, so the disk never holds two copies. An interrupted merge
# is resumed by cutting the file back to the start of the part that was being appended.
log "merging"
for f in "$PARTS"/[0-9]*; do
  k=$((10#$(basename "$f")))
  truncate -s $((k*STEP)) "$F" && cat "$f" >> "$F" || { log "ERROR: cannot merge $f"; exit 1; }
  rm "$f"
done
[ "$(stat -c %s "$F")" -eq "$TOTAL" ] || { log "ERROR: wrong size after merging"; rm -f "$DIR/planet.partial"; exit 1; }
rm -rf "$PARTS" "$DIR/planet.partial"
echo "$ETAG" > "$DIR/planet.etag"
log "DONE planet-latest.osm.pbf $ETAG"
