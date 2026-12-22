#!/usr/bin/env python3
"""Remove place=state/province from nodes located in Vietnam.

OSM still has label nodes for former provinces (Hà Giang, Kon Tum... merged on 1 July 2025) and a
few mistagged ones ("Huyện Hương Sơn" as place=state). Province labels on this map come from the
current boundaries (admin_labels.py), so these nodes lose their place tag. The nodes themselves
stay, since they may be members of relations.

    osmium tags-filter region-clean.osm.pbf n/place=state,province -R -o province-nodes.osm.pbf
    python drop_old_province_labels.py admin.geojsonseq province-nodes.osm.pbf old-provinces.osc
"""
import json
import sys

import osmium
from shapely.geometry import Point, shape
from shapely.prepared import prep


def vn_boundary(path):
    with open(path, encoding="utf-8") as src:
        for line in src:
            line = line.strip().lstrip("\x1e")
            if not line:
                continue
            f = json.loads(line)
            p = f["properties"]
            if p.get("admin_level") == "2" and (p.get("ISO3166-1") == "VN" or p.get("name") == "Việt Nam"):
                return prep(shape(f["geometry"]))
    sys.exit("Vietnam country boundary not found")


def main(admin_path, nodes_path, osc_path):
    vn = vn_boundary(admin_path)
    w = osmium.SimpleWriter(osc_path, overwrite=True)
    dropped = []
    for o in osmium.FileProcessor(nodes_path, osmium.osm.NODE):
        if o.tags.get("place") not in ("state", "province"):
            continue
        if not vn.contains(Point(o.location.lon, o.location.lat)):
            continue
        tags = {t.k: t.v for t in o.tags if t.k != "place"}
        w.add_node(o.replace(tags=tags, version=o.version + 1))
        dropped.append(o.tags.get("name", ""))
    w.close()
    print(f"dropped place on {len(dropped)} nodes:", ", ".join(sorted(dropped)))


if __name__ == "__main__":
    main(*sys.argv[1:4])
