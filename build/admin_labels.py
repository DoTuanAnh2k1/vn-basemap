#!/usr/bin/env python3
"""Generate label points for Vietnamese provinces and communes from OSM boundaries.

OpenMapTiles only has settlement labels (place=*), so it still shows former city names ("Tuy Hòa",
"Buôn Ma Thuột") and not the current administrative units. This script reads Vietnamese
boundary=administrative relations (level 4 = province/city, level 6 = commune/ward/special zone),
computes a label point inside each one (polylabel on the largest part) and writes GeoJSON.

    osmium tags-filter region-clean.osm.pbf r/boundary=administrative -o admin.osm.pbf
    osmium export admin.osm.pbf --geometry-types=polygon -f geojsonseq -o admin.geojsonseq
    python admin_labels.py admin.geojsonseq admin-labels.geojson admin-report.json
"""
import json
import sys
from collections import Counter

from shapely.geometry import shape
from shapely.ops import polylabel, unary_union
from shapely.prepared import prep
from shapely.strtree import STRtree

PROVINCE_PREFIXES = ("Thành phố ", "Tỉnh ")
COMMUNE_PREFIXES = ("Xã ", "Phường ", "Đặc khu ")
SQ_KM_PER_SQ_DEGREE = 12321  # rough, only used to rank labels by size


def vn_name(p):
    """Name with its administrative prefix: try name, then name:vi and official_name (Cồn Cỏ has
    name="Cồn Cỏ" only, "Đặc khu Cồn Cỏ" is in name:vi)."""
    for k in ("name", "name:vi", "official_name"):
        v = p.get(k, "")
        if v.startswith(PROVINCE_PREFIXES + COMMUNE_PREFIXES):
            return v
    return p.get("name", "")


def is_vn(p):
    iso = p.get("ISO3166-2", "") + p.get("ISO3166-1", "")
    return iso.startswith("VN") or vn_name(p).startswith(PROVINCE_PREFIXES + COMMUNE_PREFIXES)


def label_point(g):
    if g.geom_type == "MultiPolygon":
        g = max(g.geoms, key=lambda x: x.area)
    try:
        p = polylabel(g, tolerance=0.0005)
    except Exception:
        p = g.representative_point()
    return p if g.contains(p) else g.representative_point()


def read_features(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip().lstrip("\x1e")
            if line:
                yield json.loads(line)


def main(src, dst, report_path):
    # Filter by position against the country boundary, because OSM also has name:vi on foreign
    # provinces ("Tỉnh Viêng Chăn" in Laos). 0.05 degrees of slack for islands near the edge.
    vn = None
    for f in read_features(src):
        p = f["properties"]
        if p.get("admin_level") == "2" and (p.get("ISO3166-1") == "VN" or p.get("name") == "Việt Nam"):
            vn = prep(shape(f["geometry"]).buffer(0.05))
            break
    if vn is None:
        sys.exit("Vietnam country boundary not found in the data")

    # Coastal province boundaries in OSM include the sea (Lâm Đồng: about 50,000 km² against
    # 24,700 km² of land), so their centre falls offshore. Province labels are placed on the union
    # of their communes instead, which follow the coastline.
    communes = []
    for f in read_features(src):
        p = f["properties"]
        if p.get("admin_level") == "6" and vn_name(p).startswith(COMMUNE_PREFIXES):
            communes.append(shape(f["geometry"]))
    tree = STRtree(communes)

    def land_part(g):
        found = [communes[i] for i in tree.query(g)]
        found = [x for x in found if g.contains(x.representative_point())]
        return unary_union(found) if found else g

    features, count, skipped = [], Counter(), Counter()
    for f in read_features(src):
        p = f["properties"]
        if p.get("boundary") != "administrative" or not is_vn(p):
            continue
        level, full = p.get("admin_level"), vn_name(p)
        if level == "4" and full.startswith(PROVINCE_PREFIXES):
            kind = "province"
            name = next(full[len(x):] for x in PROVINCE_PREFIXES if full.startswith(x))
        elif level == "6" and full.startswith(COMMUNE_PREFIXES):
            kind = "commune"
            name = full
        else:
            skipped[f"level {level}: {full}"] += 1
            continue
        geom = shape(f["geometry"])
        pt = label_point(land_part(geom) if kind == "province" else geom)
        if not vn.contains(pt):
            skipped[f"outside Vietnam: {full}"] += 1
            continue
        count[kind if kind == "province" else next(x.strip() for x in COMMUNE_PREFIXES if full.startswith(x))] += 1
        features.append({"type": "Feature",
                         "geometry": {"type": "Point", "coordinates": [round(pt.x, 6), round(pt.y, 6)]},
                         "properties": {"kind": kind, "name": name, "full_name": full,
                                        "area": round(geom.area * SQ_KM_PER_SQ_DEGREE, 1)}})
    # Larger units first, so they win when labels collide.
    features.sort(key=lambda f: -f["properties"]["area"])
    with open(dst, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f, ensure_ascii=False,
                  separators=(",", ":"))
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump({"count": dict(count), "skipped": dict(skipped),
                   "provinces": sorted(x["properties"]["full_name"] for x in features
                                       if x["properties"]["kind"] == "province")},
                  f, ensure_ascii=False, indent=1)
    print(json.dumps(dict(count), ensure_ascii=False), "skipped:", sum(skipped.values()))


if __name__ == "__main__":
    main(*sys.argv[1:4])
