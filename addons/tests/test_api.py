"""The API against stand-ins for the add-ons. Needs Python only, and Node for two of the checks.

    python3 -m unittest addons/tests/test_api.py
    python3 addons/tests/test_api.py --serve 8092    the API in front of the stand-ins, for check_api_page.mjs

The answers of the stand-ins have the shape of Nominatim 5.3.3, Valhalla 3.9.3 and pg_featureserv. Addresses are converted
by the add-on itself. Every answer of the API in this file is checked against openapi.json.
"""
import contextlib
import http.client
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..", "..")
sys.path[:0] = [HERE, os.path.join(HERE, "..", "api")]
import api  # noqa: E402
import convert  # noqa: E402
import geocode  # noqa: E402
import operations  # noqa: E402
import schema  # noqa: E402
import services  # noqa: E402
import units  # noqa: E402
import vn2000  # noqa: E402
from check_services import labels, open_sea  # noqa: E402

# Other add-ons have a server.py too.
_spec = importlib.util.spec_from_file_location("address_server", os.path.join(HERE, "..", "address", "server.py"))
address_server = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(address_server)

SPEC = json.loads(api.read_file("openapi.json"))
SCHEMAS = schema.Schemas(SPEC)
OPERATIONS = {o["operationId"]: (path, method, o) for path, methods in SPEC["paths"].items() for method, o in methods.items()}
PROVINCE = {"hoang-sa": {"code": "48", "name": "Thành phố Đà Nẵng"}, "truong-sa": {"code": "56", "name": "Tỉnh Khánh Hòa"}}
COMMUNE = {"hoang-sa": {"code": "20333", "name": "Đặc khu Hoàng Sa"}, "truong-sa": {"code": "22736", "name": "Đặc khu Trường Sa"}}
VIETNAM = {"code": "VN", "name": "Việt Nam"}
SEA = [(g, lon, lat) for _, g, lon, lat in labels("island")] + open_sea()


def encode(points):
    """Polyline with 6 decimals, as in the `shape` of a Valhalla leg."""
    text, last = "", (0, 0)
    for lon, lat in points:
        now = (round(lat * 1e6), round(lon * 1e6))
        for a, b in zip(now, last):
            v = (a - b) << 1
            v = ~v if v < 0 else v
            while v >= 0x20:
                text += chr((0x20 | v & 0x1F) + 63)
                v >>= 5
            text += chr(v + 63)
        last = now
    return text


def nominatim(lon, lat, name, display_name, category="place", kind="island", code="vn"):
    return {"place_id": 100, "licence": "Data © OpenStreetMap contributors", "osm_type": "node", "osm_id": 1, "lat": f"{lat:.7f}",
            "lon": f"{lon:.7f}", "category": category, "type": kind, "place_rank": 17, "importance": 0.1, "addresstype": kind,
            "name": name, "display_name": display_name, "address": {"country": "Việt Nam", "country_code": code},
            "boundingbox": [f"{lat - .05:.7f}", f"{lat + .05:.7f}", f"{lon - .05:.7f}", f"{lon + .05:.7f}"]}


def island_of(name):
    # As the real add-on writes them: with the short name of Khanh Hoa, and without the commune of some islands.
    for label, group, lon, lat in labels("island"):
        if label == name:
            where = "Thành phố Đà Nẵng" if group == "hoang-sa" else "Đặc khu Trường Sa, Khánh Hòa"
            return [nominatim(lon, lat, name, f"{name}, {where}, Việt Nam")]
    return []


def answer(path, q):
    """(status, body) of whichever service has this path."""
    body = json.loads(q["json"]) if "json" in q else {}
    if path == "/status":
        return 200, {"status": 0, "message": "OK"} if q.get("format") else {"version": "3.9.3", "available_actions": []}
    if path == "/search":
        if q["q"] == "Hà Nội":
            return 200, [nominatim(105.8525, 21.0283334, "Hà Nội", "Hà Nội, Việt Nam", "boundary", "administrative")] * int(q["limit"])
        return 200, island_of(q["q"])[:int(q["limit"])]
    if path == "/reverse":
        lon, lat = float(q["lon"]), float(q["lat"])
        if lon > 110.9:
            where = "Đặc khu Hoàng Sa, Thành phố Đà Nẵng" if lat > 14 else "Đặc khu Trường Sa, Khánh Hòa"
            return 200, nominatim(lon, lat, where.split(",")[0], f"{where}, Việt Nam", "boundary", "administrative")
        if lon > 109:
            return 200, {"error": "Unable to geocode"}
        return 200, nominatim(lon, lat, "Phố Lê Thái Tổ", "Phố Lê Thái Tổ, Tổ dân phố Hàng Trống 1, Phường Hoàn Kiếm, Hà Nội, 11024, "
                              "Việt Nam", "highway", "secondary")
    if path == "/functions/locate/items.json":
        lon, lat = float(q["lon"]), float(q["lat"])
        group = "hoang-sa" if lat > 14 else "truong-sa"
        found = {"commune": COMMUNE[group]["name"], "commune_type": "Đặc khu", "province": PROVINCE[group]["name"], "country": "Việt Nam"}
        return 200, {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": found}] if lon > 110.9 else []}
    if path == "/functions/nearby/items.json":
        points = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [105.8525 + i / 1e4, 21.0288]},
                   "properties": {"osm_id": str(i), "name": f"Quán {i}" if i % 2 else None, "kind": q["value"] or "cafe", "distance": i * 10.4}}
                  for i in range(12)]
        first = int(q.get("offset", 0))
        return 200, {"type": "FeatureCollection", "features": points[first:first + int(q["limit"])]}
    if path == "/route":
        a, b = [(p["lon"], p["lat"]) for p in body["locations"]]
        if a[0] > 110.9:
            return 400, {"error_code": 171, "error": "No suitable edges near location", "status_code": 400, "status": "Bad Request"}
        if b[1] - a[1] > 5:
            return 400, {"error_code": 154, "error": "Path distance exceeds the max distance limit: 500000 meters", "status_code": 400}
        line = [a, (108.22, 16.06), b]
        maneuvers = [{"type": 1, "instruction": "Lái xe về hướng đông trên Hùng Vương.", "length": 2.013, "time": 200.4, "begin_shape_index": 0, "end_shape_index": 2},
                     {"type": 4, "instruction": "Bạn đã đến nơi.", "length": 0.0, "time": 0.0, "begin_shape_index": 2, "end_shape_index": 2}]
        return 200, {"trip": {"locations": [], "legs": [{"maneuvers": maneuvers, "summary": {}, "shape": encode(line)}],
                              "summary": {"has_toll": False, "has_ferry": True, "length": 6.2514, "time": 780.7}, "status": 0,
                              "units": "kilometers", "language": body["language"]}}
    if path == "/isochrone":
        x, y = body["locations"][0]["lon"], body["locations"][0]["lat"]
        ring = [[x - .1, y - .1], [x + .1, y - .1], [x + .1, y + .1], [x - .1, y + .1], [x - .1, y - .1]]
        hole = [[x - .01, y - .01], [x - .01, y + .01], [x + .01, y + .01], [x - .01, y - .01]]
        return 200, {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"contour": body["contours"][0]["time"]},
                                                                "geometry": {"type": "Polygon", "coordinates": [ring, hole]}}]}
    if path == "/sources_to_targets":
        def cell(i, j):
            far = body["targets"][j]["lon"] > 110.9
            return {"from_index": i, "to_index": j, "distance": None if far else 6.25 * (j + 1), "time": None if far else 780}
        return 200, {"units": "kilometers", "sources_to_targets": [[cell(i, j) for j in range(len(body["targets"]))] for i in range(len(body["sources"]))]}
    return 404, {"error": "Not found"}


