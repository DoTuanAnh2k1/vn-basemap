#!/usr/bin/env python3
"""Load building footprints into PostGIS. Runs in the `buildings` service of addons/gis/compose.yml.

    python buildings.py "Đà Nẵng" Huế     those provinces
    python buildings.py all               every province
    python buildings.py 3199              one file, by its S2 cell in buildings.tsv

Source: Google Open Buildings v3, https://sites.research.google/gr/open-buildings/, CC BY 4.0 or ODbL 1.0.
The files are Google's own, one per S2 cell, listed with their generation and checksum in buildings.tsv.
Copies cut by country are of no use here: their outlines may leave Hoang Sa and Truong Sa out of Vietnam. What
is kept is decided by the provinces of addons/data.

Can be interrupted: the download resumes, and a file is loaded whole or not at all.
"""
import csv
import gzip
import itertools
import json
import os
import subprocess
import sys

import numpy as np
import shapely

from fetch import fetch

URL = "https://storage.googleapis.com/open-buildings-data/v3/polygons_s2_level_6_gzip_no_header/{}_buildings.csv.gz?generation={}"
HERE = os.path.dirname(os.path.abspath(__file__))
BATCH = 100_000
PSQL = ["psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1"]


def cells(path=os.path.join(HERE, "buildings.tsv")):
    """[(cell, outline, size, generation, md5)]"""
    with open(path, encoding="utf-8") as f:
        rows = [line.rstrip("\n").split("\t") for line in f if not line.startswith("#")]
    # The sides of a cell are not quite straight in longitude and latitude.
    return [(cell, shapely.from_wkt(outline).buffer(0.01), int(size), generation, md5) for cell, size, generation, md5, outline in rows]


def choose(names, path):
    """{full name: outline} of the provinces asked for."""
    with open(path, encoding="utf-8") as f:
        provinces = [(p["properties"], shapely.from_geojson(json.dumps(p["geometry"]))) for p in json.load(f)["features"]]
    unknown = [n for n in names if n != "all" and not any(n in (p["name"], p["full_name"]) for p, _ in provinces)]
    if unknown or not names:
        raise SystemExit((f"ERROR: no province named {', '.join(unknown)}\n" if unknown else "")
                         + f"Usage: buildings all | <province>...\nProvinces: {', '.join(p['name'] for p, _ in provinces)}")
    return {p["full_name"]: g for p, g in provinces if "all" in names or p["name"] in names or p["full_name"] in names}


def inside(outlines, x, y):
    """Which points are in one of the outlines."""
    found = np.zeros(len(x), bool)
    for g in outlines:
        west, south, east, north = g.bounds
        near = np.flatnonzero(~found & (x >= west) & (x <= east) & (y >= south) & (y <= north))
        found[near] = shapely.contains_xy(g, x[near], y[near])
    return found


def rows(path, outlines):
    """Lines for COPY: confidence, square metres, polygon of the buildings whose centre is in one of the outlines."""
    for g in outlines:
        shapely.prepare(g)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        # latitude, longitude, area_in_meters, confidence, geometry, full_plus_code
        reader = csv.reader(f)
        while batch := list(itertools.islice(reader, BATCH)):
            x, y = (np.array([float(r[i]) for r in batch]) for i in (1, 0))
            for i in np.flatnonzero(inside(outlines, x, y)):
                r = batch[i]
                yield f"{r[3]}\t{r[2]}\tSRID=4326;{r[4]}\n"


def load(cell, path, outlines):
    """Number of buildings loaded. BEGIN and COMMIT are written out: when this program dies, psql only sees its input
    end, and must not keep half a file."""
    count = 0
    with subprocess.Popen(PSQL, stdin=subprocess.PIPE, encoding="utf-8") as psql:
        try:
            psql.stdin.write("BEGIN;\nCOPY vn.google_buildings (confidence, area_m2, geom) FROM stdin;\n")
            for count, line in enumerate(rows(path, outlines.values()), 1):
                psql.stdin.write(line)
            psql.stdin.write("\\.\n")
            for name in outlines:
                psql.stdin.write(f"INSERT INTO vn.google_buildings_loaded VALUES ('{cell}', '{name}');\n")
            psql.stdin.write("COMMIT;\n")
            psql.stdin.close()
        except BaseException:
            psql.kill()
            raise
    if psql.returncode:
        raise SystemExit("ERROR: loading failed, see above. Start again to go on")
    return count


def main(names, downloads="/downloads", provinces="/data/provinces.geojson", sql="/sql/buildings.sql"):
    only = {c[0] for c in cells()} & set(names)
    wanted = choose(["all"] if only and only == set(names) else names, provinces)
    done = subprocess.run([*PSQL, "-f", sql, "-c", "SELECT cell || ' ' || province FROM vn.google_buildings_loaded"],
                          check=True, stdout=subprocess.PIPE, encoding="utf-8").stdout.splitlines()
    todo = []
    for cell, outline, size, generation, md5 in cells():
        here = {name: g for name, g in wanted.items() if g.intersects(outline) and f"{cell} {name}" not in done}
        if here and (not only or cell in only):
            todo.append((cell, here, size, generation, md5))
    print(f"{len(todo)} files to download, {sum(t[2] for t in todo) / 1e6:,.0f} MB", flush=True)
    if todo:
        subprocess.run([*PSQL, "-c", "DROP INDEX IF EXISTS vn.google_buildings_geom"], check=True)
    for i, (cell, here, size, generation, md5) in enumerate(todo, 1):
        path = os.path.join(downloads, f"{cell}_buildings.csv.gz")
        fetch(URL.format(cell, generation), path, size, "md5", md5)
        print(f"File {i} of {len(todo)}: {load(cell, path, here)} buildings", flush=True)
        os.remove(path)
    print("Building the index", flush=True)
    subprocess.run([*PSQL, "-c", "CREATE INDEX IF NOT EXISTS google_buildings_geom ON vn.google_buildings USING gist (geom)",
                    "-c", "ANALYZE vn.google_buildings"], check=True)
    if "Thành phố Đà Nẵng" in wanted and not only:
        print("Google has no file for Hoang Sa: that is missing data, not a place without buildings")
    print("Buildings loaded. Restart the service to publish them: restart tiles")


if __name__ == "__main__":
    main(sys.argv[1:])
