-- VN-2000 in PostGIS. Loaded at every start by load.sh, so it must stay repeatable.

-- PostGIS (3.7.0 checked) has 4756, 3405, 3406 and 5896 to 5899 with the right parameters, but not the
-- zones of the provinces. The definitions are those of EPSG, with the 7 parameters of Decision
-- 05/2007/QD-BTNMT. towgs84 wants the rotations with the opposite sign, see addons/demo/www/vn2000.mjs.
INSERT INTO spatial_ref_sys (srid, auth_name, auth_srid, srtext, proj4text)
SELECT code, 'EPSG', code,
    format('PROJCS["VN-2000 / TM-3 %s",GEOGCS["VN-2000",DATUM["Vietnam_2000",'
        'SPHEROID["WGS 84",6378137,298.257223563,AUTHORITY["EPSG","7030"]],'
        'TOWGS84[-191.90441429,-39.30318279,-111.45032835,0.00928836,-0.01975479,0.00427372,0.252906278],'
        'AUTHORITY["EPSG","6756"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],'
        'UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","4756"]],'
        'PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",0],PARAMETER["central_meridian",%s],'
        'PARAMETER["scale_factor",0.9999],PARAMETER["false_easting",500000],PARAMETER["false_northing",0],'
        'UNIT["metre",1,AUTHORITY["EPSG","9001"]],AXIS["Easting",EAST],AXIS["Northing",NORTH],'
        'AUTHORITY["EPSG","%s"]]', name, meridian, code),
    format('+proj=tmerc +lat_0=0 +lon_0=%s +k=0.9999 +x_0=500000 +y_0=0 +ellps=WGS84 '
        '+towgs84=-191.90441429,-39.30318279,-111.45032835,0.00928836,-0.01975479,0.00427372,0.252906278 '
        '+units=m +no_defs', meridian)
FROM (VALUES
    (9205, '103-00', 103), (9206, '104-00', 104), (9207, '104-30', 104.5), (9208, '104-45', 104.75),
    (9209, '105-30', 105.5), (9210, '105-45', 105.75), (9211, '106-00', 106), (9212, '106-15', 106.25),
    (9213, '106-30', 106.5), (9214, '107-00', 107), (9215, '107-15', 107.25), (9216, '107-30', 107.5),
    (9217, '108-15', 108.25), (9218, '108-30', 108.5)) AS zones (code, name, meridian)
ON CONFLICT (srid) DO NOTHING;

-- ST_Transform by SRID lets PROJ choose the parameters, and around the Mekong delta and Ho Chi Minh City
-- it prefers EPSG:5194, made for an oil block and 0.8 m away from the Decision. The definition is
-- written out here to always use the Decision.
CREATE OR REPLACE FUNCTION postgisftw.from_vn2000(
    x double precision DEFAULT 957952.94, y double precision DEFAULT 903962.41,
    meridian double precision DEFAULT 108.25, zone integer DEFAULT 3)
RETURNS TABLE (lon double precision, lat double precision, geom geometry)
LANGUAGE sql STABLE PARALLEL SAFE AS $$
    SELECT ST_X(p.g), ST_Y(p.g), p.g
    FROM (SELECT ST_Transform(ST_MakePoint(y, x), format(
        '+proj=tmerc +lat_0=0 +lon_0=%s +k=%s +x_0=500000 +y_0=0 +ellps=WGS84 '
        '+towgs84=-191.90441429,-39.30318279,-111.45032835,0.00928836,-0.01975479,0.00427372,0.252906278 '
        '+units=m +no_defs', meridian, CASE zone WHEN 6 THEN 0.9996 ELSE 0.9999 END), 4326) AS g) p
$$;
COMMENT ON FUNCTION postgisftw.from_vn2000 IS
    'WGS 84 position of a VN-2000 coordinate: x north, y east, central meridian in degrees, zone 3 or 6. For reference only';