class StandIn(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        q = dict(parse_qsl(url.query, keep_blank_values=True))
        self.server.asked.append((url.path, q))
        status, body = (self.server.replace or answer)(url.path, q)
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        with contextlib.suppress(OSError):
            self.wfile.write(data)

    def log_message(self, *args):
        pass


def start(server):
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


class ApiTest(unittest.TestCase):
    """Starts the stand-ins once and keeps what the API prints in `self.printed`."""
    listen = ("127.0.0.1", 0)

    @classmethod
    def setUpClass(cls):
        cls.stand_in = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
        cls.converter = ThreadingHTTPServer(("127.0.0.1", 0), address_server.handler(CONVERTER, geocode.Locator("", "")))
        url, address = start(cls.stand_in), start(cls.converter)
        cls.stand_in.asked, cls.stand_in.replace = [], None
        cls.api = api.Api({"SEARCH_URL": url, "GIS_URL": url, "ROUTING_URL": url, "ADDRESS_URL": address})
        cls.server = api.Server(cls.listen, api.handler(cls.api))
        cls.url = start(cls.server)
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        for server in (cls.server, cls.stand_in, cls.converter):
            server.shutdown()
            server.server_close()

    def setUp(self):
        self.stand_in.asked, self.stand_in.replace = [], None
        self.api.operations.status = None
        self.printed = io.StringIO()
        output = contextlib.redirect_stdout(self.printed)
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def request(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        self.addCleanup(c.close)
        c.request(method, path, body, headers or {})
        r = c.getresponse()
        r.text = r.read()
        return r

    def ask(self, operation, body=None, status=200, **parameters):
        """The answer, checked against openapi.json."""
        path, method, o = OPERATIONS[operation]
        for name in re.findall(r"{(\w+)}", path):
            path = path.replace("{%s}" % name, quote(parameters.pop(name)))
        if parameters:
            path += "?" + urlencode(parameters, quote_via=quote)
        r = self.request(method.upper(), path, body and json.dumps(body).encode(), {"Content-Type": "application/json"} if body else {})
        self.assertEqual(r.status, status, r.text)
        response = SCHEMAS.resolve(o["responses"].get(str(status)) or o["responses"]["default"])["content"]
        self.assertEqual(r.getheader("Content-Type"), next(iter(response)))
        got = json.loads(r.text)
        self.assertEqual(SCHEMAS.errors(got, next(iter(response.values()))["schema"], strict=True), [])
        if status >= 400:
            self.assertEqual((got["status"], SPEC["x-problem-codes"][got["code"]]["status"]), (status, status))
        return got

    def example(self, operation, **changes):
        """(status, answer) with the values of openapi.json."""
        o = OPERATIONS[operation][2]
        parameters = {p["name"]: str(p["example"]).lower() if p["example"] in (True, False) else p["example"] for p in o.get("parameters", ())}
        body = o["requestBody"]["content"]["application/json"]["example"] if "requestBody" in o else None
        return self.ask(operation, body, **{**parameters, **changes})


def setUpModule():
    global CONVERTER
    CONVERTER = convert.Converter()


class Specification(unittest.TestCase):
    def test_everything_in_it_is_well_formed(self):
        for name, (path, method, o) in OPERATIONS.items():
            with self.subTest(name):
                self.assertTrue(callable(getattr(operations.Operations, name)))
                self.assertTrue(path.startswith("/v1/") and o["summary"] and o["description"] and method in ("get", "post"))
                self.assertEqual(set(o["responses"]), {"200", "default"})
                for p in o.get("parameters", ()):
                    self.assertEqual(SCHEMAS.errors(p["example"], p["schema"], strict=True), [], p["name"])
                    self.assertTrue(p["description"] and p["in"] in ("query", "path"))
                    self.assertTrue(p.get("required") or "default" in SCHEMAS.resolve(p["schema"]), p["name"])
                contents = [o["responses"]["200"]["content"]["application/json"]]
                contents += [o["requestBody"]["content"]["application/json"]] if "requestBody" in o else []
                for content in contents:
                    if "example" in content:
                        self.assertEqual(SCHEMAS.errors(content["example"], content["schema"], strict=True), [])
                if "requestBody" in o:
                    self.assertIn("example", contents[1])
        problem = SPEC["components"]["responses"]["Problem"]["content"]["application/problem+json"]
        self.assertEqual(SCHEMAS.errors(problem["example"], problem["schema"], strict=True), [])

    def test_every_reference_and_keyword_is_known(self):
        used = set()

        def walk(node):
            if isinstance(node, dict):
                if "$ref" in node:
                    used.add(node["$ref"].split("/")[-1])
                    SCHEMAS.resolve(node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(SPEC)
        self.assertEqual(used, SPEC["components"]["schemas"].keys() | SPEC["components"]["responses"].keys())

        def keywords(node):
            for keyword, rule in SCHEMAS.resolve(node).items():
                self.assertTrue(keyword in schema.SILENT or hasattr(SCHEMAS, "check_" + keyword), keyword)
                for child in rule.values() if keyword == "properties" else rule if keyword == "oneOf" else [rule] if keyword == "items" else []:
                    keywords(child)
        for node in SPEC["components"]["schemas"].values():
            keywords(node)

    def test_problem_codes(self):
        source = api.read_file("api.py").decode() + api.read_file("operations.py").decode()
        used = set(re.findall(r'Problem\("(\w+)"', source))
        # Those of the gateway are in its nginx.conf: gateway.test.mjs compares them.
        self.assertEqual(used, SPEC["x-problem-codes"].keys() - {"unauthorized", "forbidden", "rate_limited"})

    def test_limits_are_those_of_the_shared_code(self):
        def rule(operation, name):
            return SCHEMAS.resolve(next(p for p in OPERATIONS[operation][2]["parameters"] if p["name"] == name)["schema"])
        area = [SPEC["components"]["schemas"][name][limit] for name in ("Longitude", "Latitude") for limit in ("minimum", "maximum")]
        self.assertEqual(area, [services.WEST, services.EAST, services.SOUTH, services.NORTH])
        self.assertEqual(rule("find_nearby", "radius_m")["maximum"], services.MAX_RADIUS)
        self.assertEqual(rule("find_nearby", "limit")["maximum"], services.MAX_NEARBY)
        self.assertEqual(rule("get_isochrone", "duration_s")["maximum"], services.MAX_MINUTES * 60)
        self.assertEqual(rule("convert_address", "address")["maxLength"], services.MAX_QUERY)
        self.assertEqual(rule("get_route", "mode")["enum"], list(operations.MODES))
        self.assertEqual(rule("get_route", "language")["enum"], list(operations.LANGUAGES))
        self.assertEqual(set(operations.MODES.values()), set(services.MODES))
        self.assertEqual(set(operations.PARTS), {None, *convert.PARTS.values()})
        self.assertEqual(set(operations.PARTS.values()), set(SPEC["components"]["schemas"]["CurrentAddress"]["properties"]["part"]["enum"]))
        self.assertEqual(set(SPEC["components"]["schemas"]["ConvertedAddress"]["properties"]["status"]["enum"]), set(services.SETTLED + services.OPEN))

    def test_the_page_presents_every_operation(self):
        page = api.read_file("www/app.mjs").decode()
        titles = re.findall(r"^  (\w+): \['", page, re.M)
        self.assertEqual(sorted(titles), sorted(OPERATIONS))
        self.assertNotRegex(page + api.read_file("www/index.html").decode() + api.read_file("www/style.css").decode(),
                            r"(src|href)=\"(https?:)?//[^\"]+\.(js|css|png)|import .*https?:|url\(")


class Schema(unittest.TestCase):
    def errors(self, value, rule, **kwargs):
        return schema.Schemas({}).errors(value, rule, **kwargs)

    def test_rules(self):
        for rule, good, bad in (
                ({"type": "integer"}, [1, -2, 3.0], [1.5, "1", True, None, float("nan"), float("inf")]),
                ({"type": "number", "minimum": 1, "maximum": 2}, [1, 1.5, 2], [0.99, 2.01, float("nan")]),
                ({"type": ["string", "null"], "maxLength": 2, "minLength": 1}, [None, "ab"], ["", "abc", 1]),
                ({"type": "string", "pattern": "^a+$"}, ["aa"], ["b", "aa\n", "\naa"]),
                ({"type": "integer", "enum": [1, 6]}, [6], [True, 2]),
                ({"const": "x"}, ["x"], ["y"]),
                ({"type": "array", "items": {"type": "boolean"}, "minItems": 1, "maxItems": 2}, [[True]], [[], [1], [True] * 3, {}]),
                ({"oneOf": [{"type": "string"}, {"type": "null"}]}, ["a", None], [1]),
                ({"type": "object", "required": ["a"], "properties": {"a": {"type": "string"}}}, [{"a": "b", "c": 1}], [{}, {"a": 1}, []]),
                ({"type": "object", "properties": {"a": {}}, "additionalProperties": False}, [{}, {"a": 1}], [{"b": 1}])):
            for value in good:
                self.assertEqual(self.errors(value, rule), [], (rule, value))
            for value in bad:
                self.assertTrue(self.errors(value, rule), (rule, value))

    def test_where(self):
        rule = {"type": "array", "items": {"type": "object", "properties": {"lon": {"type": "number"}}}}
        self.assertEqual(self.errors([{"lon": 1}, {"lon": "x"}], rule), [("1/lon", "must be number")])
        self.assertTrue(self.errors([{"other": 1}], rule, strict=True))

    def test_unknown_rules_are_not_skipped(self):
        with self.assertRaises(ValueError):
            self.errors(1, {"multipleOf": 2})

    def test_parameters(self):
        parse = schema.Schemas({}).parse
        self.assertEqual([parse(text, {"type": "number"}) for text in ("1", "-1.5", "1e9", "nan", "1_0", " 1", "١")],
                         [1.0, -1.5, "1e9", "nan", "1_0", " 1", "١"])
        self.assertEqual([parse(text, {"type": "integer"}) for text in ("1", "1.0", "")], [1, "1.0", ""])
        self.assertEqual([parse(text, {"type": "boolean"}) for text in ("true", "1")], [True, "1"])


class UnitNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.units = units.Units()

    def test_the_same_as_in_the_address_add_on(self):
        listed = {c["code"]: (c["name"], p["name"]) for p in self.units.provinces for c in self.units.communes[p["code"]]}
        self.assertEqual(listed, {c.code: (c.name, c.province.name) for c in CONVERTER.communes.values()})
        self.assertEqual((len(self.units.provinces), len(listed)), (34, 3321))
        self.assertLessEqual(max(map(len, self.units.communes.values())), 200)

    def test_changes_count_from_their_date(self):
        before, after = units.Units("2025-07-01"), units.Units("2026-12-01")
        self.assertEqual([u.province("Bắc Ninh")["name"] for u in (before, after)], ["Tỉnh Bắc Ninh", "Thành phố Bắc Ninh"])

    def test_every_name_leads_to_its_code(self):
        for p in self.units.provinces:
            self.assertEqual(self.units.province(p["name"]), p)
            for c in self.units.communes[p["code"]]:
                self.assertEqual(self.units.named(c["name"], p["name"]), (c, p))

    def test_names_written_in_another_way(self):
        khanh_hoa = PROVINCE["truong-sa"]
        self.assertEqual([self.units.province(n) for n in ("Khánh Hòa", "Tỉnh Khánh Hoà", "Thành phố Khánh Hòa")], [khanh_hoa] * 3)
        self.assertIsNone(self.units.province("Phố Hà Nội"))
        bac_ninh = self.units.province("Bắc Ninh")
        self.assertEqual(self.units.commune("Xã Yên Phong", bac_ninh), {"code": "09193", "name": "Phường Yên Phong"})  # until 2026-09-20
        self.assertEqual(self.units.named("Xã Không Có", "Bắc Ninh"), ({"code": None, "name": "Xã Không Có"}, bac_ninh))
        self.assertEqual(self.units.named(None, "Bắc Ninh"), (None, bac_ninh))
        self.assertIsNone(self.units.commune("Yên Phong", bac_ninh))  # may be a street or a hamlet
        # Only the accents tell them apart.
        ba_to = [self.units.commune(name, self.units.province("Quảng Ngãi"))["name"] for name in ("Xã Ba Tơ", "Xã Ba Tô")]
        self.assertEqual(ba_to, ["Xã Ba Tơ", "Xã Ba Tô"])

    def test_units_in_an_address(self):
        for address, commune, province in (  # from the search add-on
                ("Phố Lê Thái Tổ, Tổ dân phố Hàng Trống 1, Phường Hoàn Kiếm, Hà Nội, 11024, Việt Nam", "Phường Hoàn Kiếm", "Thành phố Hà Nội"),
                ("Đường Lê Thánh Tôn, Khu phố 3, Phường Sài Gòn, Thành phố Hồ Chí Minh, 71016, Việt Nam", "Phường Sài Gòn", "Thành phố Hồ Chí Minh"),
                ("Đảo Phú Lâm, Thành phố Đà Nẵng, Việt Nam", None, "Thành phố Đà Nẵng"),
                ("Quần đảo Trường Sa, Đặc khu Trường Sa, Khánh Hòa, Việt Nam", "Đặc khu Trường Sa", "Tỉnh Khánh Hòa"),
                ("Hà Nội, Hà Nội, Việt Nam", None, "Thành phố Hà Nội"), ("Việt Nam", None, None)):
            found = self.units.in_address(address)
            self.assertEqual([u and u["name"] for u in found], [commune, province], address)


class Vn2000(unittest.TestCase):
    # Computed by Esri's geometry service, see vn2000.test.mjs.
    REFERENCE = [
        (105.8525, 21.0288, 105, 3, 2326377.58164, 588415.05438), (105.8525, 21.0288, 105, 6, 2325679.59857, 588388.52721),
        (103.46, 22.39, 103, 3, 2476915.80391, 547168.77924), (106.7009, 10.7769, 105.75, 3, 1191942.30496, 603797.26074),
        (112.339, 16.834, 107.75, 3, 1867548.55246, 989285.32493), (112.339, 16.834, 111, 6, 1861790.18220, 642469.73173),
        (111.92, 8.645, 108.25, 3, 957952.93549, 903962.40855)]

    def test_reference_values(self):
        for lon, lat, meridian, width, x, y in self.REFERENCE:
            found = vn2000.from_wgs84(lon, lat, meridian, width)
            self.assertLess(max(abs(found[0] - x), abs(found[1] - y)), 0.001)
            back = vn2000.to_wgs84(x, y, meridian, width)
            self.assertLess(max(abs(back[0] - lon), abs(back[1] - lat)), 2e-8)

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_the_same_as_on_the_demo_page(self):
        points = [(lon / 2, lat, meridian, width) for lon in range(202, 237, 3) for lat in range(5, 24, 3)
                  for meridian, width in ((103, 3), (108.25, 3), (111, 6))]
        script = f"""import {{ toVn2000 }} from {json.dumps(os.path.join(REPO, "addons/demo/www/vn2000.mjs"))}
        console.log(JSON.stringify({json.dumps(points)}.map(([lon, lat, m, w]) => toVn2000([lon, lat], m, w))))"""
        other = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], stdout=subprocess.PIPE, check=True).stdout)
        for point, theirs in zip(points, other):
            x, y = vn2000.from_wgs84(*point)
            self.assertLess(max(abs(x - theirs["x"]), abs(y - theirs["y"])), 1e-5, point)


