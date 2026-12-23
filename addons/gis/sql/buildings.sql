-- Tables and tiles of the buildings loaded by buildings.py. Run at each start of it, so it must stay repeatable.
CREATE TABLE IF NOT EXISTS vn.google_buildings (confidence real, area_m2 real, geom geometry(Geometry, 4326));
COMMENT ON TABLE vn.google_buildings IS 'Google Open Buildings v3. Detected by a machine in satellite images, confidence from 0.65 to 1';
CREATE TABLE IF NOT EXISTS vn.google_buildings_loaded (cell text, province text, PRIMARY KEY (cell, province));

-- Millions of polygons: not published as a table, which would put all of them into one tile of a low zoom.
REVOKE ALL ON vn.google_buildings, vn.google_buildings_loaded FROM reader;

CREATE OR REPLACE FUNCTION vn.buildings(z integer, x integer, y integer) RETURNS bytea
LANGUAGE sql STABLE PARALLEL SAFE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT CASE WHEN z BETWEEN 15 AND 22 THEN (
        SELECT ST_AsMVT(t, 'buildings', 4096, 'geom') FROM (
            SELECT ST_AsMVTGeom(ST_Transform(b.geom, 3857), ST_TileEnvelope(z, x, y), 4096, 64) AS geom,
                   round(b.confidence::numeric, 2)::real AS confidence, round(b.area_m2)::integer AS area_m2
            FROM vn.google_buildings b
            WHERE b.geom && ST_Transform(ST_TileEnvelope(z, x, y, margin => 64.0 / 4096), 4326)) t
        WHERE t.geom IS NOT NULL) END
$$;
COMMENT ON FUNCTION vn.buildings IS '{"description": "Building footprints", "minzoom": 15, "maxzoom": 16, "vector_layers": [{"id": "buildings", "fields": {"confidence": "real", "area_m2": "integer"}}], "attribution": "<a href=\"https://sites.research.google/gr/open-buildings/\">Google Open Buildings</a>"}';
