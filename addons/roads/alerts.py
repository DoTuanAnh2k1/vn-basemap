"""Replay a local route at constant speed. Simulated results only, never driving advice."""
import argparse
from bisect import bisect_left
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re

DAYS = "Mo Tu We Th Fr Sa Su".split()
WINDOW = re.compile(r"([^@;]+)\s*@\s*\((?:([A-Z][a-z])(?:-([A-Z][a-z]))? )?(\d\d:\d\d)-(\d\d:\d\d)\)")


def minutes(clock):
    h, m = map(int, clock.split(":"))
    if h >= 24 or m >= 60:
        raise ValueError("Unsupported clock")
    return 60 * h + m


def value(tags, key, when):
    """Apply one local weekday/time window at the projected arrival time."""
    base = tags.get(key)
    condition = tags.get(key + ":conditional")
    if condition is None:
        return base
    match = WINDOW.fullmatch(str(condition).strip())
    if not match:
        raise ValueError("Unsupported condition")
    override, first, last, start, end = match.groups()
    a, b = minutes(start), minutes(end)
    now, day = when.hour * 60 + when.minute, when.weekday()
    if a == b:
        raise ValueError("Ambiguous window")
    if b < a and now < b:
        day -= 1  # The overnight interval started yesterday.
    if first and (day - DAYS.index(first)) % 7 > (DAYS.index(last or first) - DAYS.index(first)) % 7:
        return base
    return override.strip() if (now - a) % 1440 < (b - a) % 1440 else base


def point(xy):
    x, y = map(float, xy[:2])
    if not (-180 <= x <= 180 and -90 <= y <= 90):
        raise ValueError("Invalid WGS84 point")
    return x, y


def route_line(route):
    if route["type"] == "FeatureCollection":
        lines = [f for f in route["features"] if (f.get("geometry") or {}).get("type") == "LineString"]
        matched = [f for f in lines if f["properties"].get("kind") == "matched"]
        if len(matched or lines) != 1:
            raise ValueError("Use one route or one matched leg")
        route = (matched or lines)[0]
    geom = route.get("geometry", route)
    if geom["type"] != "LineString" or len(geom["coordinates"]) < 2:
        raise ValueError("Expected one route LineString")
    line = [point(xy) for xy in geom["coordinates"]]
    props = route.get("properties", {})
    ways = props.get("way_ids", [None] * (len(line) - 1))
    if not isinstance(ways, list) or len(ways) != len(line) - 1:
        raise ValueError("Expected one way_id per segment")
    return line, ways, bool(props.get("sample"))


def project(xy, props, segments, ways):
    """Find a compatible nearby segment and distance along the route."""
    candidates = []
    way, heading = props.get("way_id"), props.get("heading")
    for i, (x, y, dx, dy, length, offset) in enumerate(segments):
        if not length or (way is not None and ways[i] is not None and str(way) != str(ways[i])):
            continue
        if heading is not None:
            bearing = math.degrees(math.atan2(dx, dy))
            if not 0 <= float(heading) <= 360:
                raise ValueError("Invalid travel heading")
            if abs((bearing - float(heading) + 180) % 360 - 180) > 45:
                continue
        a, b = xy[0] - x, xy[1] - y
        t = min(1, max(0, (dx * a + dy * b) / length**2))
        gap = math.hypot(a - t * dx, b - t * dy)
        if gap <= 15:
            candidates.append((gap, offset + t * length, i))
    if not candidates:
        return None
    gap, distance, index = min(candidates)
    ambiguous = any(g <= gap + 3 and abs(d - distance) > 15 for g, d, _ in candidates)
    # A reviewer may reopen a record that still carries its legacy flag.
    confirmed = props["review"] == "confirmed" if "review" in props else props.get("reviewed") is True
    review = (not confirmed or ambiguous or way is None or ways[index] is None or heading is None
              or props.get("link_status") in ("ambiguous", "unmatched"))
    return distance, index, review


