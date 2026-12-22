#!/usr/bin/env python3
"""Outline used by the Vietnam-only map: the country boundary (with its territorial sea), Hoang Sa,
Truong Sa and the East Sea around them.

    python vietnam_area.py admin.geojsonseq sovereignty-areas.geojson vietnam.geojson band.geojson

band.geojson is a narrow strip just outside the outline, used to find objects crossing it. Both files
hold a single MultiPolygon feature, because osmium only reads the first one.
"""
import json
import sys

from shapely.geometry import Polygon, mapping, shape
from shapely.ops import unary_union

# Open sea linking the two archipelagos. Touches no foreign land.
EAST_SEA = Polygon([(109.6, 7.5), (111.3, 6.8), (116.0, 6.8), (117.0, 9.0), (117.0, 12.0),
                    (115.6, 15.5), (113.2, 17.3), (110.9, 17.3), (109.6, 15.5)])
# About 500 m, so that boundary lines and coastal features on the edge are kept whole.
MARGIN = 0.005
BAND = 0.05


def country(path):
    with open(path, encoding="utf-8") as src:
        for line in src:
            line = line.strip().lstrip("\x1e")
            if not line:
                continue
            f = json.loads(line)
            p = f["properties"]
            if p.get("admin_level") == "2" and (p.get("ISO3166-1") == "VN" or p.get("name") == "Việt Nam"):
                return shape(f["geometry"])
    sys.exit("Vietnam country boundary not found")


def write(path, name, area):
    parts = list(area.geoms) if area.geom_type == "MultiPolygon" else [area]
    geom = {"type": "MultiPolygon", "coordinates": [mapping(p)["coordinates"] for p in parts]}
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": name}, "geometry": geom}]}, f)
    print(f"{name}: {len(parts)} parts, bounds {[round(v, 2) for v in area.bounds]}")


def main(admin_path, areas_path, out_path, band_path):
    with open(areas_path, encoding="utf-8") as f:
        areas = [shape(x["geometry"]) for x in json.load(f)["features"]]
    area = unary_union([country(admin_path).buffer(MARGIN), EAST_SEA, *areas]).simplify(0.0005)
    write(out_path, "Vietnam", area)
    write(band_path, "band", area.buffer(BAND).difference(area))


if __name__ == "__main__":
    main(*sys.argv[1:5])
