#!/usr/bin/env python3
"""Data for offline search and for "which commune is this point in", as static JSON files.

    python place_index.py admin.geojsonseq admin-labels.geojson named.osm.pbf sovereignty-areas.geojson \
        sovereignty-labels.geojson <out-dir>

named.osm.pbf holds the objects of Vietnam with a name or a house number, and the kinds of UNNAMED below,
with the nodes they refer to. Read by web/files/vn-places.js. Output:

  search/index.json    {types, admin: [[commune, province]], houses: number of files, words: {word: [bucket, best rank]}}
  search/<bucket>.json {word: [[name, type, lon, lat, admin, rank, other names], ...]}
  admin/index.json     {step, group, cells: [...]}
  admin/<x>_<y>.json   what each commune covers of that cell: [[admin, polygons], ...]
  outline/<n>.json     {admin: polygons} of `group` communes, to draw them
  nearby/index.json    {step, types, kinds: [{id, label, cells: [...]}]}
  nearby/<id>/<x>_<y>.json  places of that kind in that cell: [[name or "", type, lon, lat, admin], ...]
  house/<n>.json       {street: [[street as written, admin, [[number, lon, lat], ...]], ...]}, n is house_file(street)

Words are lower case without diacritics (fold). Words as common as "duong" only keep their best
entries: a query for a street is answered from its rarer words.
"""
import json
import os
import re
import shutil
import sys
import unicodedata
from collections import Counter, defaultdict

import osmium
import shapely
from shapely.geometry import box, mapping, shape
from shapely.strtree import STRtree

from admin_labels import COMMUNE_PREFIXES, PROVINCE_PREFIXES, is_vn, read_features, vn_name

STEP = 0.25          # size of an admin cell, degrees
SIMPLIFY = 0.00005   # about 5 m, for looking up a point
OUTLINE = 0.0002     # about 20 m, for drawing
GROUP = 20           # communes in one outline file
CAP = 4000           # entries kept for a very common word
BUCKET_BYTES = 150_000

TYPES = ["Tỉnh, thành phố", "Xã, phường, đặc khu", "Quần đảo", "Đảo, đá", "Khu dân cư", "Đường", "Sân bay",
         "Ga, bến", "Y tế", "Trường học", "Cơ quan", "Du lịch, văn hóa", "Núi, đèo", "Sông, hồ, biển",
         "Ăn uống, lưu trú", "Mua sắm", "Địa điểm"]
(PROVINCE, COMMUNE, ARCHIPELAGO, ISLAND, SETTLEMENT, ROAD, AIRPORT, STATION, HEALTH, SCHOOL, OFFICE, CULTURE,
 PEAK, WATER, FOOD, SHOP, OTHER) = range(len(TYPES))

# What "nearby" offers: id, label, and the OSM tags with what one such place is called.
NEARBY = [
    ("health", "Bệnh viện", {"amenity=hospital": "Bệnh viện", "amenity=clinic": "Phòng khám",
                                         "amenity=doctors": "Phòng khám"}),
    ("pharmacy", "Nhà thuốc", {"amenity=pharmacy": "Nhà thuốc"}),
    ("fuel", "Cây xăng", {"amenity=fuel": "Cây xăng"}),
    ("charging", "Trạm sạc", {"amenity=charging_station": "Trạm sạc xe điện"}),
    ("bank", "Ngân hàng, ATM", {"amenity=bank": "Ngân hàng", "amenity=atm": "Cây ATM"}),
    ("market", "Chợ, siêu thị", {"amenity=marketplace": "Chợ", "shop=supermarket": "Siêu thị", "shop=mall": "Trung tâm thương mại",
                                 "shop=convenience": "Cửa hàng tiện lợi"}),
    ("food", "Ăn uống", {"amenity=restaurant": "Nhà hàng, quán ăn", "amenity=fast_food": "Đồ ăn nhanh", "amenity=cafe": "Quán cà phê",
                         "amenity=food_court": "Khu ẩm thực"}),
    ("hotel", "Khách sạn", {"tourism=hotel": "Khách sạn", "tourism=guest_house": "Nhà nghỉ", "tourism=hostel": "Nhà trọ du lịch",
                            "tourism=motel": "Nhà nghỉ", "tourism=resort": "Khu nghỉ dưỡng"}),
    ("school", "Trường học", {"amenity=school": "Trường học", "amenity=kindergarten": "Trường mầm non", "amenity=college": "Trường cao đẳng",
                              "amenity=university": "Trường đại học"}),
    ("office", "Ủy ban, công an", {"amenity=townhall": "Trụ sở cơ quan", "amenity=police": "Công an", "amenity=courthouse": "Tòa án",
                                   "amenity=post_office": "Bưu điện"}),
    ("station", "Bến xe, ga", {"amenity=bus_station": "Bến xe", "railway=station": "Ga", "railway=halt": "Ga",
                               "amenity=ferry_terminal": "Bến phà, bến tàu", "aeroway=aerodrome": "Sân bay"}),
    ("parking", "Bãi đỗ xe", {"amenity=parking": "Bãi đỗ xe"}),
    ("worship", "Chùa, nhà thờ", {"amenity=place_of_worship": "Nơi thờ tự"}),
    ("toilets", "Nhà vệ sinh", {"amenity=toilets": "Nhà vệ sinh"}),
]
# Worth going to without knowing their name. scripts/build.sh keeps the same ones.
UNNAMED = {"amenity=fuel", "amenity=charging_station", "amenity=atm", "amenity=pharmacy", "amenity=parking", "amenity=toilets"}
HOUSE_FILES = 128
ARCHIPELAGOS = ("Đặc khu Hoàng Sa", "Đặc khu Trường Sa")

