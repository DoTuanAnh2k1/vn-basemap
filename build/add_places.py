#!/usr/bin/env python3
"""Turn build/extra-places.tsv into OSM nodes, leaving out what OpenStreetMap has already.

    osmium tags-filter region/places.osm.pbf nwr/name -o region/named.osm.pbf
    python add_places.py build/extra-places.tsv region/named.osm.pbf region/extra.osm.pbf
    osmium merge region/final.osm.pbf region/extra.osm.pbf ...

The nodes have the tags that OSM uses, so the tiles, the style and the search treat them like any other
place. A place is left out if OSM has one of the same name near it, or one of the same kind and
a longer or shorter name next to it.
"""
import csv
import math
import sys
from collections import Counter, defaultdict

import osmium

from place_index import classify, read_named
from vn_names import same_name

TAGS = {
    "kindergarten": {"amenity": "kindergarten"}, "school": {"amenity": "school"}, "college": {"amenity": "college"},
    "hospital": {"amenity": "hospital"}, "clinic": {"amenity": "clinic"}, "townhall": {"amenity": "townhall"},
    "police": {"amenity": "police"}, "post_office": {"amenity": "post_office"},
    "marketplace": {"amenity": "marketplace"}, "supermarket": {"shop": "supermarket"}, "fuel": {"amenity": "fuel"},
    "bus_station": {"amenity": "bus_station"}, "ferry_terminal": {"amenity": "ferry_terminal"},
    "temple": {"amenity": "place_of_worship", "religion": "buddhist"},
    "church": {"amenity": "place_of_worship", "religion": "christian"}, "shrine": {"amenity": "place_of_worship"},
    "stadium": {"leisure": "stadium"}, "sports_centre": {"leisure": "sports_centre"}, "park": {"leisure": "park"},
    "community_centre": {"amenity": "community_centre"}, "library": {"amenity": "library"},
    "museum": {"tourism": "museum"}, "attraction": {"tourism": "attraction"}, "hotel": {"tourism": "hotel"},
}
# Above every node of OSM and those of addons/data/add_sovereignty.py, and low enough for the arrays of Planetiler.
FIRST_ID = 21_000_000_000
SAME = 2000      # metres within which two places of one name are one place
SAME_COMMUNE = 10_000  # the same if the name has the commune in it: there is one "Chợ Pắc Ta" around
SIMILAR = 300    # the same for "THPT Quang Trung" and "THPT Quang Trung - Đống Đa"
CELL = 0.1       # degrees, more than SAME_COMMUNE


def metres(a, b):
    return math.hypot((a[0] - b[0]) * 111_320 * math.cos(math.radians(a[1])), (a[1] - b[1]) * 110_574)


class Known:
    """Names by position."""

    def __init__(self):
        self.cells = defaultdict(list)

    def add(self, name, kind, at):
        words = same_name(name)
        if words:
            self.cells[int(at[0] // CELL), int(at[1] // CELL)].append((words, set(words.split()), kind, at))

    def has(self, name, kind, at, same=SAME):
        words = same_name(name)
        split = set(words.split())
        x, y = int(at[0] // CELL), int(at[1] // CELL)
        for i in (x - 1, x, x + 1):
            for j in (y - 1, y, y + 1):
                for other, other_split, other_kind, where in self.cells.get((i, j), ()):
                    if other == words and metres(at, where) < same:
                        return True
                    if other_kind == kind and (split <= other_split or other_split <= split) and metres(at, where) < SIMILAR:
                        return True
        return False


def main(extra_path, named_path, out):
    with open(extra_path, encoding="utf-8") as f:
        extra = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    known = Known()
    for name, others, kind, _, lon, lat in read_named(named_path):
        known.add(name, kind, (lon, lat))
        if others:
            known.add(others, kind, (lon, lat))
    added, present = Counter(), 0
    with osmium.SimpleWriter(out, overwrite=True) as writer:
        for p in extra:
            at, tags = (float(p["lon"]), float(p["lat"])), TAGS[p["kind"]]
            kind = classify(tags)[0]
            same = SAME_COMMUNE if p["confirmed_by"] == "name" else SAME
            if known.has(p["name"].removesuffix(" (cũ)"), kind, at, same):
                present += 1
                continue
            known.add(p["name"], kind, at)
            writer.add_node(osmium.osm.mutable.Node(
                id=FIRST_ID + sum(added.values()), version=1, location=at, tags={**tags, "name": p["name"]}))
            added[p["province"]] += 1
    print(f"{sum(added.values())} places added, {present} are in OpenStreetMap already: {dict(added)}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
