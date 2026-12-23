-- Totals and functions on top of vn.population_blocks. Run by population.py, and again by load.sh when the
-- boundaries have changed.

-- Blocks inside the area count with their total. In the others each cell counts with the share of its surface
-- that is inside, as if people lived evenly over the cell. Areas side by side therefore never count anyone twice.
-- OFFSET 0 keeps PostgreSQL from computing the same intersection again for every cell.
CREATE OR REPLACE FUNCTION vn.people_in(area geometry) RETURNS double precision
LANGUAGE sql STABLE PARALLEL SAFE SET jit = off AS $$
    SELECT coalesce(sum(CASE WHEN ST_Covers(area, b.box) THEN b.people ELSE (
        SELECT sum(c.people * CASE WHEN ST_Covers(p.part, c.box) THEN 1
                                   ELSE ST_Area(ST_Intersection(p.part, c.box)) / b.cell ^ 2 END)
        FROM (SELECT ST_CollectionExtract(ST_Intersection(area, b.box), 3) AS part OFFSET 0) p
        JOIN LATERAL (
            SELECT u.people, ST_MakeEnvelope(b.west + n % 16 * b.cell, b.north - (n / 16 + 1) * b.cell,
                                             b.west + (n % 16 + 1) * b.cell, b.north - n / 16 * b.cell, 4326) AS box
            FROM unnest(b.cells, b.counts) AS u (n, people) OFFSET 0) c ON ST_Intersects(p.part, c.box)) END), 0)
    FROM (
        SELECT b.people, b.cells, b.counts, s.cell, s.west + b.x * s.side AS west, s.north - b.y * s.side AS north,
               ST_MakeEnvelope(s.west + b.x * s.side, s.north - (b.y + 1) * s.side,
                               s.west + (b.x + 1) * s.side, s.north - b.y * s.side, 4326) AS box
        FROM (SELECT west, north, cell, cell * 16 AS side FROM vn.population_source) s
        JOIN vn.population_blocks b
          ON b.y BETWEEN floor((s.north - ST_YMax(area)) / s.side)::integer AND floor((s.north - ST_YMin(area)) / s.side)::integer
         AND b.x BETWEEN floor((ST_XMin(area) - s.west) / s.side)::integer AND floor((ST_XMax(area) - s.west) / s.side)::integer
        OFFSET 0) b
    WHERE ST_Intersects(area, b.box)
$$;

-- A commune with next to nobody has no data: Hoang Sa and Truong Sa lie outside the raster, which also leaves
-- Tho Chau with a single inhabited cell. The smallest commune with data has over 300 people.
DROP TABLE IF EXISTS vn.population_totals, vn.population_coverage CASCADE;
CREATE TABLE vn.population_totals AS
    SELECT 'communes' AS layer, gid, CASE WHEN people >= 100 THEN people END AS people
    FROM (SELECT gid, vn.people_in(geom) AS people FROM vn.communes OFFSET 0) c;
INSERT INTO vn.population_totals SELECT 'provinces', gid, vn.people_in(geom) FROM vn.provinces;

CREATE TABLE vn.population_coverage AS
    SELECT ST_Subdivide(ST_CollectionExtract(ST_Difference(
        ST_Intersection(n.geom, ST_MakeEnvelope(s.west, s.north - s.rows * s.cell, s.west + s.columns * s.cell, s.north, 4326)),
        coalesce(g.geom, 'SRID=4326;POLYGON EMPTY'::geometry)), 3), 128)::geometry(Geometry, 4326) AS geom
    FROM vn.country n, vn.population_source s,
        (SELECT ST_Union(c.geom) AS geom FROM vn.communes c JOIN vn.population_totals t USING (gid)
         WHERE t.layer = 'communes' AND t.people IS NULL) g;
CREATE INDEX ON vn.population_coverage USING gist (geom);
COMMENT ON TABLE vn.population_coverage IS 'Where vn.population_blocks has data. Nothing is known about the rest of Vietnam';

CREATE VIEW vn.communes_population AS
    SELECT c.gid, c.name, c.full_name, c.type, c.province, round(t.people)::integer AS people, s.year,
        CASE WHEN t.people IS NULL THEN 'Không có dữ liệu, không có nghĩa là không có người ở' END AS note, c.geom
    FROM vn.communes c JOIN vn.population_totals t ON t.layer = 'communes' AND t.gid = c.gid, vn.population_source s;
COMMENT ON VIEW vn.communes_population IS 'Estimated population of the communes';
CREATE VIEW vn.provinces_population AS
    SELECT p.gid, p.name, p.full_name, p.type, round(t.people)::integer AS people, s.year,
        (SELECT 'Chưa gồm ' || string_agg(c.full_name, ', ') || ': không có dữ liệu'
         FROM vn.communes_population c WHERE c.people IS NULL AND c.province = p.full_name) AS note, p.geom
    FROM vn.provinces p JOIN vn.population_totals t ON t.layer = 'provinces' AND t.gid = p.gid, vn.population_source s;
COMMENT ON VIEW vn.provinces_population IS 'Estimated population of the provinces';

CREATE OR REPLACE FUNCTION postgisftw.population(
    lon double precision DEFAULT 105.8525, lat double precision DEFAULT 21.0288,
    radius double precision DEFAULT 1000, area text DEFAULT '')
RETURNS TABLE (people integer, year integer, area_km2 double precision, no_data double precision, note text, geom geometry)
LANGUAGE sql STABLE PARALLEL SAFE SET jit = off AS $$
    WITH q AS MATERIALIZED (
        SELECT CASE WHEN area = ''
            THEN ST_Buffer(ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography, least(greatest(radius, 1), 50000), 16)::geometry
            ELSE ST_CollectionExtract(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(area), 4326)), 3) END AS g
    ), found AS MATERIALIZED (
        -- `missing`: share of the area without data. All of it when there is no area.
        SELECT g, coalesce(1 - (SELECT coalesce(sum(ST_Area(ST_Intersection(c.geom, g))), 0)
                                FROM vn.population_coverage c WHERE ST_Intersects(c.geom, g)) / nullif(ST_Area(g), 0), 1) AS missing,
            (SELECT ' (' || string_agg(concat_ws(', ', c.full_name, c.province, 'Việt Nam'), '; ' ORDER BY c.full_name) || ')'
             FROM vn.communes_population c WHERE c.people IS NULL AND ST_Intersects(c.geom, g)) AS places
        FROM q
    ), counted AS MATERIALIZED (
        SELECT *, CASE WHEN missing < 0.999 THEN vn.people_in(g) END AS total FROM found
    ), known AS (
        -- Next to nobody around a commune without data only tells that the sea around it is empty.
        SELECT *, CASE WHEN places IS NULL OR total >= 100 THEN total END AS people FROM counted)
    SELECT round(k.people)::integer, s.year,
        round((ST_Area(g::geography) / 1e6)::numeric, 2)::double precision, round(greatest(missing, 0)::numeric, 3)::double precision,
        CASE WHEN k.people IS NULL THEN 'Không có dữ liệu dân số cho vùng này' || coalesce(places, '') || ', không có nghĩa là không có người ở'
             WHEN missing >= 0.01 OR places IS NOT NULL THEN 'Chưa gồm phần không có dữ liệu' || coalesce(places, '') END,
        ST_PointOnSurface(g)
    FROM known k, vn.population_source s
$$;
COMMENT ON FUNCTION postgisftw.population IS
    'Estimated number of people within a radius in metres (at most 50 km), or in a GeoJSON polygon given as area. people is null without data';
