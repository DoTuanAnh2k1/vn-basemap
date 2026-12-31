"""Run origin/destination cases on local Valhalla and compare with a previous GeoJSON report."""
import argparse
import csv
import json
import math
import sys
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp"))
from services import MODES, ServiceError, Services, check_position, decode, distance, reading  # noqa: E402

COORDS = ("from_lon", "from_lat", "to_lon", "to_lat")
HINTS = {
    "route_failure": "Check endpoint access, connectivity, restrictions and graph coverage.",
    "endpoint_gap": "Check GPS accuracy, parallel roads and the nearest accessible road.",
    "detour": "Inspect crossings, one-way roads and turn restrictions along the direct path.",
    "eta_error": "Check observed stops, congestion and speed assumptions.",
    "longer_route": "Compare the two paths and inspect access or turn changes where they diverge.",
    "slower_route": "Compare travel speeds and turn penalties between versions.",
    "worse_eta": "Compare speed assumptions against measured travel time.",
}


def cases(path):
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        if not {"id", "mode", *COORDS}.issubset(rows.fieldnames or []):
            raise ValueError("Missing id, mode or endpoint columns.")
        for row in rows:
            name = (row["id"] or "").strip()
            if not name or name in result or row["mode"] not in MODES:
                raise ValueError(f"Missing or repeated id or invalid mode on row {rows.line_num}.")
            coords = {k: float(row[k] or "") for k in COORDS}
            for end in ("from", "to"):
                check_position(coords[end + "_lat"], coords[end + "_lon"], name + " ")
            if (coords["from_lon"], coords["from_lat"]) == (coords["to_lon"], coords["to_lat"]):
                raise ValueError(f"Identical endpoints for {name}.")
            actual = float(row["actual_s"]) if row.get("actual_s") else None
            if actual is not None and not (math.isfinite(actual) and actual > 0):
                raise ValueError(f"Invalid actual_s for {name}.")
            result[name] = dict(coords, id=name, mode=row["mode"], actual_s=actual)
    if not result:
        raise ValueError("Empty case list.")
    return result


def baseline(path, study):
    report = json.loads(path.read_text(encoding="utf-8"))
    previous = {}
    for feature in report["features"]:
        p = feature["properties"]
        name = p["id"]
        if name in previous or name not in study or any(p[k] != v for k, v in study[name].items()):
            raise ValueError(f"Repeated or changed case in baseline: {name}.")
        if p["kind"] == "route":
            for key in ("distance_m", "duration_s"):
                if not math.isfinite(p[key]) or p[key] < 0:
                    raise ValueError(f"Invalid baseline metric for {name}.")
        elif p["kind"] != "route_failure":
            raise ValueError(f"Invalid baseline status for {name}.")
        previous[name] = p
    if previous.keys() != study.keys():
        raise ValueError("Baseline and input must include the same cases.")
    return report["version"], previous


def route(service, p):
    a, b = (p["from_lon"], p["from_lat"]), (p["to_lon"], p["to_lat"])
    try:
        data = service.ask_routing("route", locations=[{"lon": x, "lat": y} for x, y in (a, b)],
                                   costing=p["mode"], units="kilometers")
    except ServiceError as e:
        # Only count no-route responses. A stopped service or a bad request invalidates the run.
        if e.reason not in (170, 171, 441, 442):
            raise
        p.update(kind="route_failure", error_code=e.reason)
        return {"type": "Point", "coordinates": a}, ["route_failure"]
    with reading("routing"):
        trip = data["trip"]
        line = decode(trip["legs"][0]["shape"])
        metres, seconds = trip["summary"]["length"] * 1000, trip["summary"]["time"]
        if len(line) < 2 or not all(math.isfinite(v) and v >= 0 for v in (metres, seconds)):
            raise ValueError
        for x, y in line:
            check_position(y, x)
    direct = distance(a, b)
    start_gap, end_gap = distance(a, line[0]), distance(b, line[-1])
    p.update(kind="route", distance_m=round(metres), duration_s=round(seconds),
             direct_m=round(direct), detour_ratio=round(metres / direct, 3),
             start_gap_m=round(start_gap), end_gap_m=round(end_gap))
    flags = []
    if max(start_gap, end_gap) > 50:
        flags.append("endpoint_gap")
    if direct >= 100 and metres > 2 * direct:
        flags.append("detour")
    if p["actual_s"] is not None:
        p["eta_error_s"] = round(seconds - p["actual_s"], 2)
        if abs(p["eta_error_s"]) > max(60, p["actual_s"] * .25):
            flags.append("eta_error")
    return {"type": "LineString", "coordinates": line}, flags


def compare(p, old):
    if not old or old["kind"] != "route":
        return []
    if p["kind"] == "route_failure":
        return ["route_failure"]
    flags = []
    for key, minimum, code in (("distance_m", 100, "longer_route"), ("duration_s", 60, "slower_route")):
        delta = p[key] - old[key]
        p["delta_" + key] = delta
        if delta > max(minimum, old[key] * .2):
            flags.append(code)
    if p["actual_s"] is not None:
        p["delta_abs_error_s"] = round(abs(p["eta_error_s"]) - abs(old["eta_error_s"]), 2)
        if p["delta_abs_error_s"] > 60:
            flags.append("worse_eta")
    return flags


def analyze(service, study, version, reference=(None, {})):
    previous_version, previous = reference
    features, errors = [], []
    failures = regressions = 0
    for name, case in study.items():
        p = dict(case, version=version)
        geometry, flags = route(service, p)
        changes = compare(p, previous.get(name))
        codes = list(dict.fromkeys(changes + flags))
        p.update(regression=bool(changes), code=codes[0] if codes else "ok",
                 diagnostics=",".join(codes), hint=" ".join(HINTS[c] for c in codes))
        failures += p["kind"] == "route_failure"
        regressions += bool(changes)
        if "eta_error_s" in p:
            errors.append(abs(p["eta_error_s"]))
        features.append({"type": "Feature", "properties": p, "geometry": geometry})
    summary = dict(cases=len(study), failures=failures, success_rate=round(1 - failures / len(study), 4),
                   measured_routes=len(errors), eta_mae_s=round(mean(errors), 2) if errors else None,
                   regressions=regressions)
    return dict(type="FeatureCollection", version=version, baseline_version=previous_version,
                summary=summary, features=features)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--fail-on-regression", action="store_true")
    parser.add_argument("--port", type=int, default=8082)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not args.version.strip():
        parser.error("Invalid port or version.")
    if args.fail_on_regression and not args.baseline:
        parser.error("--fail-on-regression requires --baseline.")
    try:
        if args.output.exists() and any(p and p.samefile(args.output) for p in (args.input, args.baseline)):
            parser.error("Choose a separate output file.")
        study = cases(args.input)
        ref = baseline(args.baseline, study) if args.baseline else (None, {})
        service = Services({"ROUTING_URL": f"http://127.0.0.1:{args.port}"})
        report = analyze(service, study, args.version, ref)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(report["summary"]))
        if args.fail_on_regression and report["summary"]["regressions"]:
            sys.exit(1)
    except (ValueError, KeyError, TypeError, OverflowError, csv.Error, OSError, ServiceError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
