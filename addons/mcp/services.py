"""Questions to the add-ons, with answers short enough for a language model. Needs Python only.
addons/api asks through this file too.

Calls no address other than the configured ones: redirects and proxy settings are ignored.
Names and addresses come from OpenStreetMap, where anyone can write anything. They are returned in
fields of their own, without control or invisible characters.
"""
import heapq
import http.client
import json
import math
import re
import socket
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager

ADDRESSES = {"search": ("SEARCH_URL", "http://host.docker.internal:8081"),
             "routing": ("ROUTING_URL", "http://host.docker.internal:8082"),
             "gis": ("GIS_URL", "http://host.docker.internal:8083"),
             "address": ("ADDRESS_URL", "http://host.docker.internal:8086")}
WEST, SOUTH, EAST, NORTH = 100, 4, 118.8, 24.5  # the area of the map, as in demo/www/app.mjs
MODES = ("auto", "motor_scooter", "bicycle", "pedestrian")
LANGUAGES = ("vi-VN", "en-US")
SEARCH = {"format": "jsonv2", "addressdetails": 1, "accept-language": "vi"}
SETTLED = ("exact", "geocoded", "already_new")  # statuses with one address, and those without
OPEN = ("ambiguous", "not_found")

TIMEOUT = 30  # seconds, for the whole answer
MAX_BYTES = 8_000_000
MAX_TEXT = 300
MAX_QUERY = 200
MAX_PLACES = 20
MAX_NEARBY = 50
MAX_CANDIDATES = 40  # more than any name has today
MAX_RADIUS = 20_000  # metres, the limit of postgisftw.nearby
MAX_POPULATION_RADIUS = 50_000  # metres, the limit of postgisftw.population
MAX_MINUTES = 120  # the limit of Valhalla
MAX_STEPS = 30
MAX_LINE = 40  # points
MAX_RING = 60  # points


class ServiceError(Exception):
    """A failure to explain to the model. The text is written for it.

    For programs: `kind` is input, off, timeout, too_large, refused or unreadable, `addon` the one that failed, and `reason`
    the error code of Valhalla or the HTTP status when it refused.
    """

    def __init__(self, text, kind="input", addon=None, reason=None):
        super().__init__(text)
        self.kind, self.addon, self.reason = kind, addon, reason


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)


# ---------- Input ----------

def require(ok, text, *details):
    if not ok:
        raise ServiceError(text, *details)


def check_position(lat, lon, name=""):
    swapped = SOUTH <= lon <= NORTH and WEST <= lat <= EAST
    require(SOUTH <= lat <= NORTH and WEST <= lon <= EAST,
            f"{name}lat must be {SOUTH} to {NORTH} and {name}lon {WEST} to {EAST}, the area of the map."
            + (" They look swapped." if swapped else ""))


# ---------- Text and geometry ----------

def clean(text, limit=MAX_TEXT):
    """One line without control, direction or invisible characters. None stays None."""
    if text is None:
        return None
    kinds = ((c, unicodedata.category(c)) for c in str(text))
    return " ".join("".join(" " if k == "Cc" else c for c, k in kinds if k not in ("Cf", "Co", "Cs")).split())[:limit]


def distance(a, b):
    """Metres between two (lon, lat). Close enough over the distances used here."""
    x = (b[0] - a[0]) * math.cos(math.radians((a[1] + b[1]) / 2))
    return math.hypot(x, b[1] - a[1]) * 111_195


def area(ring):
    """Square kilometres inside a ring, on the sphere."""
    total = sum(math.radians(b[0] - a[0]) * (2 + math.sin(math.radians(a[1])) + math.sin(math.radians(b[1])))
                for a, b in zip(ring, ring[1:]))
    return abs(total) * 6371.0088 ** 2 / 2


