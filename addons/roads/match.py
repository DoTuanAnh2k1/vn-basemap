"""Match one GPS track to the local Valhalla graph and write both lines as GeoJSON."""
import argparse
import csv
import http.client
import json
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp"))
from services import MAX_BYTES, MODES, OPENER, TIMEOUT, ServiceError, check_position, decode, reading  # noqa: E402


def track(path):
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = csv.DictReader(f)
            if not {"lon", "lat"}.issubset(rows.fieldnames or []):
                raise ValueError("CSV needs lon and lat columns.")
            points = [(row["lon"], row["lat"]) for row in rows]
    elif suffix == ".gpx":
        segments = ET.parse(path).findall(".//{*}trkseg")
        if len(segments) != 1:
            raise ValueError("Use a GPX file with one track segment.")
        points = [(p.get("lon"), p.get("lat")) for p in segments[0].findall("{*}trkpt")]
    else:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and data.get("type") == "Feature":
            data = data.get("geometry")
        if not isinstance(data, dict) or data.get("type") != "LineString":
            raise ValueError("Expected one GeoJSON LineString.")
        points = data.get("coordinates")
    if not isinstance(points, list) or len(points) < 2:
        raise ValueError("At least two GPS points are required.")
    line = []
    for i, point in enumerate(points, 1):
        try:
            if not isinstance(point, (list, tuple)) or len(point) < 2:
                raise ValueError
            x, y = map(float, point[:2])
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"Invalid GPS point {i}.") from None
        check_position(y, x, f"Point {i}: ")
        line.append([x, y])
    return line


def attributed(line, mode, data):
    """Require contiguous, complete Valhalla edge coverage before assigning OSM IDs."""
    coords = decode(data["shape"])
    if len(coords) < 2:
        raise ValueError("Missing matched geometry")
    for x, y in coords:
        check_position(y, x)
    ids = []
    for edge in data["edges"]:
        start, end = edge["begin_shape_index"], edge["end_shape_index"]
        if start != len(ids) or not isinstance(end, int) or end < start or end >= len(coords):
            raise ValueError("Ambiguous edge coverage")
        ids.extend([edge.get("way_id") or None] * (end - start))
    if len(ids) != len(coords) - 1:
        raise ValueError("Incomplete matched geometry")
    return {"type": "FeatureCollection", "features": [
        feature(line, kind="gps"), feature(coords, kind="matched", leg=1, mode=mode, way_ids=ids)]}


def match(line, mode, port, way_ids=False):
    body = {"shape": [{"lon": x, "lat": y} for x, y in line], "costing": mode,
            "shape_match": "map_snap", "units": "kilometers", "shape_format": "polyline6"}
    action = "trace_attributes" if way_ids else "trace_route"
    if way_ids:
        body["filters"] = {"action": "include", "attributes": [
            "shape", "edge.way_id", "edge.begin_shape_index", "edge.end_shape_index"]}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/{action}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with OPENER.open(req, timeout=TIMEOUT) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Response too large. Split the track into shorter segments.")
    with reading("routing"):
        if way_ids:
            return attributed(line, mode, json.loads(raw))
        legs = json.loads(raw)["trip"]["legs"]
        if not isinstance(legs, list) or not legs:
            raise ValueError
        features = [feature(line, kind="gps")]
        for i, leg in enumerate(legs, 1):
            points = decode(leg["shape"])
            if len(points) < 2:
                raise ValueError
            for x, y in points:
                check_position(y, x)
            features.append(feature(points, kind="matched", leg=i, mode=mode,
                                    distance_m=round(leg["summary"]["length"] * 1000)))
    return {"type": "FeatureCollection", "features": features}


def feature(points, **properties):
    return {"type": "Feature", "geometry": {"type": "LineString", "coordinates": points},
            "properties": properties}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=MODES, default="auto")
    parser.add_argument("--way-ids", action="store_true", help="Request OSM way IDs for a continuous trace")
    parser.add_argument("--port", type=int, default=8082)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    try:
        if args.output.exists() and args.input.samefile(args.output):
            parser.error("Choose a different output file.")
        result = match(track(args.input), args.mode, args.port, args.way_ids)
        args.output.write_text(json.dumps(result, allow_nan=False) + "\n", encoding="utf-8")
    except urllib.error.HTTPError as e:
        e.close()
        parser.error(f"Valhalla returned HTTP {e.code}. Check the track and travel mode.")
    except (ValueError, OSError, ET.ParseError, csv.Error, ServiceError, http.client.HTTPException) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
