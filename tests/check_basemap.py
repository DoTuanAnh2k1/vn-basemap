#!/usr/bin/env python3
"""Check a freshly built basemap: Hoang Sa / Truong Sa and current administrative units.

    python check_basemap.py <vn.pmtiles> <reefs.pmtiles> <style.json> <sovereignty-areas.geojson> <east-sea.geojson> [package-dir [vietnam.geojson]]

package-dir (optional) holds fonts/ and sprites/ as the tileserver reads them. When given, offline
use is checked too (no external URL in the style, Vietnamese glyph ranges and sprite present).

vietnam.geojson (optional) is the outline of the Vietnam-only map. When given, settlement names
outside it are an error.

Exits with 1 if any check fails. Checks:
  1. Tiles lying entirely inside the two archipelago areas (all of z5-z12, a sample of z13-14): no
     named object in label layers, no ferry route, no Han or other foreign script in attributes.
  2. The reef layer has features in both archipelagos.
  3. Open East Sea (z5-z12): no foreign script, no "South China Sea", and the sea is named "Biển Đông".
     Elsewhere, no sea or bay has a foreign name next to its Vietnamese one (z8, and z9 in the gulf).
  4. Style: both sovereignty labels present, exactly the 34 current provinces, the OSM province label
     layer removed, and the `within` safety net on place/water_name labels.
"""
import gzip
import json
import math
import os
import random
import re
import sys

import mapbox_vector_tile
from pmtiles.reader import MmapSource, Reader
from shapely.geometry import Point, box, shape

PROVINCES = {
    "Hà Nội", "Hồ Chí Minh", "Hải Phòng", "Đà Nẵng", "Cần Thơ", "Huế", "Đồng Nai", "Quảng Ninh",
    "Bắc Ninh", "An Giang", "Cao Bằng", "Cà Mau", "Gia Lai", "Hà Tĩnh", "Hưng Yên", "Khánh Hòa",
    "Lai Châu", "Lào Cai", "Lâm Đồng", "Lạng Sơn", "Nghệ An", "Ninh Bình", "Phú Thọ", "Quảng Ngãi",
    "Quảng Trị", "Sơn La", "Thanh Hóa", "Thái Nguyên", "Tuyên Quang", "Tây Ninh", "Vĩnh Long",
    "Điện Biên", "Đắk Lắk", "Đồng Tháp",
}
MIN_COMMUNES = 3200
LABEL_LAYERS = {"place", "water_name", "transportation_name", "poi", "aerodrome_label",
                "mountain_peak", "housenumber", "park"}
REQUIRED_LAYERS = ("sea-name", "sovereignty-archipelago", "sovereignty-island", "reef-fill", "label-province",
                   "label-commune", "boundary-province")
# Basic Latin, ă/đ/ơ/ư, combining marks, Latin Extended Additional (ạ ả ấ ầ ...).
VIETNAMESE_RANGES = ("0-255", "256-511", "768-1023", "7680-7935")
FOREIGN_SCRIPT = re.compile("[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\u0e00-\u0e7f\U00020000-\U0002ffff]")
failures = []


def fail(msg):
    failures.append(msg)
    print("FAIL", msg)


def tile_at(lon, lat, z):
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def tile_box(z, x, y):
    n = 2 ** z
    lon0, lon1 = x / n * 360 - 180, (x + 1) / n * 360 - 180
    lat0 = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    lat1 = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return box(lon0, lat0, lon1, lat1)


def decode(reader, z, x, y):
    b = reader.get(z, x, y)
    return decode_bytes(b) if b else {}


def decode_bytes(b):
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    return mapbox_vector_tile.decode(b, default_options={"y_coord_down": True})


def vertices(geom):
    """Every vertex (in tile coordinates) of a decoded geometry."""
    c = geom["coordinates"]
    if geom["type"] == "Point":
        return [c]
    out = []

    def walk(v):
        if v and isinstance(v[0], (int, float)):
            out.append(v)
        else:
            for w in v:
                walk(w)
    walk(c)
    return out


def to_lon_lat(z, x, y, ext, xt, yt):
    n = 2 ** z
    gx, gy = (x + xt / ext) / n, (y + yt / ext) / n
    return gx * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * gy))))


def tiles_in(area, z, sample=None, touching=False):
    minx, miny, maxx, maxy = area.bounds
    x0, y1 = tile_at(minx, miny, z)
    x1, y0 = tile_at(maxx, maxy, z)
    match = area.intersects if touching else area.contains
    tiles = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1) if match(tile_box(z, x, y))]
    if sample and len(tiles) > sample:
        random.seed(z)
        tiles = random.sample(tiles, sample)
    return tiles