def shorten(points, limit):
    """At most `limit` points: both ends, then whichever lies farthest from the line drawn so far."""
    if len(points) <= limit:
        return list(points)
    scale = math.cos(math.radians(points[0][1]))

    def farthest(i, j):
        """(-distance, i, index, j), for a heap"""
        (ax, ay), (bx, by) = points[i], points[j]
        dx, dy = (bx - ax) * scale, by - ay
        length = dx * dx + dy * dy
        best = (0, i, i, j)
        for k in range(i + 1, j):
            px, py = (points[k][0] - ax) * scale, points[k][1] - ay
            t = min(1, max(0, (px * dx + py * dy) / length)) if length else 0
            best = min(best, (-math.hypot(px - t * dx, py - t * dy), i, k, j))
        return best

    keep = {0, len(points) - 1}
    heap = [farthest(0, len(points) - 1)]
    while heap and len(keep) < limit:
        d, i, k, j = heapq.heappop(heap)
        if d == 0:
            break
        keep.add(k)
        heapq.heappush(heap, farthest(i, k))
        heapq.heappush(heap, farthest(k, j))
    return [points[k] for k in sorted(keep)]


def rounded(points):
    return [[round(lon, 5), round(lat, 5)] for lon, lat in points]


def decode(shape):
    """[(lon, lat)] of a Valhalla polyline (6 decimals)."""
    numbers, value, shift = [], 0, 0
    for c in shape:
        bits = ord(c) - 63
        value |= (bits & 0x1F) << shift
        shift += 5
        if bits < 0x20:
            numbers.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
    points, lat, lon = [], 0, 0
    for a, b in zip(numbers[::2], numbers[1::2]):
        lat, lon = lat + a, lon + b
        points.append((lon / 1e6, lat / 1e6))
    return points


# ---------- Services ----------

@contextmanager
def reading(addon):
    """The answer of a service may not have the expected shape."""
    try:
        yield
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        raise ServiceError(f"The answer of the {addon} add-on could not be read.", "unreadable", addon) from None


def read_error(body):
    """(message, error code) of a service, if it has them."""
    try:
        answer = json.loads(body)
        error = answer["error"]
        return ": " + clean(error["message"] if isinstance(error, dict) else error, 200), answer.get("error_code")
    except (KeyError, TypeError, ValueError):
        return "", None


def place(p):
    return {"name": clean(p["name"]) or None, "kind": clean(f"{p['category']}={p['type']}", 80),
            "address": clean(p["display_name"]), "country_code": clean(p.get("address", {}).get("country_code"), 2),
            "lat": float(p["lat"]), "lon": float(p["lon"])}


