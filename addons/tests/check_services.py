#!/usr/bin/env python3
"""Check a running add-on over HTTP. Needs Python only. Exits with 1 if any check fails.

    python check_services.py search  [http://localhost:8081]
    python check_services.py routing [http://localhost:8082]
    python check_services.py gis     [http://localhost:8083 http://localhost:8084]
    python check_services.py terrain [http://localhost:8085]
    python check_services.py wms     [http://localhost:8087/mapproxy]
    python check_services.py address [http://localhost:8086]
    python check_services.py population [http://localhost:8083 http://localhost:8084]    after loading it into gis
    python check_services.py buildings [http://localhost:8083 http://localhost:8084]     after loading file 3199
    python check_services.py imagery [http://localhost:8089]

Every add-on that knows about places must put Hoang Sa and Truong Sa in Vietnam.
"""
import json
import math
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib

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
        # Spaces as %20: Valhalla does not read a plus sign as one.
        url += "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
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
    found = items("functions/nearby", lon=103.8524, lat=21.8539, radius=500, tag="amenity", value="school")
    check("Trung học phổ thông Mường Kim" in [f["properties"]["name"] for f in found], "a place of build/extra-places.tsv")
    # Same reference values as vn2000.test.mjs. In Ho Chi Minh City PROJ would choose other parameters by itself.
    for name, lon, lat, x, y, meridian in (("Trường Sa Lớn", 111.92, 8.645, 957952.93549, 903962.40855, 108.25),
                                           ("Phú Lâm", 112.339, 16.834, 1867548.55246, 989285.32493, 107.75),
                                           ("Hồ Chí Minh", 106.7009, 10.7769, 1191942.30496, 603797.26074, 105.75)):
        found = items("functions/from_vn2000", x=x, y=y, meridian=meridian)
        p = found[0]["properties"] if found else {"lon": 0, "lat": 0}
        check(abs(p["lon"] - lon) < 1e-7 and abs(p["lat"] - lat) < 1e-7, f"VN-2000 of {name}: {p}")
    for page in ("collections/vn.islands/items.html", "functions/locate/items.html"):
        status, _, body = get(f"{features}/{page}")
        base = re.search(rb'BASEMAP_URL\s*=\s*("[^"]*")', body)
        base = json.loads(base.group(1)) if base else ""
        check(status == 200 and "/styles/vn/" in base and "localhost" in base, f"base map of {page}: {base or body[:200]}")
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


# Average population in 2025, thousands: abridged Statistical Yearbook 2025 of the National Statistics Office,
# https://www.nso.gov.vn/default/2026/09/nien-giam-thong-ke-tom-tat-2025/, former provinces added up.
OFFICIAL = {"Hà Nội": 8857.5, "Hồ Chí Minh": 13803.7, "Bắc Ninh": 3572.3, "Đà Nẵng": 2856.4, "Khánh Hòa": 1898.5,
            "Đồng Tháp": 3403.8, "Lai Châu": 501.2}
OFFICIAL_TOTAL = 102345.3


