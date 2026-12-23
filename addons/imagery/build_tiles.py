#!/usr/bin/env python3
"""Download land cover and satellite imagery over the map's coverage: landcover.pmtiles and satellite.pmtiles.

    LANDCOVER_MAX_ZOOM=14 SATELLITE_MAX_ZOOM=12 python build_tiles.py coverage.geojson <output directory>

Source: ESA WorldCover 2021 v200 and its yearly Sentinel-2 composite (https://esa-worldcover.org/en/data-access),
CC BY 4.0. Reads only the blocks over the coverage, from the overview that fits the zoom level. The pictures hold no
names or boundaries. Can be interrupted: blocks and finished tiles are kept in <output directory>/cache-*.
"""
import collections
import io
import itertools
import json
import math
import os
import shutil
import struct
import sys
import time
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException

import numpy as np
from PIL import Image
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer
from shapely.geometry import box, shape
from shapely.prepared import prep

from cog import Cog

ATTRIBUTION = ('<a href="https://esa-worldcover.org/en/data-access">© ESA WorldCover project 2021</a> / Contains modified '
               'Copernicus Sentinel data (2021) processed by ESA WorldCover consortium, '
               '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>')
SIDE = 256
CHUNK = 4          # tiles are made 16 by 16, that is 4 zoom levels at a time
HEAD = 65536       # bytes read at the start of a file: enough for its directories
REQUEST = 8 << 20  # neighbouring blocks are asked for together, up to this size
GAP = 4096
AHEAD = 8          # chunks downloaded in advance
WORKERS = min(4, os.cpu_count() or 1)  # each uses up to 300 MB

# Official codes and colours, the same as in the colour table of the source files.
CLASSES = {10: (0, 100, 0), 20: (255, 187, 34), 30: (255, 255, 76), 40: (240, 150, 255), 50: (250, 0, 0),
           60: (180, 180, 180), 70: (240, 240, 240), 80: (0, 100, 200), 90: (0, 150, 160), 95: (0, 207, 117),
           100: (250, 230, 160)}


# ---------- Pixels ----------

def majority(a):
    """Halves a picture of classes: the most frequent of each four pixels. 0, no data, only wins alone."""
    a, b, c, d = a[::2, ::2], a[::2, 1::2], a[1::2, ::2], a[1::2, 1::2]
    top = np.where((b != 0) & ((b == c) | (b == d)), b, np.where((c != 0) & (c == d), c, a))
    return np.where(top == 0, np.maximum(np.maximum(b, c), d), top)


def average(a):
    """Halves a picture with an opacity band. Pixels without data, which are zeros, do not count."""
    total = count = 0
    for i, j in itertools.product((0, 1), repeat=2):
        part = a[i::2, j::2]
        total, count = total + part[..., :3].astype(np.uint16), count + (part[..., 3:] > 0).astype(np.uint16)
    some = np.maximum(count, 1)
    return np.concatenate([(total + count // 2) // some, (count > 0) * np.uint16(255)], axis=-1).astype(np.uint8)


def tone_table():
    """Reflectance times 10,000 to a byte: brightens the dark, keeps the clouds and beaches from burning out."""
    x = np.arange(65536) / 3000
    return np.clip(255 * np.clip(x, 0, 1) ** (1 / 1.6) + 0.5, 0, 255).astype(np.uint8)


TONES = tone_table()


def natural_colour(pixels):
    """Red, green, blue and infrared to red, green, blue and opacity. A pixel of zeros has no data."""
    seen = pixels[..., :3].any(axis=-1, keepdims=True)
    return np.concatenate([TONES[pixels[..., :3]] * seen, np.where(seen, np.uint8(255), np.uint8(0))], axis=-1)


def png(a):
    """The bytes of the pixels are the official codes. Written by hand: for flat areas of few colours the filters that
    Pillow tries on every row give larger files, twenty times slower."""
    def part(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    height, width = a.shape
    palette = bytes(v for code in range(max(CLASSES) + 1) for v in CLASSES.get(code, (0, 0, 0)))
    rows = np.concatenate([np.zeros((height, 1), np.uint8), a], axis=1).tobytes()
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0)) + part(b"PLTE", palette)
            + part(b"tRNS", b"\0") + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b""))


