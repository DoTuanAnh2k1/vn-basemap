#!/usr/bin/env python3
"""Check the output of addons/data/prepare.sh, above all Hoang Sa and Truong Sa. Exits with 1 on failure.

    python check_data.py addons/data/out
"""
import json
import os
import sys

import osmium
from shapely.geometry import Point, shape

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "data"), os.path.join(HERE, "..", "..", "build")]
from add_places import FIRST_ID  # noqa: E402
from clean_osm import FOREIGN_SCRIPT  # noqa: E402
from sovereignty import areas, islands  # noqa: E402

MIN_COMMUNES = 3200
failures = []


def fail(msg):
    failures.append(msg)
    print("FAIL", msg)


def layer(directory, name):
    with open(os.path.join(directory, name + ".geojson"), encoding="utf-8") as f:
        return [(x["properties"], shape(x["geometry"])) for x in json.load(f)["features"]]


def main(directory):
    country, provinces = layer(directory, "country"), layer(directory, "provinces")
    communes, points = layer(directory, "communes"), layer(directory, "islands")

    if len(country) != 1:
        fail(f"{len(country)} country polygons")
    if len(provinces) != 34:
        fail(f"{len(provinces)} provinces: {[p['name'] for p, _ in provinces]}")
    if len(communes) < MIN_COMMUNES:
        fail(f"only {len(communes)} communes")
    orphans = [p["full_name"] for p, _ in communes if not p["province"]]
    if orphans:
        fail(f"{len(orphans)} communes without a province: {orphans[:5]}")

    # Every island, and at least 99% of both areas, belongs to Vietnam at each level. The rest is the
    # thin gap that add_sovereignty.py leaves around a boundary crossing the edge of an area.
    for a, area in areas():
        for name, found in (("Việt Nam", country),
                            (a["province"], [x for x in provinces if x[0]["full_name"] == a["province"]]),
                            (a["zone"], [x for x in communes if x[0]["full_name"] == a["zone"]])):
            if len(found) != 1:
                fail(f"{a['name']}: {len(found)} boundaries named {name}")
                continue
            boundary = found[0][1]
            share = boundary.intersection(area).area / area.area
            print(f"{a['name']}: {share:.2%} inside {name}")
            if share < 0.99:
                fail(f"{a['name']} is not inside {name}")
            for island, b, lon, lat in islands():
                if b is a and not boundary.contains(Point(lon, lat)):
                    fail(f"{island} is not inside {name}")
        zone = [p for p, _ in communes if p["full_name"] == a["zone"]]
        if zone and zone[0]["province"] != a["province"]:
            fail(f"{a['zone']} is in {zone[0]['province']}")
    if len(points) != len(islands()):
        fail(f"{len(points)} islands instead of {len(islands())}")

    # The OSM file: the places of build/extra-places.tsv, every island named, nothing in a foreign script left in the areas.
    both = [area for _, area in areas()]
    expected = {name for name, *_ in islands()} | {a["name"] for a, _ in areas()}
    extra = 0
    for o in osmium.FileProcessor(os.path.join(directory, "vietnam.osm.pbf"), osmium.osm.NODE):
        if not len(o.tags):
            continue
        extra += o.id >= FIRST_ID and o.id < FIRST_ID + 1_000_000
        point = Point(o.location.lon, o.location.lat)
        if not any(area.contains(point) for area in both):
            continue
        expected.discard(o.tags.get("name"))
        foreign = [t.v for t in o.tags if FOREIGN_SCRIPT.search(t.v)]
        if foreign:
            fail(f"node {o.id}: {foreign}")
    print(f"{extra} places that OSM lacks")
    if extra < 15000:
        fail("the places of build/extra-places.tsv are missing")
    if expected:
        fail(f"names missing from vietnam.osm.pbf: {sorted(expected)}")

    print(f"\n{len(failures)} CHECKS FAILED" if failures else "\nALL CHECKS PASSED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