def check_population(features="http://localhost:8083", tiles="http://localhost:8084"):
    def items(path, **params):
        return [f["properties"] for f in (get_json(f"{features}/{path}/items.json", **params) or {}).get("features") or []]

    def ask(**params):
        return (items("functions/population", **params) or [{}])[0]

    def box(west, south, east, north):
        ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
        return ask(area=json.dumps({"type": "Polygon", "coordinates": [ring]})).get("people") or 0

    for name, group, lon, lat in labels("island") + [("open sea", *p) for p in open_sea()]:
        p = ask(lon=lon, lat=lat, radius=2000)
        check("people" in p and p["people"] is None and p["no_data"] == 1 and f"{PROVINCES[group]}, Việt Nam" in p["note"]
              and "không có nghĩa là không có người ở" in p["note"], f"no data at {name} {lat}, {lon}: {p}")
    for name, lon, lat in OUTSIDE + [("sea between Khánh Hòa and Trường Sa", 110.3, 12)]:
        p = ask(lon=lon, lat=lat, radius=2000)
        check("people" in p and p["people"] is None and p["note"], f"no data at {name}: {p}")
    # The raster has one inhabited cell there, and the sea around it.
    for radius in (500, 20000):
        p = ask(lon=103.48, lat=9.3, radius=radius)
        check("people" in p and p["people"] is None and "Đặc khu Thổ Châu" in p["note"], f"no data {radius} m around Thổ Châu: {p}")
    for name, lon, lat, least, most in (("Hoàn Kiếm lake", 105.8525, 21.0288, 300_000, 1_500_000),
                                        ("Phú Quý island", 108.93, 10.53, 15_000, 40_000),
                                        ("the Yok Đôn forest", 107.65, 12.88, 0, 2_000)):
        p = ask(lon=lon, lat=lat, radius=3000)
        check(least <= (p.get("people") or 0) <= most and p["no_data"] == 0 and p["note"] is None and p["year"], f"3 km around {name}: {p}")
    # Cut through the cells, not along them.
    whole, west, east = box(105.8, 21, 105.9, 21.05), box(105.8, 21, 105.84371, 21.05), box(105.84371, 21, 105.9, 21.05)
    check(whole > 100_000 and abs(whole - west - east) <= 2, f"two halves make the whole: {west} + {east} = {whole}")
    start = time.monotonic()
    p = ask(lon=105.8525, lat=21.0288, radius=50000)
    check(8e6 < (p.get("people") or 0) < 20e6, f"50 km around Hà Nội in {time.monotonic() - start:.1f} s: {p}")

    provinces = {p["full_name"]: p for p in items("collections/vn.provinces_population", limit=100)}
    total = sum(p["people"] for p in provinces.values()) / 1000
    check(len(provinces) == 34 and abs(total / OFFICIAL_TOTAL - 1) < 0.03,
          f"{len(provinces)} provinces, {total:.0f} thousand people, {total / OFFICIAL_TOTAL - 1:+.1%} from the official figure")
    for name, people in OFFICIAL.items():
        found = next((p["people"] / 1000 for k, p in provinces.items() if k.endswith(name)), 0)
        check(abs(found / people - 1) < 0.1, f"{name}: {found:.0f} thousand, {found / people - 1:+.1%} from the official figure")
    for zone, province in (("Đặc khu Hoàng Sa", "Thành phố Đà Nẵng"), ("Đặc khu Trường Sa", "Tỉnh Khánh Hòa")):
        found = items("collections/vn.communes_population", full_name=zone)
        check(len(found) == 1 and found[0]["people"] is None and found[0]["note"] and found[0]["province"] == province, f"{zone}: {found}")
        check(zone in (provinces.get(province, {}).get("note") or ""), f"{province} says that {zone} is left out")
    check(get(f"{features}/collections/vn.population_blocks/items.json")[0] == 404, "blocks not published")
    catalog = (get_json(f"{tiles}/catalog") or {}).get("tiles", {})
    check({"communes_population", "provinces_population"} <= set(catalog), "tiles of the communes and provinces with their population")


def check_buildings(features="http://localhost:8083", tiles="http://localhost:8084"):
    info = get_json(f"{tiles}/buildings") or {}
    check((info.get("minzoom"), info.get("maxzoom")) == (15, 16) and "Google Open Buildings" in (info.get("attribution") or ""), f"zoom {info.get('minzoom')}-{info.get('maxzoom')}, attribution")
    # Con Dao, the only place in file 3199. Martin refuses zoom levels outside those announced; maps enlarge the last one.
    for zoom, wanted in ((14, 404), (15, 200), (16, 200), (17, 404)):
        status, _, body = get(f"{tiles}/buildings/{tile_of(106.607, 8.683, zoom)}")
        check(status == wanted and (b"confidence" in body) == (wanted == 200), f"buildings of Côn Đảo at zoom {zoom}: HTTP {status}, {len(body)} bytes")
    catalog = (get_json(f"{tiles}/catalog") or {}).get("tiles", {})
    check("google_buildings" not in catalog, "the table itself has no tiles")
    check(get(f"{features}/collections/vn.google_buildings/items.json")[0] == 404, "nor is it published as features")


def check_terrain(base="http://localhost:8085"):
    info = get_json(f"{base}/elevation") or {}
    check(info.get("maxzoom", 0) >= 8, f"zoom {info.get('minzoom')}-{info.get('maxzoom')}")
    check("Terrain Tiles" in info.get("attribution", ""), "attribution of the elevation data")
    points = [("Fansipan", 103.775, 22.303), ("Khâm Đức", 107.8, 15.45)] + [(n.replace("\n", " "), x, y) for n, _, x, y in labels("archipelago")]
    for name, lon, lat in points:
        status, kind, body = get(f"{base}/elevation/{tile_of(lon, lat, 8)}")
        check(status == 200 and kind == "image/png", f"elevation at {name}: HTTP {status}, {kind}, {len(body)} bytes")
    status, _, body = get(f"{base}/contours/{tile_of(103.775, 22.303, 10)}")
    check(status == 200 and b"contour" in body and b"major" in body, f"contours at Fansipan: HTTP {status}, {len(body)} bytes")


