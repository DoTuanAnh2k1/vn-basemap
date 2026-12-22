#!/usr/bin/env python3
"""Vietnam-only map: remove what sticks out across the border.

`osmium extract` keeps whole any object that touches the outline, so forests, roads and boundaries of
neighbouring countries spill over. Input is a complete extract of a narrow band around the outline.

  - Objects with most of their nodes outside lose their tags.
  - Foreign country boundaries keep only the members shared with Vietnam.
  - Foreign boundaries of a lower level lose their tags. Vietnamese ones are left alone.

    python trim_neighbours.py vietnam.geojson band.osm.pbf trim.osc
"""
import json
import sys
from collections import Counter

import osmium
from shapely.geometry import Point, shape
from shapely.prepared import prep

from clean_osm import is_vn_boundary


def main(area_path, band_path, osc_path):
    with open(area_path, encoding="utf-8") as f:
        area = prep(shape(json.load(f)["features"][0]["geometry"]))

    inside = set()
    ways = {}  # id -> (nodes inside, nodes)
    edited = Counter()
    w = osmium.SimpleWriter(osc_path, overwrite=True)
    for o in osmium.FileProcessor(band_path).with_locations():
        if o.is_node():
            if o.location.valid() and area.contains(Point(o.location.lon, o.location.lat)):
                inside.add(o.id)
        elif o.is_way():
            n_in, n = sum(1 for x in o.nodes if x.ref in inside), len(o.nodes)
            ways[o.id] = (n_in, n)
            if len(o.tags) and n_in * 2 < n:
                w.add_way(o.replace(tags={}, version=o.version + 1))
                edited["way"] += 1
        elif o.is_relation():
            tags = dict(o.tags)
            if not tags or is_vn_boundary(tags):
                continue
            if tags.get("type") == "boundary" and tags.get("boundary") == "administrative":
                shared = [(m.type, m.ref, m.role) for m in o.members
                          if m.type == "w" and m.ref in ways and ways[m.ref][0] * 2 >= ways[m.ref][1]]
                if tags.get("admin_level") == "2" and shared:
                    w.add_relation(o.replace(members=shared, version=o.version + 1))
                    edited["country boundary"] += 1
                else:
                    w.add_relation(o.replace(tags={}, version=o.version + 1))
                    edited["foreign boundary"] += 1
                continue
            known = [ways[m.ref] for m in o.members if m.type == "w" and m.ref in ways]
            if known and sum(a for a, _ in known) * 2 < sum(b for _, b in known):
                w.add_relation(o.replace(tags={}, version=o.version + 1))
                edited["relation"] += 1
    w.close()
    print("trimmed:", dict(edited))


if __name__ == "__main__":
    main(*sys.argv[1:4])
