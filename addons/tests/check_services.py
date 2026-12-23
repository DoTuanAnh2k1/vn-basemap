#!/usr/bin/env python3
"""Check a running add-on over HTTP. Needs Python only. Exits with 1 if any check fails.

    python check_services.py search  [http://localhost:8081]
    python check_services.py routing [http://localhost:8082]
    python check_services.py gis     [http://localhost:8083 http://localhost:8084]
    python check_services.py terrain [http://localhost:8085]

Every add-on that knows about places must put Hoang Sa and Truong Sa in Vietnam.
"""
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LABELS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "build", "sovereignty-labels.geojson")
FOREIGN_SCRIPT = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯฀-๿]")
PROVINCES = {"hoang-sa": "Đà Nẵng", "truong-sa": "Khánh Hòa"}
OUTSIDE = [("Sanya", 109.51, 18.25), ("Puerto Princesa", 118.74, 9.74)]
failures = []


def check(ok, text):
    print("ok  " if ok else "FAIL", text)
    if not ok:
        failures.append(text)
    return ok


def get(url, **params):
    """(status, content type, body). Waits up to a minute for a service that is still starting."""
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for attempt in range(30):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type", ""), e.read()
        except OSError as e:
            if attempt == 29 or not isinstance(getattr(e, "reason", e), ConnectionError):
                raise
            time.sleep(2)


def get_json(url, **params):
    status, _, body = get(url, **params)
    if status != 200:
        check(False, f"{url} {params}: HTTP {status} {body[:200]!r}")
        return None
    return json.loads(body)


def labels(rank):
    """[(name, "hoang-sa" or "truong-sa", lon, lat)]"""
    with open(LABELS, encoding="utf-8") as f:
        features = json.load(f)["features"]
    return [(p["label"], next(g for g in PROVINCES if p["group"].startswith(g)), *f["geometry"]["coordinates"])
            for f in features for p in [f["properties"]] if p.get("rank") == rank]


def open_sea():
    """Points in the open sea of both archipelagos, away from any island: (area, lon, lat)."""
    return [("hoang-sa", 111.2, 17.1), ("hoang-sa", 112.0, 16.2), ("hoang-sa", 113.0, 15.7),
            ("truong-sa", 111.6, 7.2), ("truong-sa", 113.5, 9.3), ("truong-sa", 116.3, 9.0), ("truong-sa", 116.8, 11.8)]


def tile_of(lon, lat, z):
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2
    return f"{z}/{int((lon + 180) / 360 * 2 ** z)}/{int(y * 2 ** z)}"


def check_search(base="http://localhost:8081"):
    def search(q):
        return get_json(f"{base}/search", q=q, format="jsonv2", addressdetails=1, limit=20) or []

    seen = []
    for name, group, lon, lat in labels("island"):
        found = search(name)
        seen += found
        near = [r for r in found if name in r["display_name"]
                and abs(float(r["lon"]) - lon) < 0.05 and abs(float(r["lat"]) - lat) < 0.05]
        check(near and near[0]["address"].get("country_code") == "vn" and PROVINCES[group] in near[0]["display_name"],
              f"search {name}: {near[0]['display_name'] if near else 'not found'}")
    for name, group in (("Hoàng Sa", "hoang-sa"), ("Trường Sa", "truong-sa"), ("Quần đảo Hoàng Sa", "hoang-sa"),
                        ("Quần đảo Trường Sa", "truong-sa"), ("Đặc khu Hoàng Sa", "hoang-sa"),
                        ("Đặc khu Trường Sa", "truong-sa")):
        found = search(name)
        seen += found
        first = found[0] if found else None
        check(first and float(first["lon"]) > 110.9 and PROVINCES[group] in first["display_name"],
              f"first result for {name}: {first['display_name'] if first else 'none'}")
    # The country and the province are right for any name in the archipelagos: foreign names must find nothing there.
    for q in ("三沙市", "西沙群岛", "南沙群岛", "Sansha", "Xisha", "Nansha", "Kalayaan"):
        found = search(q)
        seen += found
        there = [r["display_name"] for r in found if float(r["lon"]) > 110.9]
        check(not there, f"{q} finds nothing in the archipelagos {there[:3]}")

    for group, lon, lat in [(g, x, y) for _, g, x, y in labels("island")] + open_sea():
        r = get_json(f"{base}/reverse", lon=lon, lat=lat, format="jsonv2", zoom=14) or {}
        seen.append(r)
        check(r.get("address", {}).get("country_code") == "vn" and PROVINCES[group] in r.get("display_name", ""),
              f"address of {lat}, {lon}: {r.get('display_name', r)}")
    for name, lon, lat in (("Hà Nội", 105.8525, 21.0288), ("Hồ Chí Minh", 106.7009, 10.7769)):
        r = get_json(f"{base}/reverse", lon=lon, lat=lat, format="jsonv2") or {}
        check(name in r.get("display_name", ""), f"address of {lat}, {lon}: {r.get('display_name', r)}")
    for name, lon, lat in OUTSIDE:
        r = get_json(f"{base}/reverse", lon=lon, lat=lat, format="jsonv2") or {}
        check("error" in r, f"no address at {name}, so the country table of Nominatim is replaced: {r.get('display_name', r)}")
    other = [r.get("display_name", r) for r in seen if r.get("address", {}).get("country_code") != "vn"]
    check(not other, f"no result outside Vietnam {other[:5]}")
    foreign = [r["display_name"] for r in seen if FOREIGN_SCRIPT.search(r.get("display_name", ""))]
    check(not foreign, f"no foreign script in results {foreign[:5]}")