def colours(png):
    """Set of pixel values of a PNG with 8 bits per channel."""
    width, _, depth, kind = struct.unpack(">IIBB", png[16:26])
    n = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[kind]
    if depth != 8:
        raise ValueError(f"PNG with {depth} bits")
    data, at = b"", 8
    while at < len(png):
        size, name = struct.unpack(">I4s", png[at:at + 8])
        data += png[at + 8:at + 8 + size] if name == b"IDAT" else b""
        at += size + 12
    data, step = zlib.decompress(data), width * n + 1
    above, found = bytearray(n + width * n), set()
    for start in range(0, len(data), step):
        mode, row = data[start], bytearray(n) + data[start + 1:start + step]
        for i in range(n, len(row)):
            a, b, c = row[i - n], above[i], above[i - n]
            if mode == 1:
                row[i] = (row[i] + a) & 255
            elif mode == 2:
                row[i] = (row[i] + b) & 255
            elif mode == 3:
                row[i] = (row[i] + (a + b) // 2) & 255
            elif mode == 4:
                row[i] = (row[i] + min((a, b, c), key=lambda v: abs(a + b - c - v))) & 255
        found.update(bytes(row[i:i + n]) for i in range(n, len(row), n))
        above = row
    return found


def check_wms(base="http://localhost:8087/mapproxy"):
    """Run a second time with the map stopped, this shows that every answer comes from the cache."""
    def capabilities(service, version):
        status, _, body = get(f"{base}/service", SERVICE=service, REQUEST="GetCapabilities", VERSION=version)
        root = ET.fromstring(body) if status == 200 else ET.Element("none")
        for e in root.iter():
            e.tag = e.tag.split("}")[-1]
        check(root.get("version") == version, f"{service} {version}: HTTP {status}")
        check("chronical" in (root.findtext(".//AccessConstraints") or ""), f"{service} {version}: attribution")
        return root

    layers = {"vn", "vn-dark"}
    for version in ("1.1.1", "1.3.0"):
        root = capabilities("WMS", version)
        check(layers <= {e.text for e in root.iterfind(".//Layer/Name")}, f"WMS {version}: layers")
    # The coverage in VN-2000, computed apart from PROJ. Without the datum shift it would be 200 m off.
    box = next((e for e in root.iterfind(".//Layer/BoundingBox") if e.get("CRS") == "EPSG:3406"), {})
    wanted = {"minx": -728808, "miny": 442414, "maxx": 1368333, "maxy": 2754618}
    check(all(abs(float(box.get(k, "inf")) - v) < 10 for k, v in wanted.items()), f"VN-2000: {dict(box.items())}")
    root = capabilities("WMTS", "1.0.0")
    check(layers <= {e.text for e in root.iterfind(".//Layer/Identifier")}, "WMTS: layers")
    check({e.text for e in root.iterfind(".//TileMatrixSetLink/TileMatrixSet")} == {"webmercator", "geodetic"},
          "WMTS: Web Mercator and WGS 84")
    check(get(f"{base}/demo/")[0] == 404, "no demo page, it would show a foreign base map")

    def picture(name, url, **params):
        status, kind, body = get(url, **params)
        if not check(status == 200 and kind.startswith("image/png"), f"{name}: HTTP {status}, {kind}, {len(body)} bytes"):
            return print("    ", body[:300])
        # Bare sea has a few colours at most. Smooth lettering has many.
        n = len(colours(body))
        check(n > 20, f"{name}: {n} colours")
        check(get(url, **params)[2] == body, f"{name}: same picture again")

    for label, _, lon, lat in labels("archipelago"):
        label = label.replace("\n", " ")
        west, south, east, north = lon - 1.5, lat - 1.5, lon + 1.5, lat + 1.5
        # Not vn-dark: the map has it only in releases after 2026.1222.1811.
        picture(f"WMS, {label}", f"{base}/service", SERVICE="WMS", REQUEST="GetMap", VERSION="1.3.0", LAYERS="vn", STYLES="",
                CRS="EPSG:4326", BBOX=f"{south},{west},{north},{east}", WIDTH=600, HEIGHT=600, FORMAT="image/png")
        z, x, y = tile_of(lon, lat, 6).split("/")
        picture(f"WMTS, Web Mercator, {label}", f"{base}/wmts/vn/webmercator/{z}/{x}/{y}.png")
        size = 360 / 2 ** 6   # level 5 of the WGS 84 grid, two tiles wide at level 0
        picture(f"WMTS, WGS 84, {label}", f"{base}/wmts/vn/geodetic/5/{int((lon + 180) / size)}/{int((90 - lat) / size)}.png")
    # Around Trường Sa Lớn and Phú Lâm, 200 km wide.
    for x, y in ((601029, 955842), (642470, 1861790)):
        picture(f"WMS, VN-2000, {x} {y}", f"{base}/service", SERVICE="WMS", REQUEST="GetMap", VERSION="1.1.1", LAYERS="vn", STYLES="",
                SRS="EPSG:3406", BBOX=f"{x - 1e5},{y - 1e5},{x + 1e5},{y + 1e5}", WIDTH=600, HEIGHT=600, FORMAT="image/png")


def check_address(base="http://localhost:8086"):
    def convert(q):
        return get_json(f"{base}/convert", q=q) or {}

    for q, status, address in (
            ("Huyện Hoàng Sa, Đà Nẵng", "exact", "Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
            ("huyen Hoang Sa, TP Da Nang", "exact", "Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
            ("Đặc khu Hoàng Sa, Đà Nẵng", "already_new", "Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
            ("Xã Song Tử Tây, Huyện Trường Sa, Khánh Hòa", "exact", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
            ("Xã Sinh Tồn, Huyện Trường Sa, Khánh Hòa", "exact", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
            ("TT Truong Sa, H Truong Sa, Khanh Hoa", "exact", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
            ("12 Lê Lợi, P. Bến Nghé, Q1, TP.HCM", "exact", "12 Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh"),
            ("Phường Đa Kao, Quận 1, TP.HCM", "ambiguous", None),
            ("Paris, France", "not_found", None)):
        a = convert(q)
        check((a.get("status"), a.get("address")) == (status, address), f"{q}: {a.get('status')}, {a.get('address')}")
    a = convert("Phường Đa Kao, Quận 1, TP.HCM")
    check({c["commune"] for c in a.get("candidates", [])} == {"Phường Sài Gòn", "Phường Tân Định"}, "both parts of Phường Đa Kao")
    a = convert("5 Mai Thị Lựu, Phường Đa Kao, Quận 1, TP.HCM")
    check(a.get("status") in ("ambiguous", "geocoded"), f"with a street: {a.get('status')}, {a.get('address')}")
    rows = "Địa chỉ\n" + '"Xã Sinh Tồn, Huyện Trường Sa, Khánh Hòa"\n' * 5000
    with urllib.request.urlopen(f"{base}/batch", rows.encode(), timeout=120) as r:
        out = r.read()
    check(out.startswith(b"\xef\xbb\xbf") and out.decode().count("exact,\"Đặc khu Trường Sa, Tỉnh Khánh Hòa\"") == 5000,
          f"CSV file, {len(out)} bytes")


def check_imagery(base="http://localhost:8089"):
    zoom, kinds = {}, {"satellite": "image/webp", "landcover": "image/png"}
    for name in kinds:
        info = get_json(f"{base}/{name}") or {}
        zoom[name] = info.get("maxzoom", 0)
        check(zoom[name] >= 10, f"{name}: zoom {info.get('minzoom')}-{info.get('maxzoom')}")
        check(all(t in info.get("attribution", "") for t in ("© ESA WorldCover project 2021", "Contains modified Copernicus Sentinel data (2021)", "CC BY 4.0")),
              f"{name}: attribution")

    def tile(name, lon, lat, z):
        status, kind, body = get(f"{base}/{name}/{tile_of(lon, lat, z)}")
        return body if status == 200 and kind == kinds[name] else None

    # Also where the source has nothing, so that no program shows an error there.
    places = [(n, x, y) for rank in ("island", "archipelago") for n, _, x, y in labels(rank)] + open_sea()
    for name in kinds:
        for z in (5, zoom[name]):
            missing = [p[0] for p in places if not tile(name, *p[1:], z)]
            check(not missing, f"{name}: a tile for each of {len(places)} places at sea, zoom {z} {missing[:5]}")
        chu_thap, phu_lam = (tile(name, lon, lat, 10) or b"" for lon, lat in ((112.891, 9.551), (112.339, 16.834)))
        check(0 < len(chu_thap) < len(phu_lam), f"{name}: a picture of Phú Lâm ({len(phu_lam)} bytes), none of Chữ Thập ({len(chu_thap)} bytes)")
    # A pixel is the official code of its class, 0 without data.
    def classes(*at):
        body = tile("landcover", *at)
        return {c[0] for c in colours(body)} if body else set()

    codes = {0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100}
    check(classes(112.891, 9.551, 10) == {0}, "land cover of Chữ Thập: transparent")
    for place, lon, lat, code in (("Hà Nội", 105.8525, 21.0288, 50), ("Cà Mau", 104.85, 8.65, 95), ("Phú Lâm", 112.339, 16.834, 80)):
        for z in (5, 10, zoom["landcover"]):
            found = classes(lon, lat, z)
            check(found <= codes and (z < 10 or code in found), f"land cover near {place}, zoom {z}: classes {sorted(found)}")


if __name__ == "__main__":
    checks = {"search": check_search, "routing": check_routing, "gis": check_gis, "terrain": check_terrain,
              "wms": check_wms, "address": check_address, "population": check_population,
              "buildings": check_buildings, "imagery": check_imagery}
    if len(sys.argv) < 2 or sys.argv[1] not in checks:
        sys.exit(__doc__)
    checks[sys.argv[1]](*sys.argv[2:])
    print(f"\n{len(failures)} CHECKS FAILED" if failures else "\nALL CHECKS PASSED")
    sys.exit(1 if failures else 0)