class Answers(ApiTest):
    def test_every_operation_answers_its_example(self):
        for name in OPERATIONS:
            with self.subTest(name):
                self.example(name)

    def test_examples_are_true(self):
        """Those that need no other software. check_api.py compares the others with the real add-ons."""
        for name in ("locate", "convert_address", "convert_addresses", "vn2000_to_wgs84", "wgs84_to_vn2000", "list_provinces",
                     "list_communes", "get_status"):
            with self.subTest(name):
                self.assertEqual(self.example(name), OPERATIONS[name][2]["responses"]["200"]["content"]["application/json"]["example"])

    def test_places(self):
        found = self.ask("search_places", q="Đảo Phú Lâm", limit=3)
        self.assertEqual(found, {"items": [{
            "name": "Đảo Phú Lâm", "category": "place=island", "address": "Đảo Phú Lâm, Thành phố Đà Nẵng, Việt Nam",
            "lon": 112.339, "lat": 16.834, "bbox": [112.289, 16.784, 112.389, 16.884], "commune": None,
            "province": PROVINCE["hoang-sa"], "country": VIETNAM}], "more": False})
        self.assertEqual(self.stand_in.asked, [("/search", {"q": "Đảo Phú Lâm", "limit": "4", "format": "jsonv2", "addressdetails": "1", "accept-language": "vi"})])
        found = self.ask("search_places", q="Hà Nội", limit=2)
        self.assertEqual((len(found["items"]), found["more"]), (2, True))
        self.assertEqual(self.ask("search_places", q="xyz"), {"items": [], "more": False})

    def test_hoang_sa_and_truong_sa(self):
        self.assertGreater(len(SEA), 50)
        for group, lon, lat in SEA:
            self.assertEqual(self.ask("locate", lon=lon, lat=lat),
                             {"commune": COMMUNE[group], "province": PROVINCE[group], "country": VIETNAM})
            place = self.ask("get_address", lon=lon, lat=lat)["place"]
            self.assertEqual((place["commune"], place["province"], place["country"]), (COMMUNE[group], PROVINCE[group], VIETNAM))
        for name, group, lon, lat in labels("island"):
            found = self.ask("search_places", q=name)["items"][0]
            self.assertEqual((found["province"], found["country"], found["lon"], found["lat"]), (PROVINCE[group], VIETNAM, lon, lat))
        for group in PROVINCE:
            found = self.ask("list_communes", code=PROVINCE[group]["code"])["items"]
            self.assertIn(COMMUNE[group], found)
        for old, group in (("Huyện Hoàng Sa, Đà Nẵng", "hoang-sa"), ("Xã Song Tử Tây, Huyện Trường Sa, Khánh Hòa", "truong-sa")):
            result = self.ask("convert_address", address=old)["result"]
            self.assertEqual((result["commune"], result["province"]), (COMMUNE[group], PROVINCE[group]))

    def test_outside(self):
        self.assertEqual(self.ask("locate", lon=102.6, lat=17.97), {"commune": None, "province": None, "country": None})
        self.assertEqual(self.ask("get_address", lon=109.51, lat=18.25), {"place": None})

    def test_nearby_in_pages(self):
        first = self.ask("find_nearby", lon=105.8525, lat=21.0288, category="amenity=cafe", limit=5)
        self.assertEqual(first["items"][:2], [
            {"name": None, "category": "amenity=cafe", "lon": 105.8525, "lat": 21.0288, "distance_m": 0},
            {"name": "Quán 1", "category": "amenity=cafe", "lon": 105.8526, "lat": 21.0288, "distance_m": 10}])
        self.assertEqual(self.stand_in.asked[-1][1], {"lon": "105.8525", "lat": "21.0288", "radius": "1000", "tag": "amenity", "value": "cafe", "limit": "6"})
        rest = [self.ask("find_nearby", lon=105.8525, lat=21.0288, category="amenity", limit=5, offset=n) for n in (5, 10)]
        self.assertEqual([p["more"] for p in (first, *rest)], [True, True, False])
        self.assertEqual([i["distance_m"] for p in (first, *rest) for i in p["items"]], [round(i * 10.4) for i in range(12)])

    def test_route(self):
        found = self.ask("get_route", from_lon=108.2022, from_lat=16.0544, to_lon=108.2478, to_lat=16.061, mode="motorbike", language="en")
        self.assertEqual(found, {
            "mode": "motorbike", "distance_m": 6251, "duration_s": 781, "has_toll": False, "has_ferry": True, "start_gap_m": 0, "end_gap_m": 0,
            "steps": [{"instruction": "Lái xe về hướng đông trên Hùng Vương.", "distance_m": 2013, "duration_s": 200, "geometry_index": 0},
                      {"instruction": "Bạn đã đến nơi.", "distance_m": 0, "duration_s": 0, "geometry_index": 2}],
            "geometry": {"type": "LineString", "coordinates": [[108.2022, 16.0544], [108.22, 16.06], [108.2478, 16.061]]},
            "bbox": [108.2022, 16.0544, 108.2478, 16.061]})
        asked = json.loads(self.stand_in.asked[-1][1]["json"])
        self.assertEqual((asked["costing"], asked["language"]), ("motor_scooter", "en-US"))

    def test_isochrone(self):
        found = self.example("get_isochrone", duration_s=90)
        self.assertEqual((found["geometry"]["type"], len(found["geometry"]["coordinates"][0])), ("MultiPolygon", 2))
        self.assertEqual(found["bbox"], [108.1022, 15.9544, 108.3022, 16.1544])
        full = (0.2 * 111.195) ** 2 * 0.961
        self.assertAlmostEqual(found["area_km2"], full * (1 - 0.005), delta=full / 1000)
        self.assertEqual(json.loads(self.stand_in.asked[-1][1]["json"])["contours"], [{"time": 1.5}])
        self.stand_in.replace = lambda *_: (200, {"type": "FeatureCollection", "features": []})
        self.assertEqual(self.example("get_isochrone", status=422)["code"], "no_route")

    def test_matrix(self):
        a, b, island = {"lon": 108.2, "lat": 16}, {"lon": 108.3, "lat": 16}, {"lon": 111.92, "lat": 8.645}
        found = self.ask("get_matrix", {"origins": [a, b], "destinations": [a, b, island]})
        self.assertEqual(found, {"mode": "car", "distances_m": [[6250, 12500, None]] * 2, "durations_s": [[780, 780, None]] * 2})
        self.ask("get_matrix", {"origins": [a] * 50, "destinations": [b] * 50, "mode": "foot"})
        self.stand_in.replace = lambda *_: (200, {"sources_to_targets": [[]]})
        self.assertEqual(self.ask("get_matrix", {"origins": [a], "destinations": [b]}, 502)["code"], "addon_error")

    def test_no_way(self):
        found = self.ask("get_route", status=422, from_lon=111.92, from_lat=8.645, to_lon=108.2, to_lat=16)
        self.assertEqual(found["code"], "no_route")
        found = self.ask("get_route", status=422, from_lon=106, from_lat=10, to_lon=106, to_lat=21, mode="motorbike")
        self.assertEqual(found["code"], "too_far")

    def test_addresses_are_never_chosen(self):
        found = self.ask("convert_address", address="Phường Đa Kao, Quận 1, TP.HCM")
        self.assertEqual((found["status"], found["result"], [c["part"] for c in found["candidates"]]), ("ambiguous", None, ["part"] * 2))
        found = self.ask("convert_address", address="Xã Tân Thành")
        self.assertEqual(len(found["candidates"]), len(CONVERTER.convert("Xã Tân Thành")["candidates"]))
        self.assertEqual(self.ask("convert_address", address="Paris, France"), {
            "input": "Paris, France", "status": "not_found", "result": None, "candidates": [], "note": "Không nhận ra đơn vị hành chính."})
        parts = {c["part"] for c in self.ask("convert_address", address="Xã Đặng Xá, Huyện Gia Lâm, Hà Nội")["candidates"]}
        self.assertEqual(parts, {"all_residents", "land_only"})

    def test_list_of_addresses(self):
        texts = ["Phường Sài Gòn, TP.HCM", "Phường Đa Kao, Quận 1, TP.HCM", "?", "12 Lê Lợi\nP. Bến Nghé, Q1, TP.HCM"] * 25
        found = self.ask("convert_addresses", {"addresses": texts})
        self.assertEqual([c["input"] for c in found["items"]], texts)
        self.assertEqual([c["status"] for c in found["items"]], ["already_new", "ambiguous", "not_found", "exact"] * 25)

    def test_units_in_pages(self):
        everything = self.ask("list_provinces")
        self.assertEqual((len(everything["items"]), everything["more"]), (34, False))
        self.assertEqual(self.ask("list_provinces", limit=4, offset=30), {"items": everything["items"][30:], "more": False})
        self.assertEqual(self.ask("list_communes", status=404, code="99")["code"], "not_found")

    def test_text_written_by_strangers(self):
        self.stand_in.replace = lambda *_: (200, [nominatim(108, 16, "Quán\n‮​ Ngon\x1b[0m", "Quán, Hà Nội, Việt Nam")])
        self.assertEqual(self.ask("search_places", q="quán")["items"][0]["name"], "Quán Ngon [0m")