def check_tiles(vn, area):
    total = 0
    for z in range(5, 15):
        for x, y in tiles_in(area, z, sample=None if z <= 12 else 400):
            total += 1
            for layer, d in decode(vn, z, x, y).items():
                ext = d.get("extent", 4096)
                for f in d.get("features", []):
                    # Tiles carry a buffer: only look at objects with a vertex inside the area.
                    if not any(area.contains(Point(*to_lon_lat(z, x, y, ext, *v)))
                               for v in vertices(f["geometry"])):
                        continue
                    p = f.get("properties", {})
                    if layer in LABEL_LAYERS:
                        names = {k: v for k, v in p.items() if k.startswith("name") and v}
                        if names:
                            fail(f"z{z}/{x}/{y} layer {layer} still has names {names}")
                    if layer.startswith("transportation") and p.get("class") == "ferry":
                        fail(f"z{z}/{x}/{y} still has a ferry route")
                    for k, v in p.items():
                        if isinstance(v, str) and FOREIGN_SCRIPT.search(v):
                            fail(f"z{z}/{x}/{y} layer {layer} foreign script {k}={v}")
    if total == 0:
        fail("no tile inside the area was checked")
    print(f"checked {total} tiles entirely inside the area")


def check_sea(vn, area):
    """The open sea around the archipelagos: only the Vietnamese name of the sea, nothing in Chinese."""
    bad, seas, total = {}, set(), 0
    empty = set()  # most tiles are the same few bytes of plain water: decode those once
    for z in range(5, 13):
        for x, y in tiles_in(area, z, touching=True):
            total += 1
            raw = vn.get(z, x, y)
            if not raw or raw in empty:
                continue
            named = False
            for layer, d in decode_bytes(raw).items():
                ext = d.get("extent", 4096)
                for f in d.get("features", []):
                    p = f.get("properties", {})
                    text = [v for v in p.values() if isinstance(v, str)]
                    foreign = any(FOREIGN_SCRIPT.search(v) or "South China Sea" in v for v in text)
                    is_sea = layer == "water_name" and p.get("class") == "sea"
                    if not foreign and not is_sea:
                        continue
                    named = True
                    if not any(area.contains(Point(*to_lon_lat(z, x, y, ext, *v)))
                               for v in vertices(f["geometry"])):
                        continue
                    if foreign:
                        bad.setdefault((layer, p.get("name")), f"z{z}/{x}/{y}")
                    if is_sea:
                        seas.add(p.get("name"))
            if not named:
                empty.add(raw)
    for (layer, name), tile in bad.items():
        fail(f"{tile} layer {layer} foreign name in the East Sea: {name}")
    if seas != {"Biển Đông"}:
        fail(f"the sea must be named Biển Đông only, found {sorted(map(str, seas))}")
    print(f"checked {total} tiles of the East Sea")


def check_mixed_names(vn):
    """Seas and bays: "北部湾 Vịnh Bắc Bộ" must be plain "Vịnh Bắc Bộ"."""
    found = set()
    # The Vietnam-only map has the name of the gulf from z9: its outline is cut at the border.
    gulf = [(9, x, y) for x, y in tiles_in(box(105.5, 17, 110, 21.8), 9, touching=True)]
    for z, x, y in [(8, x, y) for x, y in tiles_in(box(100, 4, 118.8, 24.5), 8, touching=True)] + gulf:
        for f in decode(vn, z, x, y).get("water_name", {}).get("features", []):
            name, vi = f["properties"].get("name", ""), f["properties"].get("name:vi")
            found.add(name)
            if vi and vi in name and FOREIGN_SCRIPT.search(name):
                fail(f"z{z}/{x}/{y} water name mixes scripts: {name}")
    if "Vịnh Bắc Bộ" not in found:
        fail("Vịnh Bắc Bộ is missing")


def check_reefs(reefs, areas):
    z = 7
    for name, area in areas:
        n = sum(len(decode(reefs, z, x, y).get("reefs", {}).get("features", []))
                for x, y in tiles_in(area, z, touching=True))
        if n == 0:
            fail(f"reef layer has nothing in {name}")
        else:
            print(f"ok reef layer has {n} features in {name} (z{z})")


