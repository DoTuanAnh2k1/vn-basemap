#!/usr/bin/env python3
"""Download elevation tiles over the map's coverage and pack them into elevation.pmtiles.

    MAX_ZOOM=11 python download.py coverage.geojson <output directory>

Source: Terrain Tiles (https://registry.opendata.aws/terrain-tiles/), terrarium encoding:
metres = R * 256 + G + B / 256 - 32768. The tiles hold heights only, no names or boundaries.
Can be interrupted: finished tiles are kept in <output directory>/cache until the file is packed.
"""
import json
import math
import os
import shutil
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException

from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer
from shapely.geometry import box, shape
from shapely.prepared import prep

URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{}/{}/{}.png"
ATTRIBUTION = ('Elevation: <a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">'
               'Terrain Tiles</a>, SRTM and GMTED2010 courtesy of the U.S. Geological Survey, ETOPO1 NOAA')
# Degrees around the coverage, so that shading and contours have neighbours at the edge.
MARGIN = 0.2


def tile_bounds(z, x, y):
    def lat(row):
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * row / 2 ** z))))
    size = 360 / 2 ** z
    return x * size - 180, lat(y + 1), (x + 1) * size - 180, lat(y)


def children(z, x, y):
    return [(z + 1, 2 * x + i, 2 * y + j) for i in (0, 1) for j in (0, 1)]


def tiles_over(area, max_zoom):
    """Every tile from zoom 0 to max_zoom touching the area."""
    level, found = [(0, 0, 0)], []
    while level:
        level = [t for t in level if area.intersects(box(*tile_bounds(*t)))]
        found += level
        level = [c for t in level if t[0] < max_zoom for c in children(*t)]
    return found


def fetch(tile, cache):
    path = os.path.join(cache, "{}-{}-{}.png".format(*tile))
    if os.path.exists(path):
        return
    for attempt in range(5):
        try:
            with urllib.request.urlopen(URL.format(*tile), timeout=60) as r:
                data = r.read()
            break
        except (OSError, HTTPException) as e:  # the latter for an answer cut short
            if attempt == 4:
                raise SystemExit(f"ERROR: tile {tile}: {e}. Start again to resume") from e
            time.sleep(2 ** attempt)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)


def main(area_path, out):
    max_zoom = int(os.environ.get("MAX_ZOOM", "11"))
    if not 0 <= max_zoom <= 14:
        raise SystemExit("ERROR: MAX_ZOOM must be between 0 and 14")
    with open(area_path, encoding="utf-8") as f:
        area = shape(json.load(f)["features"][0]["geometry"]).buffer(MARGIN)
    target, stamp = os.path.join(out, "elevation.pmtiles"), os.path.join(out, "done")
    wanted = f"{max_zoom} {[round(v, 3) for v in area.bounds]}"
    if os.path.exists(stamp) and os.path.exists(target):
        with open(stamp) as f:
            if f.read() == wanted:
                print("Elevation already downloaded")
                return

    tiles = sorted(tiles_over(prep(area), max_zoom), key=lambda t: zxy_to_tileid(*t))
    cache = os.path.join(out, "cache")
    os.makedirs(cache, exist_ok=True)
    print(f"Downloading {len(tiles)} tiles, zoom 0-{max_zoom}", flush=True)
    with ThreadPoolExecutor(16) as pool:
        for i, _ in enumerate(pool.map(lambda t: fetch(t, cache), tiles), 1):
            if i % 1000 == 0:
                print(f"{i}/{len(tiles)}", flush=True)

    west, south, east, north = area.bounds
    with open(target + ".part", "wb") as f:
        writer = Writer(f)
        for t in tiles:
            with open(os.path.join(cache, "{}-{}-{}.png".format(*t)), "rb") as tile:
                writer.write_tile(zxy_to_tileid(*t), tile.read())
        writer.finalize({
            "tile_type": TileType.PNG, "tile_compression": Compression.NONE,
            "min_zoom": 0, "max_zoom": max_zoom,
            "min_lon_e7": int(west * 1e7), "min_lat_e7": int(south * 1e7),
            "max_lon_e7": int(east * 1e7), "max_lat_e7": int(north * 1e7),
            "center_zoom": 5, "center_lon_e7": int(108 * 1e7), "center_lat_e7": int(16 * 1e7),
        }, {"name": "Elevation", "encoding": "terrarium", "attribution": ATTRIBUTION})
    os.replace(target + ".part", target)
    with open(stamp, "w") as f:
        f.write(wanted)
    shutil.rmtree(cache)
    print(f"{target}: {os.path.getsize(target) / 1e6:.0f} MB")


if __name__ == "__main__":
    main(*sys.argv[1:3])