def check_routing(base="http://localhost:8082"):
    def ask(action, **body):
        return get_json(f"{base}/{action}", json=json.dumps(body))

    hanoi, saigon = {"lon": 105.8525, "lat": 21.0288}, {"lon": 106.7009, "lat": 10.7769}
    trip = (ask("route", locations=[hanoi, saigon], costing="auto", language="vi-VN") or {}).get("trip")
    if check(trip, "route Hà Nội - Hồ Chí Minh"):
        km = trip["summary"]["length"]
        check(1400 < km < 2000, f"its length: {km:.0f} km")
        print("    ", trip["legs"][0]["maneuvers"][0]["instruction"])
    a, b = {"lon": 108.2022, "lat": 16.0544}, {"lon": 108.2478, "lat": 16.0610}
    for costing in ("motor_scooter", "bicycle", "pedestrian"):
        trip = (ask("route", locations=[a, b], costing=costing) or {}).get("trip")
        check(trip and 2 < trip["summary"]["length"] < 20, f"route in Đà Nẵng, {costing}")
    area = ask("isochrone", locations=[a], costing="motor_scooter", contours=[{"time": 15}], polygons=True)
    check(area and area["features"][0]["geometry"]["type"] == "Polygon", "area within 15 minutes")
    table = ask("sources_to_targets", sources=[a], targets=[a, b], costing="auto")
    check(table and table["sources_to_targets"][0][1]["distance"] > 0, "distance table")


def check_gis(features="http://localhost:8083", tiles="http://localhost:8084"):
    def items(path, **params):
        return (get_json(f"{features}/{path}/items.json", **params) or {}).get("features") or []

    for group, lon, lat in [(g, x, y) for _, g, x, y in labels("island")] + open_sea():
        found = items("functions/locate", lon=lon, lat=lat)
        p = found[0]["properties"] if found else {}
        check(p.get("country") == "Việt Nam" and PROVINCES[group] in (p.get("province") or "")
              and (p.get("commune") or "").startswith("Đặc khu"), f"locate {lat}, {lon}: {p}")
    check(len(items("collections/vn.provinces", limit=100)) == 34, "34 provinces")
    check(len(items("collections/vn.islands", limit=100)) == len(labels("island")), "every island")
    found = items("collections/vn.communes", province="Thành phố Đà Nẵng", limit=1000)
    check("Đặc khu Hoàng Sa" in [f["properties"]["full_name"] for f in found], f"{len(found)} communes of Đà Nẵng, with Hoàng Sa")
    found = items("functions/nearby", lon=105.8525, lat=21.0288, radius=1000, tag="amenity", value="cafe")
    check(found and found[0]["properties"]["kind"] == "cafe", f"{len(found)} cafés near Hoàn Kiếm lake")
    # Same reference values as vn2000.test.mjs. In Ho Chi Minh City PROJ would choose other parameters by itself.
    for name, lon, lat, x, y, meridian in (("Trường Sa Lớn", 111.92, 8.645, 957952.93549, 903962.40855, 108.25),
                                           ("Phú Lâm", 112.339, 16.834, 1867548.55246, 989285.32493, 107.75),
                                           ("Hồ Chí Minh", 106.7009, 10.7769, 1191942.30496, 603797.26074, 105.75)):
        found = items("functions/from_vn2000", x=x, y=y, meridian=meridian)
        p = found[0]["properties"] if found else {"lon": 0, "lat": 0}
        check(abs(p["lon"] - lon) < 1e-7 and abs(p["lat"] - lat) < 1e-7, f"VN-2000 of {name}: {p}")
    status, _, _ = get(f"{features}/collections/vn.data_version/items.json")
    check(status == 404, "internal table not published")

    catalog = (get_json(f"{tiles}/catalog") or {}).get("tiles", {})
    for table in ("provinces", "communes", "islands", "lines"):
        check(table in catalog, f"tiles of {table}")
    for _, group, lon, lat in labels("archipelago"):
        zone = {"hoang-sa": "Đặc khu Hoàng Sa", "truong-sa": "Đặc khu Trường Sa"}[group]
        for table in ("islands", "communes"):
            status, _, body = get(f"{tiles}/{table}/{tile_of(lon, lat, 6)}")
            check(status == 200 and zone.encode() in body, f"{zone} in the tile of {table}: HTTP {status}, {len(body)} bytes")


def check_terrain(base="http://localhost:8085"):
    info = get_json(f"{base}/elevation") or {}
    check(info.get("maxzoom", 0) >= 8, f"zoom {info.get('minzoom')}-{info.get('maxzoom')}")
    check("Terrain Tiles" in info.get("attribution", ""), "attribution of the elevation data")
    points = [("Fansipan", 103.775, 22.303)] + [(n.replace("\n", " "), x, y) for n, _, x, y in labels("archipelago")]
    for name, lon, lat in points:
        status, kind, body = get(f"{base}/elevation/{tile_of(lon, lat, 8)}")
        check(status == 200 and kind == "image/png", f"elevation at {name}: HTTP {status}, {kind}, {len(body)} bytes")
    status, _, body = get(f"{base}/contours/{tile_of(103.775, 22.303, 10)}")
    check(status == 200 and b"contour" in body and b"major" in body, f"contours at Fansipan: HTTP {status}, {len(body)} bytes")


if __name__ == "__main__":
    checks = {"search": check_search, "routing": check_routing, "gis": check_gis, "terrain": check_terrain}
    if len(sys.argv) < 2 or sys.argv[1] not in checks:
        sys.exit(__doc__)
    checks[sys.argv[1]](*sys.argv[2:])
    print(f"\n{len(failures)} CHECKS FAILED" if failures else "\nALL CHECKS PASSED")
    sys.exit(1 if failures else 0)
