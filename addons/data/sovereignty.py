"""Hoang Sa and Truong Sa as the add-ons need them, from the same files as the map."""
import json
import os

from shapely.geometry import shape

BUILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "build")

# In the order of the polygons in sovereignty-areas.geojson.
ARCHIPELAGOS = (
    {"name": "Quần đảo Hoàng Sa", "short": "Hoàng Sa", "group": "hoang-sa",
     "zone": "Đặc khu Hoàng Sa", "province": "Thành phố Đà Nẵng"},
    {"name": "Quần đảo Trường Sa", "short": "Trường Sa", "group": "truong-sa",
     "zone": "Đặc khu Trường Sa", "province": "Tỉnh Khánh Hòa"},
)


def _features(name):
    with open(os.path.join(BUILD, name), encoding="utf-8") as f:
        return json.load(f)["features"]


def areas():
    """[(archipelago, polygon)]"""
    polygons = list(shape(_features("sovereignty-areas.geojson")[0]["geometry"]).geoms)
    if len(polygons) != len(ARCHIPELAGOS):
        raise SystemExit(f"sovereignty-areas.geojson: expected {len(ARCHIPELAGOS)} polygons, found {len(polygons)}")
    return list(zip(ARCHIPELAGOS, polygons))


def islands():
    """[(name, archipelago, lon, lat)]: labels of the islands and reefs on the map."""
    found = []
    for f in _features("sovereignty-labels.geojson"):
        p = f["properties"]
        if p.get("kind") == "label" and p.get("rank") == "island":
            a = next(x for x in ARCHIPELAGOS if p["group"].startswith(x["group"]))
            found.append((p["label"], a, *f["geometry"]["coordinates"]))
    return found


def archipelago_points():
    """[(archipelago, lon, lat)]: label position of both archipelagos."""
    found = []
    for f in _features("sovereignty-labels.geojson"):
        p = f["properties"]
        if p.get("kind") == "label" and p.get("rank") == "archipelago":
            a = next(x for x in ARCHIPELAGOS if x["group"] == p["group"])
            found.append((a, *f["geometry"]["coordinates"]))
    return found
