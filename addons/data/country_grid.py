#!/usr/bin/env python3
"""Replace the country table that Nominatim ships with.

Nominatim uses `country_osm_grid` for places outside every country boundary it has imported. The table it
ships assigns Hoang Sa and part of Truong Sa to other countries. The data imported here is Vietnam only, so
this one has a single country: Vietnam, over the whole outline of the map.

    python country_grid.py vietnam.geojson country_osm_grid.sql.gz
"""
import gzip
import json
import sys

from shapely import wkb
from shapely.geometry import shape

SQL = """CREATE TABLE public.country_osm_grid (
    country_code character varying(2),
    area double precision,
    geometry public.geometry
);
INSERT INTO public.country_osm_grid (country_code, area, geometry)
SELECT 'vn', {area}, public.ST_Subdivide('{wkb}'::public.geometry, 128);
CREATE INDEX idx_country_osm_grid_geometry ON public.country_osm_grid USING gist(geometry);
"""


def main(src, dst):
    with open(src, encoding="utf-8") as f:
        area = shape(json.load(f)["features"][0]["geometry"])
    with gzip.open(dst, "wt", encoding="utf-8") as f:
        # Not wkb_hex: it leaves the SRID out, and PostGIS refuses to compare the table with any place.
        f.write(SQL.format(area=area.area, wkb=wkb.dumps(area, hex=True, srid=4326)))


if __name__ == "__main__":
    main(*sys.argv[1:3])
