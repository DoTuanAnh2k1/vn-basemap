"""Build an isolated routing PBF from a small, explicitly reviewed GeoJSON changeset."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import tempfile

from .alerts import value
from .audit import ROADS

DATA = Path("addons/data/out")
OUTPUT = Path("addons/roads/out/overlay.osm.pbf")
TURNS = {f"{prefix}_{turn}" for prefix in ("no", "only")
         for turn in ("left_turn", "right_turn", "straight_on")}


def ref(value):
    if not re.fullmatch(r"[1-9][0-9]{0,17}", str(value)):
        raise ValueError(f"Expected positive OSM ID, got {value}")
    return int(value)


def snapshot(collection, when):
    """Resolve a single time window per key for a fixed-time experimental graph."""
    if when.tzinfo is not None:
        raise ValueError("Expected local Vietnam time without offset")
    features = []
    for feature in collection["features"]:
        tags = dict(feature["properties"])
        if tags.get("review") != "confirmed":
            continue
        for key in ("access", "maxspeed", "restriction"):
            if key + ":conditional" not in tags:
                continue
            resolved = value(tags, key, when)
            del tags[key + ":conditional"]
            if resolved is None:
                raise ValueError("Inactive rule with no fallback. Omit this edit for the selected time.")
            tags[key] = resolved
        features.append({**feature, "properties": tags})
    return {**collection, "features": features}


def plan(collection):
    """Never apply a point sign to an entire way implicitly."""
    roads, turns = {}, {}
    if collection["type"] != "FeatureCollection":
        raise ValueError("Expected a GeoJSON FeatureCollection")
    for feature in collection["features"]:
        p = feature["properties"]
        if p.get("review") != "confirmed":
            continue
        geom = feature["geometry"]
        if (p.get("sample") or p.get("link_status") in ("ambiguous", "unmatched")
                or any(k in p for k in ("applies_to", "direction", "heading", "except"))
                or any(":conditional" in k or k.startswith(("maxspeed:", "access:", "restriction:")) for k in p)):
            raise ValueError("Only static, unqualified rules on verified roads are supported")
        if geom["type"] == "LineString" and p.get("osm_type") == "way":
            wid = ref(p["osm_id"])
            updates = {k: str(p[k]) for k in ("maxspeed", "access") if k in p}
            if not updates or wid in roads or "restriction" in p or "to_way_id" in p:
                raise ValueError(f"Expected one speed or closure record for way {wid}")
            if "way_id" in p and ref(p["way_id"]) != wid:
                raise ValueError("Conflicting way IDs")
            if "maxspeed" in updates and not re.fullmatch(r"[1-9]\d?|1[0-9]{2}", updates["maxspeed"]):
                raise ValueError("Expected integer speed in km/h (1 to 199)")
            if "access" in updates and updates["access"] != "no":
                raise ValueError("Only access=no is supported")
            roads[wid] = updates, geom["coordinates"]
        elif geom["type"] == "Point" and p.get("restriction") in TURNS:
            source, target = ref(p["way_id"]), ref(p["to_way_id"])
            if source == target or source in turns or "access" in p or "maxspeed" in p:
                raise ValueError(f"Ambiguous turn from way {source}")
            relation = ref(p["osm_id"]) if p.get("osm_type") == "relation" else None
            turns[source] = target, p["restriction"], geom["coordinates"], relation
        else:
            raise ValueError("Unsupported confirmed feature. Supply only whole ways and via-node turns")
    if not 1 <= len(roads) + len(turns) <= 1000:
        raise ValueError("Expected 1 to 1000 confirmed rules")
    return roads, turns


def junction(source, target, ways):
    a, b = ways[source], ways[target]
    shared = set(a).intersection(b)
    if len(shared) == 1:
        via = shared.pop()
        if all(line.count(via) == 1 and via in (line[0], line[-1]) for line in (a, b)):
            return via
    raise ValueError(f"Ways {source} and {target} need a single common endpoint")


def edit_way(tags, updates):
    for key in tags:
        if "maxspeed" in updates and key.startswith("maxspeed:"):
            raise ValueError("Existing qualified speed limit")
        if "access" in updates and (key.startswith("access:") or key.split(":")[0] in {
                "vehicle", "motor_vehicle", "motorcar", "motorcycle", "bicycle", "foot", "hgv", "psv", "bus"}):
            raise ValueError("Existing vehicle or access exceptions")
    return {**tags, **updates}


def build(source, output, collection):
    import osmium
    from osmium.osm import mutable

    if source.resolve() == output.resolve():
        raise ValueError("Choose a separate output")
    roads, turns = plan(collection)
    ids = set(roads) | set(turns) | {target for target, *_ in turns.values()}
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        extract = str(Path(tmp) / "roads.osm.pbf")
        subprocess.run(["osmium", "getid", "-r", str(source), *[f"w{i}" for i in sorted(ids)],
                        "-o", extract], check=True)
        ways, points, edits = {}, {}, []
        for obj in osmium.FileProcessor(extract):
            if obj.is_node():
                points[obj.id] = [obj.location.lon, obj.location.lat]
            elif obj.is_way():
                tags = dict(obj.tags)
                if tags.get("highway") not in ROADS or tags.get("area") == "yes" or len(obj.nodes) < 2:
                    raise ValueError(f"Way {obj.id} is not a road")
                refs = ways[obj.id] = [n.ref for n in obj.nodes]
                if obj.id in roads:
                    updates, line = roads[obj.id]
                    if line != [points[n] for n in refs]:
                        raise ValueError(f"Geometry mismatch for way {obj.id}")
                    edits.append(mutable.Way(id=obj.id, nodes=refs, version=obj.version + 1,
                                             tags=edit_way(tags, updates)))
        if ids != set(ways):
            raise ValueError("Missing road IDs in the prepared PBF")

        pending = {}
        for start, (end, rule, xy, rid) in turns.items():
            via = junction(start, end, ways)
            if xy != points[via]:
                raise ValueError(f"Point must exactly match via node {via}")
            pending[start] = ([("w", start, "from"), ("n", via, "via"), ("w", end, "to")], rule, rid)

        latest, existing = 0, set()
        if pending:
            for obj in osmium.FileProcessor(str(source), osmium.osm.RELATION):
                latest = max(latest, obj.id)
                if not obj.tags.get("type", "").startswith("restriction"):
                    continue
                members = [(m.type, m.ref, m.role) for m in obj.members]
                for kind, wid, role in members:
                    if role != "from" or kind != "w" or wid not in pending:
                        continue
                    expected, rule, rid = pending[wid]
                    tags = dict(obj.tags)
                    if (obj.id != rid or sorted(members) != sorted(expected) or tags["type"] != "restriction"
                            or "except" in tags or any(k.startswith("restriction:") for k in tags)):
                        raise ValueError(f"Conflicting restriction {obj.id} from way {wid}")
                    existing.add(wid)
                    edits.append(mutable.Relation(id=rid, members=members, version=obj.version + 1,
                                                  tags={**tags, "restriction": rule}))
        for start, (members, rule, rid) in pending.items():
            if start in existing:
                continue
            if rid is not None:
                raise ValueError(f"Missing original restriction {rid}")
            latest += 1
            edits.append(mutable.Relation(id=latest, members=members, version=1,
                                          tags={"type": "restriction", "restriction": rule}))
        delta = str(Path(tmp) / "rules.osc")
        writer = osmium.SimpleWriter(delta)
        try:
            for obj in edits:
                if isinstance(obj, mutable.Way):
                    writer.add_way(obj)
                else:
                    writer.add_relation(obj)
        finally:
            writer.close()
        result = Path(tmp) / "result.osm.pbf"
        subprocess.run(["osmium", "apply-changes", str(source), delta, "-o", str(result)], check=True)
        result.replace(output)
    print(f"Applied {len(roads)} road and {len(turns)} turn records to {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed", type=Path)
    parser.add_argument("--at", type=datetime.fromisoformat, help="Freeze simple rules at Vietnam local time")
    args = parser.parse_args()
    if not (DATA / "version.txt").is_file():
        parser.error("Prepare the add-on dataset first")
    try:
        data = json.loads(args.reviewed.read_text(encoding="utf8"))
        if args.at:
            data = snapshot(data, args.at)
            print(f"Static snapshot for {args.at.isoformat()} Vietnam local time")
        build(DATA / "vietnam.osm.pbf", OUTPUT, data)
    except (ValueError, OSError, TypeError, AttributeError, KeyError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