class Off(ApiTest):
    """One add-on after the other is not running."""

    def test_it_is_named_and_the_others_go_on(self):
        for off in ("search", "gis", "routing", "address"):
            with self.subTest(off):
                running = self.api.operations.services.urls[off]
                urls = [self.api.operations.services.urls, self.api.operations.quick.urls]
                nowhere = closed_port()
                self.api.operations.status = None
                for u in urls:
                    u[off] = nowhere
                try:
                    for name, (_, _, o) in OPERATIONS.items():
                        if o.get("x-addon") != off:
                            self.example(name)
                            continue
                        found = self.example(name, status=503)
                        self.assertEqual((found["code"], found["addon"]), ("addon_unavailable", off))
                        self.assertIn(f"addons/{off}/compose.yml", found["detail"])
                    status = {a["name"]: a["running"] for a in self.ask("get_status")["addons"]}
                    self.assertEqual(status, {a: a != off for a in ("search", "gis", "routing", "address")})
                finally:
                    for u in urls:
                        u[off] = running


class Faults(ApiTest):
    def test_questions_that_are_refused(self):
        at = {"lon": 105.85, "lat": 21.03}
        for operation, parameters, field in (
                ("locate", {"lon": 105.85}, "lat"), ("locate", {**at, "lng": 1}, "lng"), ("locate", {"lon": 21.03, "lat": 105.85}, "lon"),
                ("locate", {"lon": "nan", "lat": 21}, "lon"), ("locate", {"lon": "105,85", "lat": 21}, "lon"),
                ("find_nearby", at, "category"), ("find_nearby", {**at, "category": "x'; DROP TABLE x"}, "category"),
                ("find_nearby", {**at, "category": "shop", "radius_m": 20001}, "radius_m"), ("find_nearby", {**at, "category": "shop", "limit": 51}, "limit"),
                ("find_nearby", {**at, "category": "shop", "limit": 0}, "limit"), ("find_nearby", {**at, "category": "shop", "offset": -1}, "offset"),
                ("search_places", {"q": ""}, "q"), ("search_places", {"q": " ​ "}, "q"), ("search_places", {"q": "a" * 201}, "q"),
                ("get_isochrone", {**at, "mode": "auto"}, "mode"), ("get_isochrone", {**at, "duration_s": 7201}, "duration_s"),
                ("convert_address", {"address": "Huế", "geocode": "yes"}, "geocode"), ("list_communes", {"code": "4"}, "code"),
                ("vn2000_to_wgs84", {"x": 903962, "y": 957952}, "meridian"),
                ("vn2000_to_wgs84", {"x": 548188, "y": 1775651, "meridian": 107.75}, "x"),
                ("wgs84_to_vn2000", {**at, "meridian": 105, "zone_width": 4}, "zone_width")):
            with self.subTest(f"{operation} {parameters}"):
                found = self.ask(operation, status=400, **parameters)
                self.assertEqual(found["code"], "invalid_request")
                self.assertIn(field, [e["field"] for e in found["errors"]])
        self.assertEqual(self.stand_in.asked, [])
        self.assertIn("lon is the longitude", self.ask("locate", status=400, lon=21, lat=105)["detail"])
        self.assertEqual(json.loads(self.request("GET", "/v1/locate?lon=105&lat=21&lat=22").text)["errors"], [{"field": "lat", "message": "is given twice"}])

    def test_bodies_that_are_refused(self):
        json_type = {"Content-Type": "application/json; charset=utf-8"}
        at = {"lon": 108.2, "lat": 16}
        for body, field in (
                ({}, "origins"), ([], ""), ({"origins": [at], "destinations": [at], "x": 1}, ""), ({"origins": [], "destinations": [at]}, "origins"),
                ({"origins": [at] * 51, "destinations": [at]}, "origins"), ({"origins": [{"lon": 16, "lat": 108.2}], "destinations": [at]}, "origins/0/lon"),
                ({"origins": [[108.2, 16]], "destinations": [at]}, "origins/0"), ({"origins": [{**at, "costing": "x"}], "destinations": [at]}, "origins/0")):
            with self.subTest(str(body)[:80]):
                r = self.request("POST", "/v1/matrix", json.dumps(body), json_type)
                self.assertEqual(r.status, 400)
                self.assertIn(field, [e["field"] for e in json.loads(r.text)["errors"]])
        for body in (b"{", b"\xff", b'{"origins": NaN}', b"[" * 100_000):
            r = self.request("POST", "/v1/matrix", body, json_type)
            self.assertEqual((r.status, json.loads(r.text)["code"]), (400, "invalid_request"))
        for body, headers, status, code in (
                (b"{}", {"Content-Type": "text/plain"}, 415, "unsupported_media_type"),
                (b" " * (api.MAX_BODY + 1), json_type, 413, "too_large"), (iter([b"{}"]), json_type, 411, "length_required")):
            r = self.request("POST", "/v1/matrix", body, headers)
            self.assertEqual((r.status, json.loads(r.text)["code"], r.getheader("Connection")), (status, code, "close"))
        for texts in ([""], ["a" * 201], ["a"] * 101, "a", [1]):
            r = self.request("POST", "/v1/convert-address", json.dumps({"addresses": texts}), json_type)
            self.assertEqual(r.status, 400)
        self.assertEqual(self.stand_in.asked, [])

    def test_paths_and_methods(self):
        for method, path, status, allow in (
                ("GET", "/v2/places", 404, None), ("GET", "/v1/places/", 404, None), ("GET", "/v1/provinces/48", 404, None), ("GET", "/../api.py", 404, None),
                ("GET", "/api.py", 404, None), ("POST", "/v1/places", 405, "GET, HEAD, OPTIONS"), ("GET", "/v1/matrix", 405, "POST, OPTIONS"),
                ("DELETE", "/v1/places", 405, "GET, HEAD, POST, OPTIONS"), ("POST", "/", 405, "GET, HEAD, OPTIONS"), ("GET", "/%ff", 400, None),
                ("GET", "/v1/places?q=" + "a" * 9000, 400, None)):
            with self.subTest(f"{method} {path[:40]}"):
                r = self.request(method, path)
                found = json.loads(r.text)
                self.assertEqual((r.status, found["status"], r.getheader("Allow")), (status, status, allow))
                self.assertEqual((r.getheader("Content-Type"), SCHEMAS.errors(found, SPEC["components"]["schemas"]["Problem"], strict=True)), ("application/problem+json", []))

    def test_not_http(self):
        for text in (b"nonsense 105.8525\r\n\r\n", b"GET /v1/places?q=x HTTP/9\r\n\r\n", b"GET /" + b"a" * 70000 + b" HTTP/1.1\r\n\r\n"):
            with socket.create_connection(("127.0.0.1", self.port), 5) as s:
                s.sendall(text)
                got = b""
                with contextlib.suppress(OSError):
                    while piece := s.recv(65536):
                        got += piece
            self.assertIn(b'"code":"invalid_request"', got)
        self.assertNotIn("105.8525", self.printed.getvalue())

    def test_faults_of_an_add_on(self):
        for replace, code, status in (
                (lambda *_: (500, b"SELECT secret FROM nominatim"), "addon_error", 502), (lambda *_: (200, b"<html>"), "addon_error", 502),
                (lambda *_: (200, {"unexpected": 1}), "addon_error", 502), (lambda *_: (200, None), "addon_error", 502),
                (lambda *_: (400, {"error": {"code": 400, "message": "nominatim says no"}}), "addon_error", 502),
                (lambda *_: (200, b" " * (services.MAX_BYTES + 1)), "addon_error", 502)):
            self.stand_in.replace = replace
            for name in ("search_places", "get_address", "locate", "find_nearby", "get_route", "get_isochrone", "get_matrix"):
                if name == "get_isochrone" and replace is None:
                    continue
                found = self.example(name, status=status)
                self.assertEqual((found["code"], found["addon"]), (code, OPERATIONS[name][2]["x-addon"]))
                self.assertNotRegex(json.dumps(found).lower(), "nominatim|valhalla|featureserv|html|select|unexpected")

    def test_slow_add_on(self):
        self.stand_in.replace = lambda *_: time.sleep(1) or (200, [])
        self.api.operations.services.timeout = 0.2
        self.addCleanup(setattr, self.api.operations.services, "timeout", operations.TIMEOUT)
        self.assertEqual(self.ask("search_places", status=504, q="Huế")["addon"], "search")

    def test_a_list_takes_as_long_as_one_question(self):
        self.addCleanup(setattr, operations, "TIMEOUT", operations.TIMEOUT)
        operations.TIMEOUT = -1
        self.assertEqual(self.ask("convert_addresses", {"addresses": ["Huế"]}, 504)["addon"], "address")

    def test_too_many_at_once(self):
        self.api.wait = 0.1
        self.addCleanup(setattr, self.api, "wait", api.WAIT)
        go_on = threading.Event()
        self.stand_in.replace = lambda *q: go_on.wait(10) and answer(*q)
        waiting = [threading.Thread(target=self.request, args=("GET", "/v1/locate?lon=111.92&lat=8.645")) for _ in range(api.MAX_QUESTIONS)]
        for t in waiting:
            t.start()
        while len(self.stand_in.asked) < api.MAX_QUESTIONS:
            time.sleep(0.01)
        r = self.request("GET", "/v1/locate?lon=111.92&lat=8.645")
        self.assertEqual((r.status, json.loads(r.text)["code"], r.getheader("Retry-After")), (503, "busy", "5"))
        self.ask("list_provinces")  # needs no add-on
        go_on.set()
        for t in waiting:
            t.join()
        self.stand_in.replace = None
        self.example("locate")

    def test_own_faults_say_nothing(self):
        def fail(**_):
            raise RuntimeError("at 105.8525")
        self.api.operations.list_provinces = fail
        self.addCleanup(delattr, self.api.operations, "list_provinces")
        found = self.ask("list_provinces", status=500)
        self.assertEqual(found["code"], "internal_error")
        self.assertIn("RuntimeError in fail, test_api.py:", self.printed.getvalue())
        self.assertNotIn("105.8525", self.printed.getvalue() + str(found))


