-- Functions published by pg_featureserv under /functions/<name>/items.json?<parameter>=<value>

CREATE OR REPLACE FUNCTION postgisftw.locate(lon double precision DEFAULT 111.92, lat double precision DEFAULT 8.645)
RETURNS TABLE (commune text, commune_type text, province text, country text, geom geometry)
LANGUAGE sql STABLE PARALLEL SAFE AS $$
    WITH p AS (SELECT ST_SetSRID(ST_MakePoint(lon, lat), 4326) AS g)
    SELECT c.full_name::text, c.type::text, v.full_name::text, n.name::text, p.g
    FROM p
    JOIN vn.country n ON ST_Intersects(n.geom, p.g)
    LEFT JOIN vn.provinces v ON ST_Intersects(v.geom, p.g)
    LEFT JOIN vn.communes c ON ST_Intersects(c.geom, p.g)
    LIMIT 1
$$;
COMMENT ON FUNCTION postgisftw.locate IS 'Commune, province and country at a coordinate';

CREATE OR REPLACE FUNCTION postgisftw.nearby(
    lon double precision DEFAULT 105.8525, lat double precision DEFAULT 21.0288,
    radius double precision DEFAULT 500, tag text DEFAULT 'amenity', value text DEFAULT '')
RETURNS TABLE (osm_id text, name text, kind text, distance double precision, geom geometry)
LANGUAGE sql STABLE PARALLEL SAFE AS $$
    WITH p AS (SELECT ST_SetSRID(ST_MakePoint(lon, lat), 4326) AS g, least(radius, 20000) AS r)
    SELECT o.osm_id::text, o.name::text, t.tags -> tag,
           round(ST_Distance(o.geom::geography, p.g::geography)::numeric, 1)::double precision, o.geom
    FROM p
    -- The box uses the spatial index. A degree of longitude is over 100 km everywhere in Vietnam.
    JOIN osm.points o ON o.geom && ST_Expand(p.g, p.r / 100000)
    -- GDAL keeps these tags in columns of their own and the others in other_tags.
    CROSS JOIN LATERAL (SELECT coalesce(o.other_tags, '') || hstore(
        ARRAY['place', 'highway', 'barrier', 'man_made', 'ref'],
        ARRAY[o.place, o.highway, o.barrier, o.man_made, o.ref]::text[]) AS tags) t
    WHERE ST_DWithin(o.geom::geography, p.g::geography, p.r)
      AND t.tags -> tag IS NOT NULL AND (value = '' OR t.tags -> tag = value)
    ORDER BY 4, 1
$$;
COMMENT ON FUNCTION postgisftw.nearby IS 'OpenStreetMap points with a tag, within a radius in metres (at most 20 km)';
