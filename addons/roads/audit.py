"""Audit a local extract from the prepared Vietnam PBF. Never modify the source."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import subprocess
import tempfile

from . import restrictions, signs
from .network import Network

DATA = Path("addons/data/out")
ROADS = set("motorway trunk primary secondary tertiary residential unclassified living_street service road".split())
ROADS.update(kind + "_link" for kind in ("motorway", "trunk", "primary", "secondary", "tertiary"))


def tag_errors(tags):
    if tags.get("oneway", "no") not in {"yes", "no", "1", "0", "-1", "true", "false", "reversible", "alternating"}:
        yield "check_oneway"
    counts = {}
    for key in ("lanes", "lanes:forward", "lanes:backward", "lanes:both_ways"):
        if key in tags:
            value = tags[key]
            if value.isdecimal() and int(value) > 0:
                counts[key] = int(value)
            else:
                yield "check_lane_count"
                return
    if "lanes" in counts and sum(v for k, v in counts.items() if k != "lanes") > counts["lanes"]:
        yield "conflicting_lane_counts"


def gaps(roads, points, excluded, meters=3):
    """Compare degree-one nodes to nearby nodes on other roads in a local metric grid."""
    degree = Counter()
    owners = defaultdict(set)
    for wid, refs in roads.items():
        for a, b in zip(refs, refs[1:]):
            degree.update((a, b))
            owners[a].add(wid)
            owners[b].add(wid)
    grid = defaultdict(list)
    for node in sorted(degree):
        if node in excluded:
            continue
        x, y = points[node]
        # Cells wider than the search radius throughout Vietnam.
        i, j = math.floor(x * 99000 / meters), math.floor(y * 110000 / meters)
        for u in range(i - 1, i + 2):
            for v in range(j - 1, j + 2):
                for other in grid.get((u, v), ()):
                    if min(degree[node], degree[other]) != 1 or owners[node] & owners[other]:
                        continue
                    a, b = points[other]
                    distance = 111195 * math.hypot((x - a) * math.cos(math.radians(y)), y - b)
                    if distance <= meters:
                        start, end = (node, other) if degree[node] == 1 else (other, node)
                        yield start, end, round(distance, 2)
        grid[i, j].append(node)


def scan(path, bounds):
    import osmium

    west, south, east, north = bounds

    def inside(point):
        return west <= point[0] <= east and south <= point[1] <= north

    issues, nodes, lines = [], [], []
    roads, points, ways, seen = {}, {}, {}, {}
    excluded = set()
    all_roads = {}

    def issue(code, kind, ref, point, **details):
        if point and not inside(point):
            return
        issues.append({"type": "Feature", "properties": dict(code=code, osm_type=kind, osm_id=ref, **details),
                       "geometry": {"type": "Point", "coordinates": point} if point else None})

    for obj in osmium.FileProcessor(str(path)).with_locations():
        tags = dict(obj.tags)
        if obj.is_node():
            if "barrier" in tags or tags.get("noexit") == "yes":
                excluded.add(obj.id)
            if tags:
                xy = (obj.location.lon, obj.location.lat)
                feature = signs.inventory("node", obj.id, tags, xy)
                if feature and inside(xy):
                    nodes.append(feature)
        elif obj.is_way():
            refs = [n.ref for n in obj.nodes]
            ways[obj.id] = refs
            if not refs or any(not n.location.valid() for n in obj.nodes):
                if "highway" in tags:
                    issue("missing_geometry", "way", obj.id, None)
                continue
            coords = [(n.location.lon, n.location.lat) for n in obj.nodes]
            points.update(zip(refs, coords))
            anchor = next((p for p in coords if inside(p)), None)
            if anchor and len(refs) >= 2:
                feature = signs.inventory("way", obj.id, tags, coords)
                if feature:
                    lines.append(feature)
            if tags.get("highway") not in ROADS or tags.get("area") == "yes":
                continue
            all_roads[obj.id] = refs
            if anchor:
                for code in tag_errors(tags):
                    issue(code, "way", obj.id, anchor)
                if any(a == b for a, b in zip(refs, refs[1:])):
                    issue("repeated_node", "way", obj.id, anchor)
                key = tuple(refs if refs[0] <= refs[-1] else reversed(refs))
                if key in seen:
                    issue("duplicate_road", "way", obj.id, anchor, other_way=seen[key])
                seen[key] = obj.id
            if all(tags.get(k, "no") == "no" for k in ("bridge", "tunnel")) and tags.get("layer", "0") == "0":
                roads[obj.id] = refs
        elif obj.is_relation() and tags.get("type", "").split(":")[0] == "restriction":
            members = [(m.type, m.ref, m.role) for m in obj.members]
            turn = restrictions.turn(obj.id, tags, members, ways, points)
            if turn and inside(turn["geometry"]["coordinates"]):
                nodes.append(turn)
            for code in restrictions.check(tags, members, ways):
                via = [ref for kind, ref, role in members if kind == "n" and role == "via"]
                candidates = (n for kind, ref, _ in members if kind == "w" for n in ways.get(ref, []))
                anchor = next((points[n] for n in via if n in points), None)
                if not anchor:
                    anchor = next((points[n] for n in candidates if n in points and inside(points[n])), None)
                issue(code, "relation", obj.id, anchor)
    network = Network(all_roads, points)
    for feature in nodes:
        if feature["properties"]["osm_type"] == "node":
            network.suggest(feature)
    for way, size in network.islands(inside):
        issue("isolated_component", "way", way, points[all_roads[way][0]], ways=size)
    if roads.keys() != all_roads.keys():
        network = Network(roads, points)
    for way, other, point in network.crossings():
        issue("possible_crossing", "way", way, point, other_way=other)
    for start, end, distance in gaps(roads, points, excluded):
        issue("possible_gap", "node", start, points[start], other_node=end, distance_m=distance)
    return {"issues": issues, "traffic-points": nodes, "traffic-lines": lines}


def audit(source, bounds, output):
    with tempfile.TemporaryDirectory() as tmp:
        extract = Path(tmp) / "area.osm.pbf"
        subprocess.run(["osmium", "extract", "-b", ",".join(map(str, bounds)), "-s", "complete_ways",
                        str(source), "-o", str(extract)], check=True)
        layers = scan(extract, bounds)
    output.mkdir(parents=True, exist_ok=True)
    for name, features in layers.items():
        with (output / (name + ".geojson")).open("w") as f:
            json.dump({"type": "FeatureCollection", "features": features}, f, ensure_ascii=False)
    counts = Counter(item["properties"]["code"] for item in layers["issues"])
    print(json.dumps({"bbox": bounds, "layers": {k: len(v) for k, v in layers.items()}, "issues": counts}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bbox", required=True, type=float, nargs=4, metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    parser.add_argument("--out", type=Path, default=Path("addons/roads/out"))
    args = parser.parse_args()
    w, s, e, n = args.bbox
    if not (100 <= w < e <= 118.8 and 4 <= s < n <= 24.5):
        parser.error("Expected west south east north within the basemap extent")
    if not (DATA / "version.txt").exists():
        parser.error("Run addons/data/prepare.sh first")
    audit(DATA / "vietnam.osm.pbf", args.bbox, args.out)
