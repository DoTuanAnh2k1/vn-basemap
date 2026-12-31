CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TABLE revisions (
    name text NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    note text NOT NULL DEFAULT '',
    count integer NOT NULL CHECK (count >= 0),
    stats jsonb NOT NULL,
    metadata jsonb NOT NULL DEFAULT '{}',
    PRIMARY KEY (name, version)
);
CREATE TABLE road_features (
    name text NOT NULL,
    version integer NOT NULL,
    ordinal integer NOT NULL,
    feature jsonb NOT NULL,
    geom geometry(Geometry,4326),
    PRIMARY KEY (name, version, ordinal),
    FOREIGN KEY (name, version) REFERENCES revisions(name, version)
);
CREATE INDEX road_features_geom ON road_features USING gist(geom);
