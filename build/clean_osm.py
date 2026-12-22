#!/usr/bin/env python3
"""Clean OSM data inside the Hoang Sa (Paracel) and Truong Sa (Spratly) areas.

OSM data there carries the administrative names of other countries (三沙市, 永乐群岛, 南沙区,
Kalayaan...), their boundaries, and ferry routes from Hainan. This script strips them from the
source data, so the tiles come out clean for any style and any renderer. Vietnamese labels are
added by a separate layer (sovereignty-labels.geojson), not taken from OSM.

Rules, for objects inside or touching the areas (sovereignty-areas.geojson):
  - Drop every name tag (name, name:*, alt_name, official_name...) and administrative tag
    (place, boundary, admin_level, is_in, addr:*, wikidata, wikipedia...).
  - Ferry routes (route=ferry, way or relation): drop all tags.
  - Vietnamese administrative boundaries (ISO3166 VN, names starting with "Tỉnh", "Thành phố",
    "Đặc khu", "Xã", "Phường"...) are left untouched.
  - Country boundaries of other states (admin_level 2): drop the members inside the areas.
    Lower levels (province, city, district...) touching the areas: drop all tags.
  - Natural geometry (coastline, reef, sand, land) is kept so islands and reefs can be drawn.

Usage:
    osmium extract -s complete_ways -p sovereignty-areas.geojson region.osm.pbf -o inside.osm.pbf
    python clean_osm.py sovereignty-areas.geojson inside.osm.pbf clean.osc report.json
    osmium apply-changes region.osm.pbf clean.osc -o region-clean.osm.pbf

Edited objects get version + 1 so that apply-changes picks the edited copy.
"""
import json
import re
import sys
from collections import Counter

import osmium
from shapely.geometry import Point, shape
from shapely.prepared import prep

NAME_KEYS = ("name", "alt_name", "official_name", "int_name", "loc_name", "old_name",
             "short_name", "reg_name", "nat_name", "sorting_name", "not:name")
DROP_KEYS = {"ref", "description", "inscription", "official_status", "place", "boundary",
             "admin_level", "border_type", "is_in", "wikidata", "wikipedia", "population",
             "capital", "ref:gb", "postal_code", "designation", "operator", "brand", "flag"}
DROP_PREFIXES = ("is_in:", "addr:", "wikipedia:", "wikidata:", "subject:", "operator:",
                 "brand:", "ISO3166", "ref:")

# Han, kana, hangul, Thai: any value containing them is dropped, whatever the key (ref=民航机坪).
FOREIGN_SCRIPT = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\u0e00-\u0e7f\U00020000-\U0002ffff]")

VN_PREFIXES = ("Tỉnh ", "Thành phố ", "Đặc khu ", "Xã ", "Phường ", "Thị trấn ", "Huyện ",
               "Quận ", "Thị xã ")


def should_drop(k, v=""):
    if k in DROP_KEYS or k.startswith(DROP_PREFIXES) or FOREIGN_SCRIPT.search(v):
        return True
    return any(k == p or k.startswith(p + ":") or k.startswith(p + "_") for p in NAME_KEYS)


def is_vn_boundary(tags):
    """Vietnamese administrative boundary (Khánh Hòa, Đặc khu Trường Sa...): never stripped."""
    iso = tags.get("ISO3166-2", "") + tags.get("ISO3166-1", "")
    name = tags.get("name", "")
    return iso.startswith("VN") or name == "Việt Nam" or name.startswith(VN_PREFIXES)


def names_of(tags):
    return {k: v for k, v in tags.items() if k == "name" or k.startswith("name:zh")
            or k in ("name:vi", "name:en", "official_name")}


def main(areas_path, inside_path, osc_path, report_path):
    with open(areas_path, encoding="utf-8") as f:
        areas = [prep(shape(x["geometry"])) for x in json.load(f)["features"]]

    def inside(lon, lat):
        p = Point(lon, lat)
        return any(a.contains(p) for a in areas)

    # Pass 1: which nodes and ways are inside.
    nodes_in, ways_in = set(), set()
    for o in osmium.FileProcessor(inside_path).with_locations():
        if o.is_node():
            if o.location.valid() and inside(o.location.lon, o.location.lat):
                nodes_in.add(o.id)
        elif o.is_way():
            if any(n.ref in nodes_in for n in o.nodes):
                ways_in.add(o.id)

    edited = Counter()
    dropped_names = Counter()
    kept_names = Counter()
    w = osmium.SimpleWriter(osc_path, overwrite=True)

    def clean(tags, drop_all=False):
        old = dict(tags)
        new = {} if drop_all else {k: v for k, v in old.items() if not should_drop(k, v)}
        return old, new

    def record_names(old, kind):
        for k, v in names_of(old).items():
            dropped_names[f"{kind} {k}={v}"] += 1

    # Pass 2: edit and write.
    for o in osmium.FileProcessor(inside_path):
        if o.is_node():
            if o.id not in nodes_in or not len(o.tags):
                continue
            old, new = clean(o.tags)
            if new != old:
                record_names(old, "node")
                w.add_node(o.replace(tags=new, version=o.version + 1))
                edited["node"] += 1
        elif o.is_way():
            if o.id not in ways_in or not len(o.tags):
                continue
            ferry = o.tags.get("route") == "ferry"
            old, new = clean(o.tags, drop_all=ferry)
            if new != old:
                record_names(old, "way")
                w.add_way(o.replace(tags=new, version=o.version + 1))
                edited["ferry way" if ferry else "way"] += 1
        elif o.is_relation():
            def member_inside(m):
                return (m.type == "n" and m.ref in nodes_in) or (m.type == "w" and m.ref in ways_in)
            if not any(member_inside(m) for m in o.members):
                continue
            tags = dict(o.tags)
            is_boundary = tags.get("type") == "boundary" or "boundary" in tags
            ferry = tags.get("route") == "ferry"
            if is_boundary and is_vn_boundary(tags):
                edited["VN boundary relation kept"] += 1
                kept_names[tags.get("name", "")] += 1
                continue
            if ferry:
                old, new = clean(o.tags, drop_all=True)
                kind = "ferry relation"
            elif is_boundary:
                # A country boundary (admin_level 2) only loses the part inside the areas. Foreign
                # boundaries of a lower level (Sansha, Hainan, Kalayaan...) are dropped entirely:
                # the part outside could still draw a line around the islands.
                rest = [(m.type, m.ref, m.role) for m in o.members if not member_inside(m)]
                if tags.get("admin_level", "") == "2" and rest:
                    w.add_relation(o.replace(members=rest, version=o.version + 1))
                    edited["boundary relation trimmed"] += 1
                    dropped_names[f"relation(trimmed) name={tags.get('name')}"] += 1
                    continue
                old, new = clean(o.tags, drop_all=True)
                kind = "boundary relation dropped"
            else:
                old, new = clean(o.tags)
                kind = "relation"
            if new != old:
                record_names(old, "relation")
                w.add_relation(o.replace(tags=new, version=o.version + 1))
                edited[kind] += 1
    w.close()

    report = {"nodes_inside": len(nodes_in), "ways_touching": len(ways_in), "edited": dict(edited),
              "vn_boundaries_kept": sorted(kept_names), "dropped_names": dict(dropped_names.most_common())}
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in report.items() if k != "dropped_names"}, ensure_ascii=False))
    print("distinct names dropped:", len(dropped_names))


if __name__ == "__main__":
    main(*sys.argv[1:5])