def webp(a):
    seen = a[..., 3] > 0
    if seen.any() and not seen.all():  # otherwise the black of missing pixels bleeds into their neighbours
        a = a.copy()
        a[~seen, :3] = a[seen, :3].mean(axis=0)
    out = io.BytesIO()
    Image.fromarray(a).save(out, "WEBP", quality=80, method=4)
    return out.getvalue()


class Layer:
    def __init__(self, name, title, url, size, full_zoom, bands, colour, halve, encode, kind, default_zoom):
        self.name, self.title, self.url = name, title, url
        self.size = size            # degrees covered by a file
        self.full_zoom = full_zoom  # the zoom level that shows every pixel of the source
        self.bands, self.colour, self.halve, self.encode, self.kind = bands, colour, halve, encode, kind
        self.default_zoom = default_zoom

    def file(self, lon, lat):
        ns, ew = "N" if lat >= 0 else "S", "E" if lon >= 0 else "W"
        return self.url.format(lat=f"{ns}{abs(lat):02}", lon=f"{ew}{abs(lon):03}")

    def width_needed(self, zoom):
        """Pixels across a file, to have one for each pixel of the tiles. The full size is 3% more than its zoom needs."""
        return SIDE * 2 ** zoom * self.size / 360


LAYERS = [
    Layer("landcover", "Land cover 2021",
          "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{lat}{lon}_Map.tif",
          3, 14, 1, lambda pixels: pixels[..., 0], majority, png, TileType.PNG, 14),
    Layer("satellite", "Sentinel-2 2021",
          "https://esa-worldcover-s2.s3.eu-central-1.amazonaws.com/rgbnir/2021/{lat}/ESA_WorldCover_10m_2021_v200_{lat}{lon}_S2RGBNIR.tif",
          1, 14, 4, natural_colour, average, webp, TileType.WEBP, 12),
]


# ---------- Tiles ----------

def longitudes(z, x, n):
    """Middle of the n pixels to the right of the west edge of column x."""
    return (x + (np.arange(n) + 0.5) / SIDE) * 360 / 2 ** z - 180


def latitudes(z, y, n):
    return np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (y + (np.arange(n) + 0.5) / SIDE) / 2 ** z))))


def tile_bounds(z, x, y):
    def lat(row):
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * row / 2 ** z))))
    size = 360 / 2 ** z
    return x * size - 180, lat(y + 1), (x + 1) * size - 180, lat(y)


def children(z, x, y):
    return [(z + 1, 2 * x + i, 2 * y + j) for j in (0, 1) for i in (0, 1)]


def tiles_over(area, max_zoom):
    """Every tile from zoom 0 to max_zoom touching the area."""
    level, found = [(0, 0, 0)], []
    while level:
        level = [t for t in level if area.intersects(box(*tile_bounds(*t)))]
        found += level
        level = [c for t in level if t[0] < max_zoom for c in children(*t)]
    return found


def groups(values):
    """[(value, slice)] for each run of equal values."""
    edges = [0, *(np.flatnonzero(np.diff(values)) + 1), len(values)]
    return [(int(values[a]), slice(int(a), int(b))) for a, b in zip(edges, edges[1:])]


# ---------- Download ----------

