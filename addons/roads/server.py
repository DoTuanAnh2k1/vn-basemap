"""Local PostGIS review API."""
import json
import math
import re
from collections import Counter
from contextlib import closing
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

WWW = Path(__file__).resolve().with_name("www")
DATASET = re.compile(r"/api/datasets/([A-Za-z0-9_-]{1,64})(?:/(history|versions/([1-9][0-9]{0,8})))?")
FIELDS = "name, version, updated_at::text, note, count, stats"


class Problem(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def point(p):
    return (isinstance(p, list) and len(p) in (2, 3)
            and all(type(v) in (float, int) and math.isfinite(v) for v in p)
            and abs(p[0]) <= 180 and abs(p[1]) <= 90)


def validate(body):
    if not isinstance(body, dict) or type(body.get("version")) is not int or not 0 <= body["version"] < 999999999:
        raise Problem(400, "Expected a nonnegative integer version.")
    note = body.get("note", "")
    if not isinstance(note, str) or len(note) > 1000:
        raise Problem(400, "Note must be at most 1000 characters.")
    data = body.get("data")
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
        raise Problem(400, "Expected a GeoJSON FeatureCollection.")
    keys = ("code", "kind", "review", "category")
    stats = {"by_" + k: Counter() for k in keys}
    stats["regressions"] = 0
    for i, f in enumerate(data["features"], 1):
        if not isinstance(f, dict) or f.get("type") != "Feature" or "geometry" not in f:
            raise Problem(400, f"Invalid feature {i}.")
        g = f["geometry"]
        if g is not None:
            coords = g.get("coordinates") if isinstance(g, dict) else None
            if not (isinstance(g, dict) and "crs" not in g and
                    ((g.get("type") == "Point" and point(coords)) or
                     (g.get("type") == "LineString" and isinstance(coords, list) and len(coords) >= 2
                      and all(point(c) and len(c) == len(coords[0]) for c in coords)))):
                raise Problem(400, f"Invalid WGS84 Point or LineString at feature {i}.")
        p = f.get("properties")
        if p is not None and not isinstance(p, dict):
            raise Problem(400, f"Invalid properties at feature {i}.")
        p = p or {}
        stats["regressions"] += p.get("regression") is True
        for k in keys:
            value = p.get(k, "open" if k == "review" else None)
            if isinstance(value, str) and value:
                stats["by_" + k][value] += 1
    return stats


def save(cur, name, body):
    stats = validate(body)
    data, version = body["data"], body["version"]
    meta = {k: v for k, v in data.items() if k not in ("name", "version", "features")}
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (name,))
    cur.execute("SELECT coalesce(max(version),0) AS current_version FROM revisions WHERE name=%s", (name,))
    if cur.fetchone()["current_version"] != version:
        raise Problem(409, "Version changed. Reload before editing.")
    cur.execute(f"""INSERT INTO revisions (name,version,note,count,stats,metadata)
                    VALUES (%s,%s,%s,%s,%s,%s) RETURNING {FIELDS}""",
                (name, version + 1, body.get("note", ""), len(data["features"]), json.dumps(stats), json.dumps(meta)))
    result = cur.fetchone()
    cur.execute("""INSERT INTO road_features (name,version,ordinal,feature,geom)
                   SELECT %s,%s,i,f,CASE WHEN f->>'geometry' IS NOT NULL
                     THEN ST_Force2D(ST_GeomFromGeoJSON(f->'geometry')) END
                   FROM jsonb_array_elements(%s::jsonb) WITH ORDINALITY AS items(f,i)""",
                (name, version + 1, json.dumps(data["features"])))
    return result


def read(cur, path):
    if path == "/api/datasets":
        cur.execute(f"SELECT DISTINCT ON (name) {FIELDS} FROM revisions ORDER BY name,version DESC")
        return {"datasets": cur.fetchall()}
    match = DATASET.fullmatch(path)
    if not match:
        raise Problem(404, "Unknown endpoint.")
    name, action, version = match.groups()
    if action == "history":
        cur.execute(f"SELECT {FIELDS} FROM revisions WHERE name=%s ORDER BY version DESC", (name,))
        rows = cur.fetchall()
        if rows:
            return {"versions": rows}
    else:
        cur.execute("""SELECT version,metadata FROM revisions WHERE name=%s
                       AND (%s::integer IS NULL OR version=%s) ORDER BY version DESC LIMIT 1""", (name, version, version))
        row = cur.fetchone()
        if row:
            cur.execute("""SELECT feature FROM road_features WHERE name=%s AND version=%s ORDER BY ordinal""",
                        (name, row["version"]))
            return dict(row["metadata"], name=name, version=row["version"], features=[r["feature"] for r in cur])
    raise Problem(404, "Unknown dataset or version.")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WWW), **kwargs)

    def do_GET(self):
        if self.path.startswith("/api/"):
            self.api()
        else:
            super().do_GET()

    def do_PUT(self):
        self.api()

    def body(self):
        if self.headers.get_content_type() != "application/json":
            raise Problem(415, "Use application/json.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 32 * 1024 * 1024:
            raise Problem(413, "Expected 1 byte to 32 MiB.")
        payload = json.loads(self.rfile.read(length))
        json.dumps(payload, allow_nan=False)
        return payload

    def api(self):
        import psycopg2
        from psycopg2.extras import RealDictCursor

        try:
            host = self.headers.get("Host", "")
            if not re.fullmatch(r"(127\.0\.0\.1|localhost)(:\d+)?", host) or self.headers.get("Origin", "http://" + host) != "http://" + host:
                raise Problem(403, "Use the local review page.")
            path = urlsplit(self.path).path
            if self.command == "PUT":
                match = DATASET.fullmatch(path)
                if not match or match[2]:
                    raise Problem(404, "Unknown endpoint.")
                body = self.body()
            with closing(psycopg2.connect(connect_timeout=5)) as db, db, db.cursor(cursor_factory=RealDictCursor) as cur:
                result = save(cur, match[1], body) if self.command == "PUT" else read(cur, path)
            status = 200
        except Problem as e:
            status, result = e.status, {"error": str(e)}
        except (ValueError, OverflowError, RecursionError, psycopg2.DataError):
            status, result = 400, {"error": "Invalid request data."}
        except psycopg2.Error:
            status, result = 503, {"error": "Database unavailable."}
        payload = json.dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8093), Handler).serve_forever()