class Http(ApiTest):
    def test_no_place_or_address_in_the_log(self):
        self.example("locate")
        self.example("convert_address")
        self.example("convert_addresses")
        self.example("list_communes")
        self.ask("locate", status=400, lon=1.2345, lat=2)
        self.request("GET", "/v1/unknown/L%C3%AA")
        deadline = time.monotonic() + 5  # the server writes a line once the answer is out
        while self.printed.getvalue().count("\n") < 6 and time.monotonic() < deadline:
            time.sleep(0.01)
        text = self.printed.getvalue()
        self.assertRegex(text, r"(?m)^GET /v1/locate ok \d+ ms$")
        self.assertIn("GET /v1/provinces/{code}/communes ok", text)
        self.assertIn("GET /v1/locate invalid_request", text)
        self.assertIn("GET - not_found", text)
        for secret in ("111.9", "8.645", "1.2345", "Lê", "L%C3", "Kao", "unknown", "?"):
            self.assertNotIn(secret, text)

    def test_headers(self):
        for method, path in (("GET", "/"), ("GET", "/openapi.json"), ("GET", "/v1/provinces"), ("GET", "/v1/nothing"), ("DELETE", "/v1/places"), ("OPTIONS", "/v1/matrix")):
            r = self.request(method, path, headers={"Origin": "https://other.example"})
            self.assertEqual(r.msg.get_all("Access-Control-Allow-Origin"), ["*"], path)
            self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
            if path.startswith("/v1") and method != "OPTIONS":
                self.assertEqual(r.getheader("Cache-Control"), "no-store")
        r = self.request("OPTIONS", "/v1/matrix")
        self.assertEqual((r.status, r.text), (204, b""))
        self.assertEqual((r.getheader("Access-Control-Allow-Methods"), r.getheader("Access-Control-Allow-Headers")), ("GET, POST", "Content-Type"))
        self.assertIn("default-src 'none'", self.request("GET", "/").getheader("Content-Security-Policy"))

    def test_files(self):
        for path, kind in (("/", "text/html; charset=utf-8"), ("/app.mjs", "text/javascript; charset=utf-8"), ("/style.css", "text/css; charset=utf-8"), ("/openapi.json", "application/json")):
            r = self.request("GET", path)
            self.assertEqual((r.status, r.getheader("Content-Type")), (200, kind))
        self.assertEqual(json.loads(r.text), SPEC)

    def test_head_and_one_connection(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        length = 0
        for method, body in (("GET", None), ("HEAD", None), ("POST", json.dumps({"addresses": ["Huế"]})), ("GET", None)):
            path = "/v1/convert-address" if body else "/v1/provinces?limit=1"
            c.request(method, path, body, {"Content-Type": "application/json"} if body else {})
            r = c.getresponse()
            text = r.read()
            length = len(text) or length  # of the GET before the HEAD
            self.assertEqual((r.status, bool(text), length), (200, method != "HEAD", int(r.getheader("Content-Length"))))

    def test_a_body_is_not_the_next_request(self):
        with socket.create_connection(("127.0.0.1", self.port), 5) as s:
            hidden = b"GET /v1/status HTTP/1.1\r\nHost: x\r\n\r\n"
            s.sendall(b"GET /v1/provinces?limit=1 HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n" % len(hidden) + hidden)
            got = b""
            with contextlib.suppress(OSError):
                while piece := s.recv(65536):
                    got += piece
        self.assertEqual(got.count(b"HTTP/1.1 200"), 1)

    def test_addresses_typed_as_they_are(self):
        """curl sends UTF-8 as it is, browsers encode it."""
        with socket.create_connection(("127.0.0.1", self.port), 5) as s:
            s.sendall("GET /v1/places?q=Đảo%20Phú%20Lâm HTTP/1.0\r\n\r\n".encode())
            self.assertIn("Đảo Phú Lâm".encode(), s.makefile("rb").read())

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, "examples", "api.py")), "needs examples/")
    def test_the_examples_of_clients(self):
        commands = [[sys.executable, "examples/api.py"]] + ([["node", "examples/api.mjs"]] if shutil.which("node") else [])
        for command in commands:
            with self.subTest(command[-1]):
                r = subprocess.run([*command, self.url], cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
                text = r.stdout.decode()
                self.assertEqual(r.returncode, 0, text)
                for part in ("Đảo Phú Lâm", "Đặc khu Trường Sa, Tỉnh Khánh Hòa", "Phường Tân Định", "6.3 km"):
                    self.assertIn(part, text)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        setUpModule()
        ApiTest.listen = ("", int(sys.argv[2]))
        ApiTest.setUpClass()
        threading.Event().wait()
    unittest.main()
