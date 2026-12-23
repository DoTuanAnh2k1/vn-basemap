#!/usr/bin/env python3
"""Load the population grid into PostGIS. Runs in the `population` service of addons/gis/compose.yml.

    python population.py                       the pinned WorldPop raster, downloaded once
    python population.py <file.tif> <year>     another raster of people per cell, from addons/gis/import/

Source: WorldPop R2025A v1, https://hub.worldpop.org/geodata/summary?id=75407, CC BY 4.0.
The raster ends at 109.47 E: it has nothing in Hoang Sa and Truong Sa. sql/population.sql turns that into
"no data", never into zero.

Cells are kept in blocks of 16 by 16 with their total, so that a sum only opens the blocks cut by the edge.
Can be interrupted: the download resumes, and the database changes in one step at the end.
"""
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

from fetch import fetch

YEAR = 2025  # the estimate is for 1 January
SOURCE = ("https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2025/VNM/v1/100m/constrained/"
          "vnm_pop_2025_CN_100m_R2025A_v1.tif")
SIZE, SHA256 = 75_215_955, "21f403884d5a2d3a0961f75ef66dea51c43fcc9e2e99d4e43cbcceafd6774540"
SIDE = 16  # cells, also in sql/population.sql
STRIP = 64 * SIDE  # rows read at a time

TABLES = """DROP TABLE IF EXISTS vn.population_source, vn.population_blocks CASCADE;
CREATE TABLE vn.population_source (name text, year integer, west float8, north float8, cell float8, columns integer, rows integer);
CREATE TABLE vn.population_blocks (y integer, x integer, people float8, cells smallint[], counts real[], PRIMARY KEY (y, x));
COMMENT ON TABLE vn.population_blocks IS 'People per cell. Cell n of a block is in row n / 16 from the north, column n % 16';
"""


def describe(path):
    """(west, north, cell, columns, rows) of a raster."""
    info = json.loads(subprocess.check_output(["gdalinfo", "-json", path]))
    west, dx, skew, north, skew2, dy = info["geoTransform"]
    corner = info.get("wgs84Extent", {}).get("coordinates", [[(999, 999)]])[0][0]
    if skew or skew2 or abs(dx + dy) > dx * 1e-6 or abs(corner[0] - west) + abs(corner[1] - north) > dx:
        raise SystemExit("ERROR: the raster must be in WGS 84 (EPSG:4326), north up, with square cells")
    return (west, north, dx, *info["size"])


def strips(path, columns, rows):
    """(first row, cells) from north to south."""
    with tempfile.TemporaryDirectory() as directory:
        raw = os.path.join(directory, "strip")
        for first in range(0, rows, STRIP):
            height = min(STRIP, rows - first)
            subprocess.run(["gdal_translate", "-q", "-of", "ENVI", "-ot", "Float32", "-srcwin",
                            "0", str(first), str(columns), str(height), path, raw], check=True)
            yield first, np.fromfile(raw, np.float32).reshape(height, columns)


def blocks(values, first):
    """(y, x, cell numbers, people) of every block with people. Cells without data are negative or not a number."""
    row, column = np.nonzero(values > 0)
    people, row = values[row, column], row + first
    order = np.lexsort((column, row, column // SIDE, row // SIDE))
    people, row, column = people[order], row[order], column[order]
    y, x, number = row // SIDE, column // SIDE, row % SIDE * SIDE + column % SIDE
    ends = [*(np.flatnonzero((np.diff(y) != 0) | (np.diff(x) != 0)) + 1).tolist(), len(y)] if len(y) else []
    for i, j in zip([0, *ends], ends):
        yield int(y[i]), int(x[i]), number[i:j].tolist(), people[i:j].tolist()


def write(f, path, name, year):
    """SQL for psql: the tables with everything in them."""
    west, north, cell, columns, rows = describe(path)
    f.write(TABLES)
    f.write(f"INSERT INTO vn.population_source VALUES ('{name}', {year}, {west!r}, {north!r}, {cell!r}, {columns}, {rows});\n")
    f.write("COPY vn.population_blocks FROM stdin;\n")
    total = count = 0
    for first, values in strips(path, columns, rows):
        for y, x, numbers, people in blocks(values, first):
            people = [round(p, 4) for p in people]
            f.write(f"{y}\t{x}\t{sum(people)!r}\t{{{','.join(map(str, numbers))}}}\t{{{','.join(map(str, people))}}}\n")
            total, count = total + sum(people), count + len(people)
    f.write("\\.\nANALYZE vn.population_blocks;\n")
    print(f"{count} cells with {total:.0f} people", flush=True)


def main(args, downloads="/downloads", own="/import", sql="/sql/population.sql"):
    if args:
        if len(args) != 2 or not args[1].isdecimal():
            raise SystemExit("Usage: population [<file.tif in addons/gis/import> <year>]")
        path, name, year = os.path.join(own, args[0]), "own raster", int(args[1])
    else:
        path, name, year = os.path.join(downloads, os.path.basename(SOURCE)), "WorldPop R2025A v1", YEAR
        fetch(SOURCE, path, SIZE, "sha256", SHA256)
    with tempfile.NamedTemporaryFile("w", suffix=".sql") as f:
        write(f, path, name, year)
        f.flush()
        print("Loading, and adding up every commune and province. This takes a few minutes", flush=True)
        subprocess.run(["psql", "-X", "-q", "-1", "-v", "ON_ERROR_STOP=1", "-f", f.name, "-f", sql], check=True)
    if not args:
        os.remove(path)
    print("Population loaded. Restart the services to publish it: restart features tiles")


if __name__ == "__main__":
    main(sys.argv[1:])
