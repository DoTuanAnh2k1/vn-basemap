#!/bin/bash
# Runs once, when the database is created.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -v password="$GIS_READER_PASSWORD" -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<'SQL'
CREATE EXTENSION postgis;
CREATE EXTENSION hstore;
CREATE SCHEMA vn;             -- administrative layers and islands
CREATE SCHEMA osm;            -- OpenStreetMap: points, lines, multipolygons
CREATE SCHEMA postgisftw;     -- functions published by pg_featureserv
CREATE ROLE reader LOGIN PASSWORD :'password';
GRANT USAGE ON SCHEMA public, vn, osm, postgisftw TO reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public, vn, osm GRANT SELECT ON TABLES TO reader;
SQL