def check_style(style):
    layers = {l["id"] for l in style["layers"]}
    if "label_state" in layers:
        fail("OSM province label layer (label_state) is still there")
    for id_ in REQUIRED_LAYERS:
        if id_ not in layers:
            fail(f"missing layer {id_}")
    labels = [f["properties"].get("label", "") for f in style["sources"]["vn_sovereignty"]["data"]["features"]]
    for name in ("QUẦN ĐẢO HOÀNG SA\n(VIỆT NAM)", "QUẦN ĐẢO TRƯỜNG SA\n(VIỆT NAM)", "Biển Đông"):
        if name not in labels:
            fail(f"missing label {name!r}")
    admin = [f["properties"] for f in style["sources"]["vn_admin"]["data"]["features"]]
    provinces = {p["name"] for p in admin if p["kind"] == "province"}
    if provinces != PROVINCES:
        fail(f"provinces differ: extra {sorted(provinces - PROVINCES)} missing {sorted(PROVINCES - provinces)}")
    else:
        print(f"ok {len(provinces)} current provinces")
    communes = [p for p in admin if p["kind"] == "commune"]
    zones = [p for p in communes if p["name"].startswith("Đặc khu")]
    print(f"{len(communes)} communes, wards and special zones ({len(zones)} special zones)")
    if len(communes) < MIN_COMMUNES:
        fail(f"only {len(communes)} commune-level units")
    if not any(l.get("source-layer") in ("place", "water_name") and l["type"] == "symbol"
               and "within" in json.dumps(l.get("filter")) for l in style["layers"]):
        fail("place/water_name labels have no `within` safety net")


def check_vietnam_only(vn, area):
    """Settlement labels must be inside the outline: neighbouring countries stay blank."""
    z, inside, margin = 8, 0, area.buffer(0.02)
    for x, y in tiles_in(area.envelope.buffer(1), z, touching=True):
        d = decode(vn, z, x, y).get("place", {})
        for f in d.get("features", []):
            p = Point(*to_lon_lat(z, x, y, d.get("extent", 4096), *f["geometry"]["coordinates"]))
            if margin.contains(p):
                inside += 1
            else:
                fail(f"z{z}/{x}/{y} place outside Vietnam: {f['properties'].get('name')}")
    if inside == 0:
        fail("no settlement in Vietnam")
    print(f"{inside} settlement labels inside Vietnam at z{z}")


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def check_offline(style, root):
    """The style has no Internet URL; fonts and sprite are in the tileserver directory."""
    external = [u for u in _strings(style) if u.startswith(("http://", "https://"))]
    if external:
        fail(f"style still points at the Internet: {external[:3]}")
    fonts = set()
    for l in style["layers"]:
        layout = l.get("layout", {})
        fonts.update(s for s in _strings(layout.get("text-font", [])) if s.startswith(("Noto", "Open")))
        fonts.update(s for s in _strings(layout.get("text-field", [])) if s.startswith("Noto Sans"))
    for f in sorted(fonts):
        missing = [r for r in VIETNAMESE_RANGES if not os.path.isfile(os.path.join(root, "fonts", f, r + ".pbf"))]
        if missing:
            fail(f"font {f} is missing ranges {missing}")
    print(f"fonts used: {sorted(fonts)}")
    sprite = os.path.join(root, "sprites", style["sprite"])
    missing = [ext for ext in (".json", ".png", "@2x.json", "@2x.png") if not os.path.isfile(sprite + ext)]
    if missing:
        fail(f"missing sprite files {missing}")
        return
    with open(sprite + ".json", encoding="utf-8") as f:
        icons = set(json.load(f))
    used = {l["layout"]["icon-image"] for l in style["layers"]
            if isinstance(l.get("layout", {}).get("icon-image"), str)}
    if used - icons:
        fail(f"sprite is missing icons {sorted(used - icons)}")
    print(f"sprite has {len(icons)} icons")


def main(vn_path, reefs_path, style_path, areas_path, sea_path, root=None, vietnam_path=None):
    with open(areas_path, encoding="utf-8") as f:
        geom = shape(json.load(f)["features"][0]["geometry"])
    areas = list(zip(("Hoang Sa", "Truong Sa"), geom.geoms))
    with open(vn_path, "rb") as f1, open(reefs_path, "rb") as f2:
        vn, reefs = Reader(MmapSource(f1)), Reader(MmapSource(f2))
        for name, area in areas:
            print(f"-- {name}")
            check_tiles(vn, area)
        print("-- East Sea")
        with open(sea_path, encoding="utf-8") as f:
            check_sea(vn, shape(json.load(f)["features"][0]["geometry"]))
        check_mixed_names(vn)
        check_reefs(reefs, areas)
        if vietnam_path:
            with open(vietnam_path, encoding="utf-8") as f:
                check_vietnam_only(vn, shape(json.load(f)["features"][0]["geometry"]))
    with open(style_path, encoding="utf-8") as f:
        style = json.load(f)
    check_style(style)
    if root:
        check_offline(style, root)
    print(f"\n{len(failures)} CHECKS FAILED" if failures else "\nALL CHECKS PASSED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:8]))