def fetch(url, start, size):
    """Part of a file, or None when there is no such file."""
    request = urllib.request.Request(url, headers={"Range": f"bytes={start}-{start + size - 1}"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(request, timeout=60) as r:
                if r.status != 206:
                    raise OSError(f"HTTP {r.status} instead of a part of the file")
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            error = e
        except (OSError, HTTPException) as e:  # the latter for an answer cut short
            error = e
        if attempt < 5:
            time.sleep(2 ** attempt)
    raise SystemExit(f"ERROR: {url}: {error}. Start again to resume")


def read(path):
    """None when there is no such file."""
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def write(path, data):
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)


class Source:
    """The files of a layer over an area. Headers and blocks are kept in the cache."""

    def __init__(self, layer, cache, area):
        self.layer, self.cache, self.known = layer, cache, {}
        west, south, east, north = (int(v // layer.size) * layer.size for v in area.bounds)
        self.corners = {(x, y) for x in range(west, east + 1, layer.size) for y in range(south, north + 1, layer.size)
                        if area.intersects(box(x, y, x + layer.size, y + layer.size))}

    def cog(self, corner):
        """None where there is no file, as in the open sea, or none of use."""
        if corner not in self.corners:
            return None
        if corner not in self.known:
            path = os.path.join(self.cache, "head-{}-{}".format(*corner))
            if not os.path.exists(path):
                write(path, fetch(self.layer.file(*corner), 0, HEAD) or b"")
            head = read(path)
            cog = Cog(head) if head else None
            if cog and cog.bands != self.layer.bands:
                raise SystemExit(f"ERROR: {self.layer.file(*corner)} has {cog.bands} bands")
            self.known[corner] = cog
        return self.known[corner]

    def path(self, block):
        return os.path.join(self.cache, "block-{}-{}-{}-{}-{}".format(*block))

    def requests(self, blocks):
        """[(corner, start, size, [(block, offset, size)])], neighbours in a file together."""
        found = []
        for block in sorted(blocks, key=lambda b: (b[:2], self.cog(b[:2]).position(*b[2:])[0])):
            offset, size = self.cog(block[:2]).position(*block[2:])
            last = found[-1] if found else None
            if last and last[0] == block[:2] and offset - last[1] - last[2] <= GAP and offset + size - last[1] <= REQUEST:
                found[-1] = (last[0], last[1], offset + size - last[1], [*last[3], (block, offset, size)])
            else:
                found.append((block[:2], offset, size, [(block, offset, size)]))
        return found

    def download(self, blocks, pool):
        """[future], each with a number of bytes."""
        def get(request):
            corner, start, size, parts = request
            data = fetch(self.layer.file(*corner), start, size)
            if data is None or len(data) != size:
                raise SystemExit(f"ERROR: {self.layer.file(*corner)} changed during the download. Start again")
            for block, offset, length in parts:
                write(self.path(block), data[offset - start:offset - start + length])
            return size
        return [pool.submit(get, r) for r in self.requests(blocks)]


class Chunk:
    """The tiles of the largest zoom under one tile `corner`, and those between the two."""

    def __init__(self, corner, zoom, tiles):
        self.corner, self.zoom, self.tiles = corner, zoom, tiles
        self.across = 2 ** (zoom - corner[0])
        self.x, self.y = corner[1] * self.across, corner[2] * self.across

    def pieces(self, source):
        """[(block, rows, columns, rows in the block, columns in the block)] for every block that a tile needs."""
        size, n = source.layer.size, self.across * SIDE
        needed = np.zeros((self.across, self.across), bool)
        for _, x, y in self.tiles:
            needed[y - self.y, x - self.x] = True

        def touched(rows, columns):
            return needed[rows.start // SIDE:(rows.stop - 1) // SIDE + 1, columns.start // SIDE:(columns.stop - 1) // SIDE + 1].any()

        # Files are named after their south-west corner, blocks and pixels count from the north-west one.
        east, north = longitudes(self.zoom, self.x, n) / size, latitudes(self.zoom, self.y, n) / size
        found = []
        for (south, rows), (west, columns) in itertools.product(groups(np.floor(north).astype(int)), groups(np.floor(east).astype(int))):
            cog = source.cog((west * size, south * size)) if touched(rows, columns) else None
            if not cog:
                continue
            level = cog.level(source.layer.width_needed(self.zoom))
            width = cog.widths[level]
            down = np.clip(((south + 1 - north[rows]) * width).astype(int), 0, width - 1)
            along = np.clip(((east[columns] - west) * width).astype(int), 0, width - 1)
            for (row, r), (column, c) in itertools.product(groups(down // cog.block), groups(along // cog.block)):
                here = slice(rows.start + r.start, rows.start + r.stop), slice(columns.start + c.start, columns.start + c.stop)
                if touched(*here) and cog.position(level, column, row)[1]:
                    found.append(((west * size, south * size, level, column, row), *here, down[r] % cog.block, along[c] % cog.block))
        return found

    def draw(self, source, pieces):
        layer, n = source.layer, self.across * SIDE
        picture = np.zeros((n, n, 4) if layer.bands > 1 else (n, n), np.uint8)
        for block, rows, columns, in_rows, in_columns in pieces:
            pixels = source.cog(block[:2]).decode(read(source.path(block)))
            picture[rows, columns] = layer.colour(pixels[in_rows][:, in_columns])
        return picture


def tile_path(cache, z, x, y):
    return os.path.join(cache, f"tile-{z}-{x}-{y}")


def cut(layer, cache, picture, z, x, y, wanted):
    """Writes the tiles of a picture whose corner is tile x, y. Tiles without any data are not written."""
    for j, i in itertools.product(range(picture.shape[0] // SIDE), range(picture.shape[1] // SIDE)):
        part = picture[j * SIDE:(j + 1) * SIDE, i * SIDE:(i + 1) * SIDE]
        if (z, x + i, y + j) in wanted and part.any():
            write(tile_path(cache, z, x + i, y + j), layer.encode(part))


def build(chunk, source, pieces, wanted):
    """Makes the tiles of a chunk, and keeps its corner tile for the zoom levels above. That file marks the chunk as done."""
    layer, cache = source.layer, source.cache
    z, x, y = chunk.zoom, chunk.x, chunk.y
    if pieces:
        picture = chunk.draw(source, pieces)
        for j, i in itertools.product(range(chunk.across), repeat=2):  # a block also reaches tiles outside the area
            if (z, x + i, y + j) not in wanted:
                picture[j * SIDE:(j + 1) * SIDE, i * SIDE:(i + 1) * SIDE] = 0
        cut(layer, cache, picture, z, x, y, wanted)
        while z > chunk.corner[0]:
            z, x, y, picture = z - 1, x // 2, y // 2, layer.halve(picture)
            cut(layer, cache, picture, z, x, y, wanted)
    else:
        picture = np.zeros(0, np.uint8)
    out = io.BytesIO()
    np.save(out, picture)
    write(os.path.join(cache, "top-{}-{}-{}.npy".format(*chunk.corner)), out.getvalue())


def overview(layer, cache, tile, top_zoom, wanted):
    """Makes the tiles above the chunks. Returns the picture of the tile, None without data."""
    z, x, y = tile
    if z == top_zoom:
        path = os.path.join(cache, f"top-{z}-{x}-{y}.npy")
        picture = np.load(path) if os.path.exists(path) else None
        return picture if picture is not None and picture.size else None
    parts = [overview(layer, cache, c, top_zoom, wanted) if c in wanted else None for c in children(*tile)]
    some = next((p for p in parts if p is not None), None)
    if some is None:
        return None
    parts = [np.zeros_like(some) if p is None else p for p in parts]
    picture = layer.halve(np.concatenate([np.concatenate(parts[:2], axis=1), np.concatenate(parts[2:], axis=1)]))
    cut(layer, cache, picture, z, x, y, wanted)
    return picture


def pack(layer, cache, tiles, zoom, bounds, target):
    west, south, east, north = bounds
    empty = layer.encode(np.zeros((SIDE, SIDE, 4) if layer.bands > 1 else (SIDE, SIDE), np.uint8))
    with open(target + ".part", "wb") as f:
        writer = Writer(f)
        for t in sorted(tiles, key=lambda t: zxy_to_tileid(*t)):
            writer.write_tile(zxy_to_tileid(*t), read(tile_path(cache, *t)) or empty)  # the archive holds `empty` once
        writer.finalize({
            "tile_type": layer.kind, "tile_compression": Compression.NONE,
            "min_zoom": 0, "max_zoom": zoom,
            "min_lon_e7": int(west * 1e7), "min_lat_e7": int(south * 1e7),
            "max_lon_e7": int(east * 1e7), "max_lat_e7": int(north * 1e7),
            "center_zoom": 5, "center_lon_e7": int(108 * 1e7), "center_lat_e7": int(16 * 1e7),
        }, {"name": layer.title, "attribution": ATTRIBUTION})
    os.replace(target + ".part", target)


def draw(name, source, chunks, tiles, wanted, network, workers):
    """Downloads the blocks and makes the tiles of every chunk, both at the same time."""
    list(network.map(source.cog, source.corners))
    plans = [chunk.pieces(source) for chunk in chunks]
    uses = collections.Counter(piece[0] for plan in plans for piece in plan)  # neighbouring chunks share blocks
    missing = {b for b in uses if not os.path.exists(source.path(b))}
    total = sum(source.cog(b[:2]).position(*b[2:])[1] for b in missing)
    print(f"{name}: {len(tiles)} tiles, {total / 1e6:.0f} MB to download", flush=True)
    done, said = 0, time.monotonic()
    downloads, jobs = collections.deque(), collections.deque()

    def start():
        nonlocal done
        chunk, plan, parts = downloads.popleft()
        done += sum(part.result() for part in parts)
        jobs.append((plan, workers.submit(build, chunk, source, plan, wanted)))

    def finish():
        plan, job = jobs.popleft()
        job.result()
        for piece in plan:
            uses[piece[0]] -= 1
            if not uses[piece[0]]:
                os.remove(source.path(piece[0]))

    for i, (chunk, plan) in enumerate(zip(chunks, plans), 1):
        blocks = {piece[0] for piece in plan} & missing
        missing -= blocks
        downloads.append((chunk, plan, source.download(blocks, network)))
        if len(downloads) == AHEAD:
            start()
        if len(jobs) > WORKERS:
            finish()
        if time.monotonic() - said > 15:
            said = time.monotonic()
            print(f"{name}: {done / 1e6:.0f} of {total / 1e6:.0f} MB, part {i} of {len(chunks)}", flush=True)
    while downloads:
        start()
    while jobs:
        finish()


def make(layer, area, zoom, out):
    target, stamp = os.path.join(out, layer.name + ".pmtiles"), os.path.join(out, layer.name + ".done")
    wanted = f"{zoom} {[round(v, 3) for v in area.bounds]}".encode()
    if os.path.exists(target) and read(stamp) == wanted:
        print(f"{layer.name}: already downloaded")
        return
    # A cache begun with other settings is of no use.
    cache = os.path.join(out, "cache-" + layer.name)
    settings = os.path.join(cache, "settings")
    if read(settings) != wanted:
        shutil.rmtree(cache, ignore_errors=True)
        os.makedirs(cache, exist_ok=True)
        write(settings, wanted)

    started = time.monotonic()
    tiles = tiles_over(prep(area), zoom)
    known, top_zoom = set(tiles), max(0, zoom - CHUNK)
    corners = collections.defaultdict(list)
    for z, x, y in tiles:
        if z == zoom:
            corners[top_zoom, x >> (zoom - top_zoom), y >> (zoom - top_zoom)].append((z, x, y))
    source = Source(layer, cache, area)
    chunks = [Chunk(corner, zoom, group) for corner, group in sorted(corners.items())
              if not os.path.exists(os.path.join(cache, "top-{}-{}-{}.npy".format(*corner)))]
    with ThreadPoolExecutor(16) as network, ThreadPoolExecutor(WORKERS) as workers:
        try:
            draw(layer.name, source, chunks, tiles, known, network, workers)
        except BaseException:
            network.shutdown(cancel_futures=True)
            raise
    overview(layer, cache, (0, 0, 0), top_zoom, known)
    pack(layer, cache, tiles, zoom, area.bounds, target)
    write(stamp, wanted)
    shutil.rmtree(cache)
    print(f"{target}: {os.path.getsize(target) / 1e6:.0f} MB in {time.monotonic() - started:.0f} s", flush=True)


def main(area_path, out):
    with open(area_path, encoding="utf-8") as f:
        area = shape(json.load(f)["features"][0]["geometry"])
    zooms = {}
    for layer in LAYERS:
        name = layer.name.upper() + "_MAX_ZOOM"
        zooms[layer.name] = int(os.environ.get(name) or layer.default_zoom)
        if not 0 <= zooms[layer.name] <= layer.full_zoom:
            raise SystemExit(f"ERROR: {name} must be between 0 and {layer.full_zoom}")
    for layer in LAYERS:
        make(layer, area, zooms[layer.name], out)


if __name__ == "__main__":
    main(*sys.argv[1:3])