def rules(props, arrival, vehicle, speed, following):
    """Resolve only explicit local rules. Unsupported inputs require manual review."""
    if props.get("category") == "speed_camera":
        yield "camera", "Speed camera"
    for key in ("access", "maxspeed", "restriction"):
        try:
            rule = value(props, key, arrival)
            if key == "access":
                for mode in ("vehicle", "motor_vehicle", vehicle):
                    if mode == "motor_vehicle" and vehicle == "bicycle":
                        continue
                    if mode in props or mode + ":conditional" in props:
                        rule = value(props, mode, arrival) or rule
            if rule is None:
                continue
            if key == "access":
                if rule == "no":
                    yield "closure", "Access prohibited"
                elif rule not in ("yes", "permissive"):
                    raise ValueError
            elif key == "maxspeed":
                limit = float(rule)
                if not math.isfinite(limit) or limit <= 0:
                    raise ValueError
                if speed > limit:
                    yield "speed", f"Simulated speed exceeds {limit:g} km/h"
            else:
                target = props.get("to_way_id")
                if target is None or following is None or not str(rule).startswith(("no_", "only_")):
                    raise ValueError
                if (str(following) == str(target)) == rule.startswith("no_"):
                    yield "turn", f"Turn restriction: {rule}"
        except (ValueError, TypeError):
            yield "review", f"Check {key} rule"


def replay(route, signs, start, speed=40, ahead=300, vehicle="motorcar"):
    if not (0 < speed <= 300 and 0 < ahead <= 10000) or start.tzinfo is not None:
        raise ValueError("Use 0–300 km/h, 0–10000 m (both positive), and local time without offset")
    line, ways, sample_route = route_line(route)
    scale = 111195 * math.cos(math.radians(line[0][1]))

    def metric(xy):
        x, y = point(xy)
        return (x - line[0][0]) * scale, (y - line[0][1]) * 111195

    points = list(map(metric, line))
    offsets, segments = [0], []
    for (x, y), (u, v) in zip(points, points[1:]):
        length = math.hypot(u - x, v - y)
        segments.append((x, y, u - x, v - y, length, offsets[-1]))
        offsets.append(offsets[-1] + length)
    if not offsets[-1]:
        raise ValueError("Empty route")
    events = []
    for feature in signs["features"]:
        if (feature.get("geometry") or {}).get("type") != "Point":
            continue
        props = feature["properties"]
        if props.get("review") == "dismissed" or props.get("applies_to") not in (None, vehicle):
            continue
        hit = project(metric(feature["geometry"]["coordinates"]), props, segments, ways)
        if hit is None:
            continue
        distance, segment, review = hit
        index = bisect_left(offsets, distance - ahead)
        if offsets[index] > distance:
            continue  # No replay sample inside the warning interval.
        arrival = start + timedelta(seconds=distance * 3.6 / speed)
        following = ways[segment + 1] if segment + 1 < len(ways) else None
        if following == ways[segment] or offsets[segment + 1] - distance > 15:
            following = None
        for kind, message in rules(props, arrival, vehicle, speed, following):
            uncertain = review or kind == "review"
            fields = dict(message="Review: " + message if uncertain else message, kind=kind,
                          index=index, distance_m=round(distance - offsets[index], 1),
                          review=uncertain, arrival=arrival.isoformat(timespec="seconds"),
                          source_id=feature.get("id", props.get("osm_id")))
            if sample_route or props.get("sample"):
                fields["sample"] = True
            events.append({"type": "Feature", "properties": fields,
                           "geometry": {"type": "Point", "coordinates": list(line[index])}})
    events.sort(key=lambda f: (f["properties"]["index"], f["properties"]["distance_m"]))
    return {"type": "FeatureCollection", "features": events}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("route", "signs", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--speed", type=float, default=40)
    parser.add_argument("--ahead", type=float, default=300)
    parser.add_argument("--vehicle", choices=("motorcar", "motorcycle", "bicycle", "hgv"), default="motorcar")
    args = parser.parse_args()
    try:
        if args.output.exists() and any(args.output.samefile(p) for p in (args.route, args.signs)):
            parser.error("Choose a different output file")
        data = replay(json.loads(args.route.read_text(encoding="utf8")), json.loads(args.signs.read_text(encoding="utf8")),
                      args.start, args.speed, args.ahead, args.vehicle)
        args.output.write_text(json.dumps(data, allow_nan=False) + "\n", encoding="utf8")
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