PLACE_RANK = {"city": 85, "town": 75, "suburb": 55, "quarter": 50, "village": 55, "neighbourhood": 40,
              "hamlet": 40, "isolated_dwelling": 25, "locality": 25}
ROAD_RANK = {"motorway": 52, "trunk": 50, "primary": 48, "secondary": 45, "tertiary": 42, "residential": 35,
             "unclassified": 35, "living_street": 33, "pedestrian": 38}
# Long numbered roads cross hundreds of communes: one entry per province is enough.
LONG_ROAD = re.compile(r"^(quốc lộ|cao tốc|đường cao tốc|đường tỉnh|tỉnh lộ|đường hồ chí minh)", re.I)


def fold(s):
    s = unicodedata.normalize("NFD", s.lower().replace("đ", "d"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def street_key(street):
    """The same in web/files/vn-places.js."""
    return re.sub(r"^(duong|pho) (?=.)", "", fold(street))


def house_file(key):
    """The same in web/files/vn-places.js."""
    h = 0
    for c in key:
        h = (h * 31 + ord(c)) % 65521
    return h % HOUSE_FILES


def house_numbers(t):
    """Numbers of an object with an address: "12;14" is two houses, "Số 12A" is 12A."""
    for n in re.split("[;,]", t.get("addr:housenumber", "")):
        n = re.sub(r"^(số nhà|số|nhà|so)\b\.?\s*", "", n.strip(), flags=re.I)
        if re.match(r"\w*\d", n) and len(n) <= 20:
            yield n


def nearby_kind(t):
    """(id, what it is) for "nearby", None for anything else."""
    if t.get("access") in ("private", "no"):
        return None
    for id_, _, tags in NEARBY:
        for tag, label in tags.items():
            key, value = tag.split("=")
            if t.get(key) == value and (t.get("name") or t.get("name:vi") or tag in UNNAMED):
                return id_, label
    return None


def classify(t):
    """(type, rank) of an OSM object, None to leave it out."""
    place, amenity = t.get("place"), t.get("amenity")
    if place in PLACE_RANK:
        return SETTLEMENT, PLACE_RANK[place]
    if place in ("island", "islet"):
        return ISLAND, 50
    if t.get("highway") in ("bus_stop", "platform") or t.get("public_transport") in ("platform", "stop_position"):
        return None
    if "highway" in t:
        return ROAD, ROAD_RANK.get(t["highway"].replace("_link", ""), 28)
    if t.get("aeroway") == "aerodrome":
        return AIRPORT, 70
    if t.get("railway") in ("station", "halt") or amenity in ("bus_station", "ferry_terminal"):
        return STATION, 55
    if amenity in ("hospital", "clinic", "doctors", "pharmacy") or "healthcare" in t:
        return HEALTH, 52 if amenity == "hospital" else 30
    if amenity in ("university", "college", "school", "kindergarten"):
        return SCHOOL, 52 if amenity in ("university", "college") else 34
    if amenity in ("townhall", "police", "courthouse", "post_office", "fire_station") or "office" in t:
        return OFFICE, 40 if amenity else 26
    if t.get("natural") in ("peak", "volcano", "saddle", "ridge", "hill", "cave_entrance") or t.get("mountain_pass"):
        return PEAK, 42
    if t.get("natural") in ("water", "bay", "beach", "cape", "strait") or t.get("waterway") in ("river", "canal",
                                                                                                "waterfall"):
        return WATER, 40
    if amenity in ("place_of_worship", "theatre", "arts_centre", "library", "marketplace"):
        return (SHOP, 42) if amenity == "marketplace" else (CULTURE, 34)
    if t.get("tourism") in ("hotel", "guest_house", "hostel", "motel", "apartment", "resort") or amenity in (
            "restaurant", "cafe", "fast_food", "bar", "pub", "food_court"):
        return FOOD, 26
    if "tourism" in t or "historic" in t or t.get("leisure") in ("park", "stadium", "nature_reserve"):
        return CULTURE, 44
    if "shop" in t:
        return SHOP, 26
    if any(k in t for k in ("amenity", "leisure", "building", "man_made", "bridge", "landuse", "boundary")):
        return OTHER, 24
    return None


def read_objects(path):
    """Yield (tags, lon, lat). Ways and relations use the middle of their box."""
    boxes = {}
    for o in osmium.FileProcessor(path).with_locations():
        if o.is_node():
            if not len(o.tags):
                continue
            lon, lat = o.location.lon, o.location.lat
        elif o.is_way():
            pts = [(n.location.lon, n.location.lat) for n in o.nodes if n.location.valid()]
            if not pts:
                continue
            xs, ys = zip(*pts)
            boxes[o.id] = b = (min(xs), min(ys), max(xs), max(ys))
            # The middle vertex of a road lies on the road, the middle of its box may not.
            lon, lat = pts[len(pts) // 2] if "highway" in o.tags or "waterway" in o.tags else (
                (b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        else:
            bs = [boxes[m.ref] for m in o.members if m.type == "w" and m.ref in boxes]
            if not bs or o.tags.get("type") in ("route", "boundary") and "leisure" not in o.tags:
                continue
            lon = (min(b[0] for b in bs) + max(b[2] for b in bs)) / 2
            lat = (min(b[1] for b in bs) + max(b[3] for b in bs)) / 2
        if len(o.tags):
            yield dict(o.tags), lon, lat


def read_named(path):
    """Yield (name, other names, type, rank, lon, lat)."""
    return named_of(read_objects(path))


def named_of(objects):
    for t, lon, lat in objects:
        name = t.get("name:vi") or t.get("name")
        if not name or t.get("boundary") == "administrative":
            continue
        kind = classify(t)
        if not kind or not fold(name):
            continue
        others = {v for k in ("name", "alt_name", "old_name", "short_name", "name:en") for v in
                  t.get(k, "").split(";") if v.strip()} - {name}
        others = " ".join(sorted(v.strip() for v in others if set(fold(v).split()) - set(fold(name).split())))
        yield (name, others, *kind, lon, lat)


def coordinates(g, digits):
    """GeoJSON MultiPolygon coordinates of the polygons in g."""
    parts = [g] if g.geom_type == "Polygon" else [p for p in getattr(g, "geoms", []) if p.geom_type == "Polygon"]
    return [[[[round(x, digits), round(y, digits)] for x, y in ring] for ring in mapping(p)["coordinates"]]
            for p in parts if not p.is_empty]


def main(admin_path, admin_labels_path, named_path, areas_path, labels_path, out):
    for d in ("search", "admin", "outline", "nearby", "house"):
        shutil.rmtree(os.path.join(out, d), ignore_errors=True)
        os.makedirs(os.path.join(out, d))

    # 1. Communes and the province each belongs to
    vn, provinces, communes = None, [], []
    for f in read_features(admin_path):
        p = f["properties"]
        if p.get("boundary") != "administrative":
            continue
        level, full = p.get("admin_level"), vn_name(p)
        if level == "2" and (p.get("ISO3166-1") == "VN" or p.get("name") == "Việt Nam"):
            vn = shape(f["geometry"]).buffer(0.05)
        elif level == "4" and is_vn(p) and full.startswith(PROVINCE_PREFIXES):
            provinces.append((full, shape(f["geometry"])))
        elif level == "6" and is_vn(p) and full.startswith(COMMUNE_PREFIXES):
            communes.append((full, shape(f["geometry"])))
    if vn is None:
        sys.exit("Vietnam country boundary not found in the data")
    shapely.prepare(vn)
    provinces = [x for x in provinces if vn.intersects(x[1].representative_point())]
    tree = STRtree([g for _, g in provinces])
    admin, polygons, orphans = [], [], []  # [commune, province], (geometry, exact)
    for name, g in communes:
        pt = g.representative_point()
        if not vn.contains(pt):
            continue
        hit = [provinces[i][0] for i in tree.query(pt, predicate="within")]
        if not hit:
            orphans.append(name)
            continue
        admin.append([name, hit[0]])
        polygons.append((g, 1))
    if orphans:
        print("communes without a province:", orphans)
    # OSM has no boundary for the Hoang Sa special zone, and only part of the Truong Sa waters.
    with open(areas_path, encoding="utf-8") as f:
        areas = shape(json.load(f)["features"][0]["geometry"]).geoms
    for unit, area in zip((["Đặc khu Hoàng Sa", "Thành phố Đà Nẵng"], ["Đặc khu Trường Sa", "Tỉnh Khánh Hòa"]), areas):
        admin.append(unit)
        polygons.append((area, 0))

    # 2. Cells for looking up a point
    cells, outlines = defaultdict(list), defaultdict(dict)
    for i, (g, exact) in enumerate(polygons):
        if exact:
            outlines[i // GROUP][i] = coordinates(g.simplify(OUTLINE), 4)
            g = shapely.make_valid(g.simplify(SIMPLIFY))
        x0, y0, x1, y1 = g.bounds
        shapely.prepare(g)
        for x in range(int(x0 // STEP), int(x1 // STEP) + 1):
            for y in range(int(y0 // STEP), int(y1 // STEP) + 1):
                cell = box(x * STEP, y * STEP, (x + 1) * STEP, (y + 1) * STEP)
                part = coordinates(cell if g.contains(cell) else g.intersection(cell), 5)
                if part:
                    cells[f"{x}_{y}"].append([i, part])  # the two archipelagos come last
    for name, found in cells.items():
        write(out, f"admin/{name}.json", found)
    for n, group in outlines.items():
        write(out, f"outline/{n}.json", group)
    write(out, "admin/index.json", {"step": STEP, "group": GROUP, "cells": sorted(cells)})

    # 3. Entries: [name, type, lon, lat, admin, rank, other names]
    entries = []

    def add(name, kind, lon, lat, unit, rank, others=""):
        entries.append([name, kind, round(lon, 5), round(lat, 5), unit, rank] + ([others] if others else []))

    unit_tree = STRtree([g for g, exact in polygons if exact])
    with open(admin_labels_path, encoding="utf-8") as f:
        for x in json.load(f)["features"]:
            p, pt = x["properties"], shape(x["geometry"])
            for i in unit_tree.query(pt, predicate="within"):
                if p["full_name"] in admin[i]:
                    is_province = p["kind"] == "province"
                    add(p["full_name"], PROVINCE if is_province else COMMUNE, pt.x, pt.y, int(i), 100 if is_province else 80)
                    break
            else:
                print("no commune under the label of", p["full_name"])
    hoang_sa, truong_sa = len(admin) - 2, len(admin) - 1
    with open(labels_path, encoding="utf-8") as f:
        for x in json.load(f)["features"]:
            p = x["properties"]
            if p.get("rank") not in ("archipelago", "island"):
                continue
            unit = hoang_sa if p["group"].startswith("hoang-sa") else truong_sa
            lon, lat = x["geometry"]["coordinates"]
            if p["rank"] == "archipelago":
                add("Quần đảo " + admin[unit][0].removeprefix("Đặc khu "), ARCHIPELAGO, lon, lat, unit, 98)
            else:
                add(p["label"].replace("\n", " "), ISLAND, lon, lat, unit, 70)
    if all(a[0] != "Đặc khu Hoàng Sa" for a in admin[:-2]):
        add("Đặc khu Hoàng Sa", COMMUNE, 111.6, 16.53, hoang_sa, 80)

    objects = list(read_objects(named_path))
    named = list(named_of(objects))
    points = shapely.points([x[4] for x in named], [x[5] for x in named])
    unit_of = {}
    for i, j in zip(*unit_tree.query(points, predicate="within")):
        unit_of.setdefault(int(i), int(j))
    groups = defaultdict(list)  # the many ways of one road, or a place mapped twice
    dropped = 0
    for i, (name, others, kind, rank, lon, lat) in enumerate(named):
        unit = unit_of.get(i)
        if unit is None:
            dropped += 1
            continue
        where = admin[unit][1] if kind == ROAD and LONG_ROAD.search(name) or kind == WATER else unit
        key = (fold(name), kind, where) if kind in (ROAD, WATER, SETTLEMENT) else (fold(name), kind, where, round(lon, 3),
                                                                                  round(lat, 3))
        groups[key].append((name, others, kind, rank, lon, lat, unit))
    for g in groups.values():
        cx, cy = sum(x[4] for x in g) / len(g), sum(x[5] for x in g) / len(g)
        name, others, kind, _, lon, lat, unit = min(g, key=lambda x: (x[4] - cx) ** 2 + (x[5] - cy) ** 2)
        add(name, kind, lon, lat, unit, max(x[3] for x in g), others)

    # 4. Words, packed into files of similar size
    entries.sort(key=lambda e: (-e[5], len(e[0]), e[0]))
    words = defaultdict(list)
    for e in entries:
        for w in set(fold(" ".join([e[0], *e[6:]])).split()):
            words[w].append(e)
    listing, bucket, size, n = {}, {}, 0, 0
    for w in sorted(words):
        kept = words[w][:CAP]
        listing[w] = [n, kept[0][5]]
        bucket[w] = kept
        size += len(json.dumps(kept, ensure_ascii=False))
        if size > BUCKET_BYTES:
            write(out, f"search/{n}.json", bucket)
            bucket, size, n = {}, 0, n + 1
    if bucket:
        write(out, f"search/{n}.json", bucket)
        n += 1
    write(out, "search/index.json", {"types": TYPES, "admin": admin, "houses": HOUSE_FILES, "words": listing})

    # 5. Places by kind, and house numbers
    write_nearby(out, [x for x in objects if nearby_kind(x[0])], admin, unit_tree)
    write_houses(out, [x for x in objects if x[0].get("addr:housenumber")], admin, unit_tree)
    kinds = Counter(TYPES[e[1]] for e in entries)
    total = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(out) for f in fs)
    print(f"{len(entries)} entries, {len(words)} words in {n} files, {len(cells)} cells, {total / 1e6:.0f} MB, "
          f"{dropped} objects outside every commune")
    print(json.dumps(dict(kinds), ensure_ascii=False))


def units_of(objects, admin, unit_tree):
    """(tags, lon, lat, index of the commune) of the objects inside a commune."""
    points = shapely.points([x[1] for x in objects], [x[2] for x in objects])
    unit_of = {}
    for i, j in zip(*unit_tree.query(points, predicate="within")):
        unit_of.setdefault(int(i), int(j))
    return [(*objects[i], unit) for i, unit in sorted(unit_of.items())]


def write_nearby(out, objects, admin, unit_tree):
    types = sorted({label for _, _, tags in NEARBY for label in tags.values()})
    cells = {id_: defaultdict(list) for id_, _, _ in NEARBY}
    seen, counts = set(), Counter()
    for t, lon, lat, unit in units_of(objects, admin, unit_tree):
        id_, label = nearby_kind(t)
        name = t.get("name:vi") or t.get("name") or ""
        if not name and admin[unit][0] in ARCHIPELAGOS:
            continue
        # Without a name of its own, a brand still helps: "Petrolimex", "Vietcombank".
        name = name or t.get("brand") or t.get("operator") or ""
        same = (id_, fold(name), round(lon, 3), round(lat, 3))  # mapped twice, as a point and as a building
        if same in seen:
            continue
        seen.add(same)
        counts[id_] += 1
        cells[id_][f"{int(lon // STEP)}_{int(lat // STEP)}"].append(
            [name, types.index(label), round(lon, 5), round(lat, 5), unit])
    for id_, found in cells.items():
        os.makedirs(os.path.join(out, "nearby", id_))
        for cell, entries in found.items():
            write(out, f"nearby/{id_}/{cell}.json", entries)
    write(out, "nearby/index.json", {"step": STEP, "types": types, "kinds": [
        {"id": id_, "label": label, "cells": sorted(cells[id_])} for id_, label, _ in NEARBY]})
    print("nearby:", dict(counts))


def write_houses(out, objects, admin, unit_tree):
    streets, seen, n = defaultdict(dict), set(), 0
    for t, lon, lat, unit in units_of(objects, admin, unit_tree):
        street = t.get("addr:street") or t.get("addr:place") or ""
        key = street_key(street)
        if not key or admin[unit][0] in ARCHIPELAGOS:
            continue
        for number in house_numbers(t):
            if (key, unit, number.lower()) in seen:  # shops of one building
                continue
            seen.add((key, unit, number.lower()))
            streets[key].setdefault(unit, [street, unit, []])[2].append([number, round(lon, 5), round(lat, 5)])
            n += 1
    files = [{} for _ in range(HOUSE_FILES)]
    for key in sorted(streets):
        files[house_file(key)][key] = list(streets[key].values())
    for i, content in enumerate(files):
        write(out, f"house/{i}.json", content)
    print(f"houses: {n} numbers in {len(streets)} streets")


def write(out, name, data):
    with open(os.path.join(out, name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main(*sys.argv[1:7])
