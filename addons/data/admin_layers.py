#!/usr/bin/env python3
"""Write the administrative layers: country, provinces, communes, islands (GeoJSON, WGS 84).

    python admin_layers.py addon-admin.geojsonseq <output directory>

Boundaries of coastal provinces come from OSM and include the sea: do not compute land area from them.
"""
import json
import os
import sys

from shapely.geometry import mapping, shape
from shapely.prepared import prep

from admin_labels import COMMUNE_PREFIXES, PROVINCE_PREFIXES, read_features, vn_name
from sovereignty import islands


def split_name(full, prefixes):
    """"Phường Ba Đình" -> ("Phường", "Ba Đình")"""
    prefix = next(p for p in prefixes if full.startswith(p))
    return prefix.strip(), full[len(prefix):]


def write(directory, layer, features):
    features = [{"type": "Feature", "properties": p, "geometry": mapping(g)} for p, g in features]
    with open(os.path.join(directory, layer + ".geojson"), "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{layer}: {len(features)}")


def main(src, directory):
    country, provinces, communes = [], [], []
    for f in read_features(src):
        p = f["properties"]
        if p.get("boundary") != "administrative":  # boundary=historic: the provinces before July 2025
            continue
        level, full = p.get("admin_level"), vn_name(p)
        if level == "2" and (p.get("ISO3166-1") == "VN" or p.get("name") == "Việt Nam"):
            country.append(({"name": "Việt Nam", "iso_code": "VN"}, shape(f["geometry"])))
        elif level == "4" and full.startswith(PROVINCE_PREFIXES):
            kind, name = split_name(full, PROVINCE_PREFIXES)
            provinces.append(({"name": name, "full_name": full, "type": kind}, shape(f["geometry"])))
        elif level == "6" and full.startswith(COMMUNE_PREFIXES):
            kind, name = split_name(full, COMMUNE_PREFIXES)
            communes.append(({"name": name, "full_name": full, "type": kind}, shape(f["geometry"])))

    # name:vi also exists on foreign boundaries ("Tỉnh Viêng Chăn"): keep what lies in Vietnam.
    vietnam = prep(country[0][1].buffer(0.05))
    provinces = [x for x in provinces if vietnam.contains(x[1].representative_point())]
    communes = [x for x in communes if vietnam.contains(x[1].representative_point())]

    prepared = [(p["full_name"], prep(g)) for p, g in provinces]
    for p, g in communes:
        point = g.representative_point()
        p["province"] = next((name for name, area in prepared if area.contains(point)), None)

    write(directory, "country", country)
    write(directory, "provinces", sorted(provinces, key=lambda x: x[0]["name"]))
    write(directory, "communes", sorted(communes, key=lambda x: (x[0]["province"] or "", x[0]["name"])))
    write(directory, "islands", [
        ({"name": name, "archipelago": a["name"], "commune": a["zone"], "province": a["province"],
          "country": "Việt Nam"}, shape({"type": "Point", "coordinates": [lon, lat]}))
        for name, a, lon, lat in islands()])


if __name__ == "__main__":
    main(*sys.argv[1:3])