class Services:
    def __init__(self, env):
        self.urls = {addon: (env.get(name) or default).rstrip("/") for addon, (name, default) in ADDRESSES.items()}
        self.timeout = TIMEOUT

    def get(self, addon, path, **params):
        """Parsed JSON answer."""
        # Spaces as %20: Valhalla does not read a plus sign as one.
        url = f"{self.urls[addon]}{path}?{urllib.parse.urlencode(params, quote_via=urllib.parse.quote)}"
        deadline = time.monotonic() + self.timeout
        try:
            with OPENER.open(url, timeout=self.timeout) as r:
                body = b""
                while chunk := r.read1(65536):
                    body += chunk
                    require(len(body) <= MAX_BYTES, "The answer is too large. Ask for a smaller area or fewer results.",
                            "too_large", addon)
                    if time.monotonic() > deadline:
                        raise socket.timeout
        except urllib.error.HTTPError as e:
            with e:
                text, code = read_error(e.read(10_000))
                raise ServiceError(f"The {addon} add-on answered HTTP {e.code}{text}", "refused", addon, code or e.code) from None
        except (OSError, http.client.HTTPException) as e:
            if isinstance(e, socket.timeout) or isinstance(getattr(e, "reason", None), socket.timeout):
                raise ServiceError(f"The {addon} add-on took longer than {self.timeout} seconds. "
                                   "Try a smaller request, or again later.", "timeout", addon) from None
            compose = f"docker compose -f addons/{addon}/compose.yml"
            raise ServiceError(
                f"The {addon} add-on is not running or still preparing its data. Tell the user to start it with "
                f"`{compose} up -d` in the vn-basemap directory. The first start can take long: "
                f"`{compose} logs -f` shows the progress.", "off", addon) from None
        with reading(addon):
            return json.loads(body)

    def search_place(self, query, limit=5):
        query = clean(query, None)
        require(0 < len(query) <= MAX_QUERY, f"query must be 1 to {MAX_QUERY} characters.")
        require(1 <= limit <= MAX_PLACES, f"limit must be 1 to {MAX_PLACES}.")
        found = self.get("search", "/search", q=query, limit=limit, **SEARCH)
        with reading("search"):
            return {"results": [place(p) for p in found][:limit]}

    def reverse_geocode(self, lat, lon):
        check_position(lat, lon)
        found = self.get("search", "/reverse", lat=lat, lon=lon, **SEARCH)
        with reading("search"):
            return {"found": False} if "error" in found else {"found": True, **place(found)}

    def locate(self, lat, lon):
        check_position(lat, lon)
        found = self.get("gis", "/functions/locate/items.json", lon=lon, lat=lat)
        with reading("gis"):
            if not found["features"]:
                return {"found": False}
            p = found["features"][0]["properties"]
            return {"found": True, **{k: clean(p[k]) for k in ("commune", "province", "country")}}

    def nearby(self, lat, lon, tag, value="", radius_m=1000, limit=20, offset=0):
        check_position(lat, lon)
        require(re.fullmatch(r"[a-z][a-z_:]{0,39}", tag), "tag must be an OpenStreetMap key, such as amenity or shop.")
        require(re.fullmatch(r"[\w:;. -]{0,60}", value), "value must be an OpenStreetMap value, such as cafe, or empty.")
        require(1 <= radius_m <= MAX_RADIUS, f"radius_m must be 1 to {MAX_RADIUS}.")
        require(1 <= limit <= MAX_NEARBY, f"limit must be 1 to {MAX_NEARBY}.")
        found = self.get("gis", "/functions/nearby/items.json", lon=lon, lat=lat, radius=radius_m, tag=tag, value=value,
                         limit=limit + 1, **({"offset": offset} if offset else {}))
        with reading("gis"):
            results = []
            for f in found["features"]:
                p, (x, y) = f["properties"], f["geometry"]["coordinates"]
                results.append({"name": clean(p["name"]), "kind": f"{tag}={clean(p['kind'], 80)}",
                                "distance_m": round(p["distance"]), "lat": y, "lon": x})
            return {"results": results[:limit], "more": len(results) > limit}

    def population(self, lat, lon, radius_m=1000):
        check_position(lat, lon)
        require(1 <= radius_m <= MAX_POPULATION_RADIUS, f"radius_m must be 1 to {MAX_POPULATION_RADIUS}.")
        try:
            found = self.get("gis", "/functions/population/items.json", lon=lon, lat=lat, radius=radius_m)
        except ServiceError as e:
            if e.reason != 404:
                raise
            compose = "docker compose -f addons/gis/compose.yml"
            raise ServiceError("The population is not loaded. Tell the user to run, in the vn-basemap directory, "
                               f"`{compose} run --rm population` and then `{compose} restart features`.", "off", "gis") from None
        with reading("gis"):
            p = found["features"][0]["properties"]
            people = p["people"]
            if people is not None:  # two digits: the estimate is not good for more
                people = round(people, 2 - len(str(people)))
            return {"people": people, "year": p["year"], "area_km2": p["area_km2"], "share_without_data": p["no_data"],
                    "note": clean(p["note"])}

    def convert_address(self, address, geocode=True, limit=MAX_CANDIDATES):
        # A line break separates the parts of an address like a comma.
        address = ", ".join(filter(None, (clean(line, None) for line in address.splitlines())))
        require(0 < len(address) <= MAX_QUERY, f"address must be 1 to {MAX_QUERY} characters.")
        found = self.get("address", "/convert", q=address, **({} if geocode else {"geocode": 0}))
        with reading("address"):
            status, candidates = found["status"], found["candidates"]
            if status not in SETTLED + OPEN:
                raise ValueError(status)
            fields = ("address", "commune", "commune_code", "province", "province_code", "part", "old")
            return {"status": status, "address": clean(found["address"]) if status in SETTLED else None,
                    "note": clean(found["note"]), "candidates_total": len(candidates),
                    "candidates": [{k: clean(c[k]) for k in fields} for c in candidates[:limit]]}

    def ask_routing(self, action, **body):
        return self.get("routing", f"/{action}", json=json.dumps(body))

    def route(self, from_lat, from_lon, to_lat, to_lon, mode="auto", language="vi-VN"):
        check_position(from_lat, from_lon, "from_")
        check_position(to_lat, to_lon, "to_")
        require(mode in MODES, f"mode must be one of {', '.join(MODES)}.")
        require(language in LANGUAGES, f"language must be one of {', '.join(LANGUAGES)}.")
        found = self.ask_routing("route", locations=[{"lat": from_lat, "lon": from_lon}, {"lat": to_lat, "lon": to_lon}],
                                 costing=mode, language=language, units="kilometers")
        with reading("routing"):
            summary, leg = found["trip"]["summary"], found["trip"]["legs"][0]
            line = decode(leg["shape"])
            steps = [{"number": i, "instruction": clean(m["instruction"]), "distance_m": round(m["length"] * 1000)}
                     for i, m in enumerate(leg["maneuvers"], 1)]
            total = len(steps)
            if total > MAX_STEPS:  # both ends of the journey, and the longest steps between them
                middle = sorted(steps[5:-5], key=lambda s: -s["distance_m"])[:MAX_STEPS - 10]
                steps = steps[:5] + sorted(middle, key=lambda s: s["number"]) + steps[-5:]
            return {"distance_km": round(summary["length"], 2), "duration_min": round(summary["time"] / 60), "mode": mode,
                    "has_toll": bool(summary.get("has_toll")), "has_ferry": bool(summary.get("has_ferry")),
                    "start_to_road_m": round(distance((from_lon, from_lat), line[0])),
                    "end_to_road_m": round(distance(line[-1], (to_lon, to_lat))),
                    "steps_total": total, "steps": steps, "line": rounded(shorten(line, MAX_LINE))}

    def isochrone(self, lat, lon, minutes=15, mode="auto"):
        check_position(lat, lon)
        require(1 <= minutes <= MAX_MINUTES, f"minutes must be 1 to {MAX_MINUTES}.")
        require(mode in MODES, f"mode must be one of {', '.join(MODES)}.")
        found = self.ask_routing("isochrone", locations=[{"lat": lat, "lon": lon}], costing=mode, polygons=True,
                                 contours=[{"time": minutes}])
        with reading("routing"):
            geometry = found["features"][0]["geometry"] if found["features"] else {"type": "Polygon", "coordinates": []}
            polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
            polygons = [p for p in polygons if p]
            require(polygons, "There is nothing to reach from here in that time.")
            outer = max((p[0] for p in polygons), key=area)
            xs, ys = zip(*(point for p in polygons for point in p[0]))
            return {"minutes": minutes, "mode": mode,
                    "area_km2": round(sum(area(p[0]) - sum(map(area, p[1:])) for p in polygons), 2),
                    "bbox": rounded([(min(xs), min(ys))])[0] + rounded([(max(xs), max(ys))])[0],
                    "polygon": {"type": "Polygon", "coordinates": [rounded(shorten(outer, MAX_RING))]}}
