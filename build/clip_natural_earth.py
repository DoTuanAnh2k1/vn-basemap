#!/usr/bin/env python3
"""Vietnam-only map: clip Natural Earth, which Planetiler uses at low zoom, to the outline.

Boundaries, rivers, lakes and urban areas are clipped. Every other file (ocean, country attributes...)
is copied as is.

    python clip_natural_earth.py vietnam.geojson <natural_earth dir> <output dir>
"""
import io
import json
import os
import shutil
import sys
import zipfile

import shapefile
from shapely.geometry import mapping, shape
from shapely.validation import make_valid

CLIPPED = ("boundary_lines_land", "provinces_lines", "rivers_lake_centerlines", "lakes", "urban_areas")
# Natural Earth borders are simplified and can be this far (degrees) from the real ones.
TOLERANCE = 0.25


def same_dimension(g, dim):
    """Drop the points and lines an intersection may leave behind."""
    if g.geom_type == "GeometryCollection":
        parts = [x for x in g.geoms if not x.is_empty and dimension(x) == dim]
        return parts
    return [g] if not g.is_empty and dimension(g) == dim else []


def dimension(g):
    return 2 if "Polygon" in g.geom_type else 1 if "Line" in g.geom_type else 0


def clip(src, dst, area):
    with zipfile.ZipFile(src) as z:
        files = {os.path.splitext(n)[1].lower(): n for n in z.namelist()}
        stem = os.path.splitext(files[".shp"])[0]
        parts = {k: io.BytesIO(z.read(files["." + k])) for k in ("shp", "shx", "dbf")}
        prj = z.read(files[".prj"])
    out = {k: io.BytesIO() for k in ("shp", "shx", "dbf")}
    reader = shapefile.Reader(**parts, encoding="utf-8", encodingErrors="replace")
    polygons = reader.shapeType in (shapefile.POLYGON, shapefile.POLYGONZ, shapefile.POLYGONM)
    kept = 0
    writer = shapefile.Writer(**out, shapeType=shapefile.POLYGON if polygons else shapefile.POLYLINE, encoding="utf-8")
    writer.fields = [f for f in reader.fields if f[0] != "DeletionFlag"]
    minx, miny, maxx, maxy = area.bounds
    for i in range(len(reader)):
        s = reader.shape(i)
        if not s.points:
            continue
        x0, y0, x1, y1 = s.bbox
        if x1 < minx or x0 > maxx or y1 < miny or y0 > maxy:
            continue
        g = shape(s.__geo_interface__)
        if polygons:
            g = make_valid(g)
        for part in same_dimension(g.intersection(area), 2 if polygons else 1):
            writer.shape(mapping(part))
            writer.record(*reader.record(i))
            kept += 1
    writer.close()
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for k, b in out.items():
            z.writestr(f"{stem}.{k}", b.getvalue())
        z.writestr(f"{stem}.prj", prj)
        z.writestr(f"{stem}.cpg", "UTF-8")
    return len(reader), kept


def main(area_path, src_dir, dst_dir):
    with open(area_path, encoding="utf-8") as f:
        area = shape(json.load(f)["features"][0]["geometry"]).buffer(TOLERANCE)
    shutil.rmtree(dst_dir, ignore_errors=True)
    os.makedirs(dst_dir)
    for name in sorted(os.listdir(src_dir)):
        src, dst = os.path.join(src_dir, name), os.path.join(dst_dir, name)
        if name.endswith(".zip") and name[:-4].endswith(CLIPPED):
            total, kept = clip(src, dst, area)
            print(f"{name}: {total} -> {kept}")
        else:
            shutil.copyfile(src, dst)


if __name__ == "__main__":
    main(*sys.argv[1:4])
