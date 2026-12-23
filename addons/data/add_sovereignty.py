#!/usr/bin/env python3
"""Put Hoang Sa and Truong Sa into the OSM data used by the add-ons.

On the map their names come from a separate label layer. Search, routing and PostGIS read the OSM data
itself, where clean_osm.py has removed every name in both archipelagos. OSM also has no boundary for
Dac khu Hoang Sa, and the ones of Vietnam, Da Nang and Khanh Hoa leave out all or part of the islands.

  - Adds a named node for both archipelagos and for each island and reef of sovereignty-labels.geojson.
  - Extends the boundaries of Vietnam, Da Nang, Khanh Hoa and both special zones over the areas of
    sovereignty-areas.geojson. Outlines around single islands and reefs give way to the one of the whole
    area. A special zone missing from OSM is created.

The added outlines are the ones this project uses to draw the islands, not legal baselines.

    python add_sovereignty.py admin.geojsonseq admin.osm.pbf sovereignty.osc
"""
import sys

import osmium
from osmium.osm import mutable
from shapely.geometry import LineString, Point, shape
from shapely.ops import unary_union
from shapely.prepared import prep

from admin_labels import read_features, vn_name
from sovereignty import archipelago_points, areas, islands

# Above every ID in use on OSM (nodes passed 13 billion in 2025).
FIRST_ID = 20_000_000_000
# Gap left around a boundary that crosses the edge of an area: rings of a multipolygon must not touch.
GAP = 0.002
MIN_AREA = 1e-4  # square degrees


def polygons(g):
    return [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and p.area > MIN_AREA]


def missing_part(area, boundary):
    """Polygons of `area` that `boundary` does not cover yet."""
    return polygons(area.difference(boundary.buffer(GAP)).simplify(GAP / 4))


class Additions:
    """New objects, kept in memory because a change file is written nodes first."""

    def __init__(self):
        self.next_id = FIRST_ID
        self.nodes, self.ways, self.relations = [], [], []

    def new_id(self):
        self.next_id += 1
        return self.next_id

    def node(self, lon, lat, tags=None):
        i = self.new_id()
        self.nodes.append(mutable.Node(id=i, version=1, location=(lon, lat), tags=tags or {}))
        return i

    def ring(self, coords):
        refs = [self.node(*c[:2]) for c in coords[:-1]]
        i = self.new_id()
        self.ways.append(mutable.Way(id=i, version=1, nodes=refs + refs[:1], tags={}))
        return i

    def members(self, parts):
        found = []
        for p in parts:
            found.append(("w", self.ring(p.exterior.coords), "outer"))
            found.extend(("w", self.ring(r.coords), "inner") for r in p.interiors)
        return found

    def write(self, path):
        w = osmium.SimpleWriter(path, overwrite=True)
        for n in self.nodes:
            w.add_node(n)
        for x in self.ways:
            w.add_way(x)
        for r in self.relations:
            w.add_relation(r)
        w.close()


def key(tags):
    """What identifies a boundary to extend: "Việt Nam", or the full name of a province or commune."""
    level = tags.get("admin_level")
    if level == "2" and (tags.get("ISO3166-1") == "VN" or tags.get("name") == "Việt Nam"):
        return ("2", "Việt Nam")
    return (level, vn_name(tags))


def main(admin_path, pbf_path, osc_path):
    wanted = {("2", "Việt Nam"): []}
    for a, polygon in areas():
        wanted[("2", "Việt Nam")].append(polygon)
        wanted[("4", a["province"])] = [polygon]
        wanted[("6", a["zone"])] = [polygon]

    boundaries = {}
    for f in read_features(admin_path):
        k = key(f["properties"])
        # Former provinces are in the file too, as boundary=historic.
        if k in wanted and f["properties"].get("boundary") == "administrative":
            boundaries[k] = shape(f["geometry"])

    out = Additions()
    for a, lon, lat in archipelago_points():
        # alt_name: "Hoàng Sa" alone is also a street name in many cities.
        out.node(lon, lat, {"place": "archipelago", "name": a["name"], "name:vi": a["name"],
                            "alt_name": a["short"]})
    for name, _, lon, lat in islands():
        out.node(lon, lat, {"place": "island" if name.startswith("Đảo ") else "islet",
                            "name": name, "name:vi": name})

    everything = prep(unary_union([polygon for _, polygon in areas()]))
    inside = {}  # ways within one of the areas
    done = set()
    for o in osmium.FileProcessor(pbf_path).with_locations().with_filter(
            osmium.filter.EntityFilter(osmium.osm.WAY | osmium.osm.RELATION)):
        if o.is_way():
            if len(o.nodes) > 1 and everything.contains(Point(o.nodes[0].lon, o.nodes[0].lat)):
                line = LineString([(n.lon, n.lat) for n in o.nodes])
                if everything.contains(line):
                    inside[o.id] = line
            continue
        if o.tags.get("boundary") != "administrative":
            continue
        k = key(dict(o.tags))
        if k not in wanted or k in done:
            continue
        done.add(k)
        if k not in boundaries:
            sys.exit(f"{k[1]}: relation {o.id} has no valid polygon")
        # Polygons within an area are replaced. Keeping them would leave strips of sea, and reefs next to an
        # outline, that belong to nobody.
        rest = unary_union([p for p in boundaries[k].geoms if not any(area.contains(p) for area in wanted[k])])
        parts = [p for area in wanted[k] for p in missing_part(area, rest)]
        if parts:
            members = [(m.type, m.ref, m.role) for m in o.members
                       if m.type != "w" or m.ref not in inside or not inside[m.ref].disjoint(rest)]
            members += out.members(parts)
            out.relations.append(o.replace(members=members, version=o.version + 1, tags=dict(o.tags)))
        print(f"{k[1]}: relation {o.id}, {len(parts)} polygons added")

    for k in wanted.keys() - done:
        if k[0] != "6":
            sys.exit(f"{k[1]}: boundary not found")
        out.relations.append(mutable.Relation(
            id=out.new_id(), version=1, members=out.members(wanted[k]),
            tags={"type": "boundary", "boundary": "administrative", "admin_level": "6",
                  "name": k[1], "name:vi": k[1]}))
        print(f"{k[1]}: not in OSM, boundary created")
    out.write(osc_path)
    print(f"{len(islands())} islands and reefs named")


if __name__ == "__main__":
    main(*sys.argv[1:4])
