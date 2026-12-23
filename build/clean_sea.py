#!/usr/bin/env python3
"""Clean foreign names in the open East Sea, outside Hoang Sa and Truong Sa.

OSM has Chinese names on seamounts, ridges, wrecks and reserves all over the sea, and the sea itself
is named "南海/Biển Đông/South China Sea". clean_osm.py only looks inside the two archipelagos.

Rules, for objects inside the area (east-sea.geojson, open water only):
  - An object with name:vi keeps that name and no other: the sea is "Biển Đông".
  - Objects with a value in a foreign script, and straits without name:vi, lose their name and
    administrative tags. (Seamounts are tagged natural=strait in OSM.)
  - Objects with an address lose all tags: a house in the open sea is a mapping mistake.
  - Vietnamese administrative boundaries are left untouched.
  - A relation is only edited when all its known members are inside, so that provinces or countries
    whose waters reach into the area keep their names on land.

Outside the area, seas, bays and straits whose name holds the Vietnamese name next to a foreign one
("北部湾 Vịnh Bắc Bộ") keep the Vietnamese name only.

    osmium extract -s complete_ways -p east-sea.geojson region.osm.pbf -o sea.osm.pbf
    osmium tags-filter -R region.osm.pbf nwr/place=sea,ocean nwr/natural=bay,strait -o waters.osm.pbf
    python clean_sea.py east-sea.geojson sea.osm.pbf waters.osm.pbf sea.osc
"""
import json
import sys

import osmium
from shapely.geometry import Point, shape
from shapely.prepared import prep

from clean_osm import FOREIGN_SCRIPT, NAME_KEYS, is_vn_boundary, should_drop


def is_name(k):
    return any(k == p or k.startswith((p + ":", p + "_")) for p in NAME_KEYS)


def vietnamese_only(tags):
    new = {k: v for k, v in tags.items() if not is_name(k) and not FOREIGN_SCRIPT.search(v)}
    new["name"] = new["name:vi"] = tags["name:vi"]
    return new


def clean(tags):
    if any(k.startswith("addr:") for k in tags):
        return {}
    if tags.get("name:vi"):
        return vietnamese_only(tags)
    if tags.get("natural") == "strait" or any(FOREIGN_SCRIPT.search(v) for v in tags.values()):
        return {k: v for k, v in tags.items() if not should_drop(k, v)}
    return tags


def main(area_path, sea_path, waters_path, osc_path):
    with open(area_path, encoding="utf-8") as f:
        area = prep(shape(json.load(f)["features"][0]["geometry"]))

    nodes, ways, done = set(), set(), set()
    w = osmium.SimpleWriter(osc_path, overwrite=True)

    def write(o, old, new):
        kind = "node" if o.is_node() else "way" if o.is_way() else "relation"
        if new == old or (kind, o.id) in done:
            return
        done.add((kind, o.id))
        getattr(w, f"add_{kind}")(o.replace(tags=new, version=o.version + 1))
        print(f"{kind} {o.id}: {old.get('name', '(no name)')} -> {new.get('name', '(removed)')}")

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
        write(o, old, clean(old))

    for o in osmium.FileProcessor(waters_path):
        old = dict(o.tags)
        name, vi = old.get("name", ""), old.get("name:vi")
        if vi and vi in name and FOREIGN_SCRIPT.search(name):
            write(o, old, vietnamese_only(old))
    w.close()


if __name__ == "__main__":
    main(*sys.argv[1:5])
