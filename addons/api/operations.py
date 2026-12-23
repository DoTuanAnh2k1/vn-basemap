"""What each operation of openapi.json answers. One method for each operationId, with its parameters checked already.

Everything about the software behind the API stays in this file and in addons/mcp/services.py, which asks it.
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import services
import vn2000
from services import EAST, NORTH, SEARCH, SOUTH, WEST, Services, ServiceError, area, clean, decode, distance, reading
from units import VIETNAM, Units

MODES = {"car": "auto", "motorbike": "motor_scooter", "bicycle": "bicycle", "foot": "pedestrian"}
LANGUAGES = {"vi": "vi-VN", "en": "en-US"}
PARTS = {None: None, "toàn bộ": "all", "một phần": "part", "một phần diện tích, toàn bộ dân số": "all_residents",
         "một phần diện tích": "land_only"}
# Error codes of Valhalla
NO_ROUTE, TOO_FAR = {170, 171, 441, 442}, {154, 166}

TIMEOUT = 25  # seconds for one question to an add-on, and for a whole list of addresses
STATUS_TIMEOUT = 3
STATUS_AGE = 2  # seconds that an answer is good for, however many ask


class Problem(Exception):
    """An answer of `x-problem-codes`. More fields of the answer in `more`."""

    def __init__(self, code, detail, headers=(), **more):
        super().__init__(code)  # not the detail: exceptions may end up in a log
        self.code, self.detail, self.headers, self.more = code, detail, dict(headers), more


def invalid(errors):
    return Problem("invalid_request", "; ".join(f"{field or 'body'}: {message}" for field, message in errors[:3]) + ".",
                   errors=[{"field": field, "message": message} for field, message in errors[:20]])


def problem_of(e):
    """The Problem for a ServiceError, in our own words."""
    if e.kind == "input":
        return Problem("invalid_request", str(e))
    if e.kind == "off":
        return Problem("addon_unavailable", f"The {e.addon} add-on is not running or still preparing its data. On the server: "
                       f"docker compose -f addons/{e.addon}/compose.yml up -d", addon=e.addon)
    if e.kind == "timeout":
        return Problem("addon_timeout", f"The {e.addon} add-on took too long. Ask for less, or try again later.", addon=e.addon)
    if e.addon == "routing" and e.reason in NO_ROUTE:
        return Problem("no_route", "There is no road near one of the points, or no way between them, for this mode.")
    if e.addon == "routing" and e.reason in TOO_FAR:
        return Problem("too_far", "The points are too far apart for this mode.")
    if e.kind == "too_large":
        return Problem("addon_error", f"The answer of the {e.addon} add-on is too large. Ask for less.", addon=e.addon)
    return Problem("addon_error", f"The {e.addon} add-on gave an error or an answer that cannot be used.", addon=e.addon)


def degrees(value):
    return round(float(value), 6)


def bbox(points):
    xs, ys = zip(*points)
    return [min(xs), min(ys), max(xs), max(ys)]


def page(items, limit, offset):
    return {"items": items[offset:offset + limit], "more": len(items) > offset + limit}


class Operations:
    def __init__(self, env, spec):
        self.services, self.quick = Services(env), Services(env)
        self.services.timeout, self.quick.timeout = TIMEOUT, STATUS_TIMEOUT
        self.units = Units()
        self.version = spec["info"]["version"]
        self.status, self.status_time, self.status_lock = None, 0, threading.Lock()
        self.paths = {}  # of each add-on
        for path, methods in spec["paths"].items():
            for operation in methods.values():
                if "x-addon" in operation and path not in self.paths.setdefault(operation["x-addon"], []):
                    self.paths[operation["x-addon"]].append(path)

    # ---------- Search ----------

    def place(self, p):
        found = services.place(p)
        commune, province = self.units.in_address(p["display_name"])
        south, north, west, east = map(degrees, p["boundingbox"])
        code = found["country_code"]
        country = VIETNAM if code == "vn" else {"code": code.upper(), "name": clean(p["address"]["country"])} if code else None
        return {"name": found["name"], "category": found["kind"], "address": found["address"], "lon": degrees(found["lon"]),
                "lat": degrees(found["lat"]), "bbox": [west, south, east, north], "commune": commune, "province": province,
                "country": country}

    def search_places(self, q, limit):
        q = clean(q, None)
        if not q:
            raise invalid([("q", "is empty")])
        found = self.services.get("search", "/search", q=q, limit=limit + 1, **SEARCH)
        with reading("search"):
            return page([self.place(p) for p in found], limit, 0)

    def get_address(self, lon, lat):
        found = self.services.get("search", "/reverse", lon=lon, lat=lat, **SEARCH)
        with reading("search"):
            return {"place": None if "error" in found else self.place(found)}

    # ---------- GIS ----------

    def locate(self, lon, lat):
        found = self.services.locate(lat, lon)
        if not found["found"]:
            return {"commune": None, "province": None, "country": None}
        commune, province = self.units.named(found["commune"], found["province"])
        return {"commune": commune, "province": province, "country": VIETNAM}

    def find_nearby(self, lon, lat, category, radius_m, limit, offset):
        tag, _, value = category.partition("=")
        found = self.services.nearby(lat, lon, tag, value, radius_m, limit, offset)
        return {"items": [{"name": p["name"], "category": p["kind"], "lon": degrees(p["lon"]), "lat": degrees(p["lat"]),
                           "distance_m": p["distance_m"]} for p in found["results"]], "more": found["more"]}

    # ---------- Routing ----------

    def get_route(self, from_lon, from_lat, to_lon, to_lat, mode, language):
        found = self.services.ask_routing(
            "route", locations=[{"lon": from_lon, "lat": from_lat}, {"lon": to_lon, "lat": to_lat}],
            costing=MODES[mode], language=LANGUAGES[language], units="kilometers")
        with reading("routing"):
            summary, leg = found["trip"]["summary"], found["trip"]["legs"][0]
            line = [[degrees(x), degrees(y)] for x, y in decode(leg["shape"])]
            return {"mode": mode, "distance_m": round(summary["length"] * 1000), "duration_s": round(summary["time"]),
                    "has_toll": bool(summary.get("has_toll")), "has_ferry": bool(summary.get("has_ferry")),
                    "start_gap_m": round(distance((from_lon, from_lat), line[0])),
                    "end_gap_m": round(distance(line[-1], (to_lon, to_lat))),
                    "steps": [{"instruction": clean(m["instruction"]), "distance_m": round(m["length"] * 1000),
                               "duration_s": round(m["time"]), "geometry_index": m["begin_shape_index"]}
                              for m in leg["maneuvers"]],
                    # Start and end on the same spot leave a single point.
                    "geometry": {"type": "LineString", "coordinates": line if len(line) > 1 else line * 2}, "bbox": bbox(line)}

    def get_isochrone(self, lon, lat, duration_s, mode):
        found = self.services.ask_routing("isochrone", locations=[{"lon": lon, "lat": lat}], costing=MODES[mode], polygons=True,
                                          contours=[{"time": duration_s / 60}])
        with reading("routing"):
            shapes = [f["geometry"] for f in found["features"]]
            polygons = [p for g in shapes for p in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]) if p]
            polygons = [[[[degrees(x), degrees(y)] for x, y in ring] for ring in p] for p in polygons]
            if not polygons:
                raise Problem("no_route", "There is nothing to reach from here in that time.")
            return {"mode": mode, "duration_s": duration_s,
                    "area_km2": round(sum(area(p[0]) - sum(map(area, p[1:])) for p in polygons), 2),
                    "geometry": {"type": "MultiPolygon", "coordinates": polygons},
                    "bbox": bbox([point for p in polygons for point in p[0]])}

    def get_matrix(self, origins, destinations, mode):
        found = self.services.ask_routing("sources_to_targets", sources=origins, targets=destinations, costing=MODES[mode],
                                          units="kilometers")
        with reading("routing"):
            rows = found["sources_to_targets"]
            if [len(row) for row in rows] != [len(destinations)] * len(origins):
                raise ValueError("size")

            def table(field, factor):
                return [[None if cell[field] is None else round(cell[field] * factor) for cell in row] for row in rows]
            return {"mode": mode, "distances_m": table("distance", 1000), "durations_s": table("time", 1)}

    # ---------- Addresses ----------

    def convert_address(self, address, geocode=False):
        found = self.services.convert_address(address, geocode, None)
        with reading("address"):
            candidates = [{"address": c["address"], "commune": {"code": c["commune_code"], "name": c["commune"]},
                           "province": {"code": c["province_code"], "name": c["province"]}, "old": c["old"],
                           "part": PARTS[c["part"]]} for c in found["candidates"]]
            # The address is that of one of the candidates, which are all different.
            result = [c for c in candidates if c["address"] == found["address"]] if found["address"] else [None]
            return {"input": address, "status": found["status"], "result": result[0], "candidates": candidates,
                    "note": found["note"] or None}

    def convert_addresses(self, addresses):
        deadline = time.monotonic() + TIMEOUT
        items = []
        for address in addresses:
            if time.monotonic() > deadline:
                raise ServiceError("", "timeout", "address")
            items.append(self.convert_address(address))
        return {"items": items, "more": False}

    # ---------- Without an add-on ----------

    def vn2000_to_wgs84(self, x, y, meridian, zone_width):
        lon, lat = vn2000.to_wgs84(x, y, meridian, zone_width)
        if not (WEST <= lon <= EAST and SOUTH <= lat <= NORTH):
            text = "is outside Viet Nam with this meridian. x is the northing and y the easting: are they swapped?"
            raise invalid([("x", text), ("y", text)])
        return {"lon": round(lon, 8), "lat": round(lat, 8)}

    def wgs84_to_vn2000(self, lon, lat, meridian, zone_width):
        x, y = vn2000.from_wgs84(lon, lat, meridian, zone_width)
        return {"x": round(x, 3), "y": round(y, 3), "meridian": meridian, "zone_width": zone_width}

    def list_provinces(self, limit, offset):
        return page(self.units.provinces, limit, offset)

    def list_communes(self, code, limit, offset):
        if code not in self.units.communes:
            raise Problem("not_found", "There is no province with this code. /v1/provinces lists them.")
        return page(self.units.communes[code], limit, offset)

    def get_status(self):
        with self.status_lock:
            if self.status is None or time.monotonic() - self.status_time > STATUS_AGE:
                self.status, self.status_time = self.ask_status(), time.monotonic()
            return self.status

    def ask_status(self):
        questions = {
            "search": lambda: self.quick.get("search", "/status", format="json")["status"] == 0,
            "gis": lambda: self.quick.locate(8.645, 111.92)["found"],
            "routing": lambda: "version" in self.quick.get("routing", "/status"),
            "address": lambda: self.quick.get("address", "/health")["status"] == "ok"}

        def running(addon):
            try:
                with reading(addon):
                    return bool(questions[addon]())
            except ServiceError:
                return False
        with ThreadPoolExecutor(len(questions)) as pool:
            answers = list(pool.map(running, self.paths))
        return {"version": self.version, "addons": [{"name": addon, "running": up, "paths": paths}
                                                    for (addon, paths), up in zip(self.paths.items(), answers)]}
