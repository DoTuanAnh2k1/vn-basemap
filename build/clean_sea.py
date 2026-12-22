#!/usr/bin/env python3
"""Clean foreign names in the open East Sea, outside Hoang Sa and Truong Sa.

OSM has Chinese names on seamounts, ridges, wrecks and reserves all over the sea, and the sea itself
is named "南海/Biển Đông/South China Sea". clean_osm.py only looks inside the two archipelagos.

Rules, for objects inside the area (east-sea.geojson, open water only):
  - An object with name:vi keeps that name and no other: the sea is "Biển Đông".
  - Objects with a value in a foreign script, and straits without name:vi, lose their name and
    administrative tags. (Seamounts are tagged natural=strait in OSM.)
  - Vietnamese administrative boundaries are left untouched.
  - A relation is only edited when all its known members are inside, so that provinces or countries
    whose waters reach into the area keep their names on land.

    osmium extract -s complete_ways -p east-sea.geojson region.osm.pbf -o sea.osm.pbf
    python clean_sea.py east-sea.geojson sea.osm.pbf sea.osc
"""
import json
import sys

import osmium
from shapely.geometry import Point, shape
from shapely.prepared import prep

from clean_osm import FOREIGN_SCRIPT, NAME_KEYS, is_vn_boundary, should_drop


def is_name(k):
    return any(k == p or k.startswith((p + ":", p + "_")) for p in NAME_KEYS)


def clean(tags):
    if tags.get("name:vi"):
        new = {k: v for k, v in tags.items() if not is_name(k) and not FOREIGN_SCRIPT.search(v)}
        new["name"] = new["name:vi"] = tags["name:vi"]
        return new
    if tags.get("natural") == "strait" or any(FOREIGN_SCRIPT.search(v) for v in tags.values()):
        return {k: v for k, v in tags.items() if not should_drop(k, v)}
    return tags


def main(area_path, sea_path, osc_path):
    with open(area_path, encoding="utf-8") as f:
        area = prep(shape(json.load(f)["features"][0]["geometry"]))

    nodes, ways = set(), set()
    w = osmium.SimpleWriter(osc_path, overwrite=True)
    for o in osmium.FileProcessor(sea_path).with_locations():
        if o.is_node():
            if not (o.location.valid() and area.contains(Point(o.location.lon, o.location.lat))):
                continue
            nodes.add(o.id)
        elif o.is_way():
            if not any(n.ref in nodes for n in o.nodes):
                continue
            ways.add(o.id)
        else:
            known = [m.ref in ways if m.type == "w" else m.ref in nodes for m in o.members if m.type in "nw"]
            if not known or not all(known):
                continue
        old = dict(o.tags)
        if not old or is_vn_boundary(old):
            continue
        new = clean(old)
        if new == old:
            continue
        edited = o.replace(tags=new, version=o.version + 1)
        (w.add_node if o.is_node() else w.add_way if o.is_way() else w.add_relation)(edited)
        kind = "node" if o.is_node() else "way" if o.is_way() else "relation"
        print(f"{kind} {o.id}: {old.get('name', '(no name)')} -> {new.get('name', '(removed)')}")
    w.close()


if __name__ == "__main__":
    main(*sys.argv[1:4])
