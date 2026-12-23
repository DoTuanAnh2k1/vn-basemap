#!/usr/bin/env python3
"""Check the running API with real add-ons behind it. Needs Python only. Exits with 1 if any check fails.

    python check_api.py gis,routing,address [http://localhost:8092]

The first argument names the add-ons that are running. What needs another must answer 503. Every answer must be as
openapi.json says, and its examples must be true. For an operation without an example the answer is printed, to add it.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

from check_services import FOREIGN_SCRIPT, OUTSIDE, check, failures, labels, open_sea

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "api"))
from schema import Schemas  # noqa: E402

ADDONS = ("search", "gis", "routing", "address")
UNITS = {"hoang-sa": ({"code": "20333", "name": "Đặc khu Hoàng Sa"}, {"code": "48", "name": "Thành phố Đà Nẵng"}),
         "truong-sa": ({"code": "22736", "name": "Đặc khu Trường Sa"}, {"code": "56", "name": "Tỉnh Khánh Hòa"})}
VIETNAM = {"code": "VN", "name": "Việt Nam"}
FOREIGN_NAMES = ("三沙市", "西沙群岛", "南沙群岛", "Sansha", "Xisha", "Nansha", "Kalayaan", "Woody Island", "Itu Aba")


class Client:
    def __init__(self, base):
        self.base = base
        with urllib.request.urlopen(f"{base}/openapi.json", timeout=60) as r:
            self.spec = json.load(r)
        self.schemas = Schemas(self.spec)
        self.operations = {o["operationId"]: (path, o) for path, methods in self.spec["paths"].items() for o in methods.values()}

    def ask(self, operation, body=None, **parameters):
        """(status, answer). Checks the answer against openapi.json, and prints only what is wrong."""
        path, o = self.operations[operation]
        for name in [p["name"] for p in o.get("parameters", ()) if p["in"] == "path"]:
            path = path.replace("{%s}" % name, parameters.pop(name))
        url = f"{self.base}{path}?{urllib.parse.urlencode(parameters)}"
        request = urllib.request.Request(url, body and json.dumps(body).encode(), {"Content-Type": "application/json"} if body else {})
        try:
            with urllib.request.urlopen(request, timeout=60) as r:
                status, answer = r.status, json.load(r)
        except urllib.error.HTTPError as e:
            status, answer = e.code, json.load(e)
        response = self.schemas.resolve(o["responses"].get(str(status)) or o["responses"]["default"])
        wrong = self.schemas.errors(answer, next(iter(response["content"].values()))["schema"], strict=True)
        if wrong:
            check(False, f"{operation} {parameters or body}: HTTP {status}, not as in openapi.json: {wrong[:3]}")
        return status, answer

    def example(self, operation):
        """The question of openapi.json"""
        o = self.operations[operation][1]
        parameters = {p["name"]: json.dumps(p["example"]) if isinstance(p["example"], bool) else p["example"] for p in o.get("parameters", ())}
        body = o["requestBody"]["content"]["application/json"]["example"] if "requestBody" in o else None
        return self.ask(operation, body, **parameters)


def shown(value, length=300):
    return json.dumps(value, ensure_ascii=False)[:length]


def check_examples(client, running):
    for name, (path, o) in client.operations.items():
        status, answer = client.example(name)
        if o.get("x-addon", next(iter(running))) not in running:
            check(status == 503 and answer["code"] == "addon_unavailable" and answer["addon"] == o["x-addon"], f"{path} without {o['x-addon']}: HTTP {status} {answer.get('detail')}")
            continue
        check(status == 200, f"{path}: HTTP {status} {shown(answer)}")
        content = o["responses"]["200"]["content"]["application/json"]
        if name == "get_status":
            check({a["name"] for a in answer["addons"] if a["running"]} == running, f"running: {shown(answer)}")
        elif "example" in content:
            check(answer == content["example"], f"{path}: the example is true" if answer == content["example"] else f"{path}: the example should be {shown(answer, 5000)}")
        else:
            print(f"     no example in openapi.json for {path}: {shown(answer, 3000)}")


def check_islands(client, running):
    islands = [(name.replace("\n", " "), *rest) for rank in ("island", "archipelago") for name, *rest in labels(rank)]
    check(len(islands) > 40, f"{len(islands)} labels")
    for name, group, lon, lat in islands + [("open sea", *p) for p in open_sea()]:
        commune, province = UNITS[group]
        if "gis" in running:
            _, found = client.ask("locate", lon=lon, lat=lat)
            check(found == {"commune": commune, "province": province, "country": VIETNAM}, f"locate {name}: {shown(found)}")
        if "search" in running:
            place = client.ask("get_address", lon=lon, lat=lat)[1].get("place") or {}
            check((place.get("province"), place.get("country")) == (province, VIETNAM) and place["commune"] in (commune, None)
                  and not FOREIGN_SCRIPT.search(place["address"]), f"address of {name}: {place.get('address')}")
    for name, group, lon, lat in labels("island"):
        if "search" in running:
            found = client.ask("search_places", q=name, limit=20)[1].get("items", [])
            near = [p for p in found if abs(p["lon"] - lon) < 0.05 and abs(p["lat"] - lat) < 0.05]
            check(near and (near[0]["province"], near[0]["country"]) == (UNITS[group][1], VIETNAM), f"places {name}: {near[0]['address'] if near else 'not found'}")
            foreign = [p["address"] for p in found if p["country"] != VIETNAM or FOREIGN_SCRIPT.search(p["address"])]
            check(not foreign, f"places {name}: nothing foreign {foreign[:3]}")
        if "gis" in running:
            found = client.ask("find_nearby", lon=lon, lat=lat, category="place", radius_m=2000, limit=50)[1].get("items", [])
            check(name in [p["name"] for p in found] and not any(FOREIGN_SCRIPT.search(p["name"] or "") for p in found),
                  f"nearby {name}: {[p['name'] for p in found]}")
    for name in FOREIGN_NAMES if "search" in running else ():
        found = client.ask("search_places", q=name, limit=20)[1].get("items", [])
        there = [p["address"] for p in found if p["lon"] > 110.9]
        check(not there, f"{name} finds nothing in the archipelagos {there[:3]}")
    for group, (commune, province) in UNITS.items():
        check(commune in client.ask("list_communes", code=province["code"])[1]["items"], f"{commune['name']} in the list of {province['name']}")
    if "address" in running:
        old = {"Huyện Hoàng Sa, Đà Nẵng": "hoang-sa", "huyen Hoang Sa, TP Da Nang": "hoang-sa", "Đặc khu Hoàng Sa, Đà Nẵng": "hoang-sa",
               "Xã Song Tử Tây, Huyện Trường Sa, Khánh Hòa": "truong-sa", "TT Truong Sa, H Truong Sa, Khanh Hoa": "truong-sa"}
        for converted in client.ask("convert_addresses", {"addresses": list(old)})[1].get("items", []):
            result = converted["result"] or {}
            check((result.get("commune"), result.get("province")) == UNITS[old[converted["input"]]], f"{converted['input']}: {result.get('address')}")


def check_answers(client, running):
    if "search" in running:
        _, found = client.ask("get_address", lon=105.8525, lat=21.0288)
        place = found.get("place") or {}
        check([(place.get(k) or {}).get("code") for k in ("commune", "province")] == ["00070", "01"], f"Hoàn Kiếm lake: {shown(place)}")
        for name, lon, lat in OUTSIDE:
            check(client.ask("get_address", lon=lon, lat=lat)[1] == {"place": None}, f"no address at {name}")
    if "gis" in running:
        check(client.ask("locate", lon=102.6, lat=17.97)[1] == {"commune": None, "province": None, "country": None}, "Vientiane is outside Viet Nam")
        # One of the names that differ between OpenStreetMap and the official list would come without a code.
        for name, lon, lat in (("Hà Nội", 105.8525, 21.0288), ("Hồ Chí Minh", 106.7009, 10.7769), ("Huế", 107.58, 16.46), ("Yên Phong", 105.95, 21.2)):
            _, found = client.ask("locate", lon=lon, lat=lat)
            check(all((found.get(k) or {}).get("code") for k in ("commune", "province")), f"codes at {name}: {shown(found)}")
        pages = [client.ask("find_nearby", lon=105.8525, lat=21.0288, category="amenity", limit=20, offset=offset)[1] for offset in (0, 20)]
        whole = client.ask("find_nearby", lon=105.8525, lat=21.0288, category="amenity", limit=40)[1]
        check(pages[0]["more"] and pages[0]["items"] + pages[1]["items"] == whole["items"], f"{len(whole['items'])} points in two pages")
        distances = [p["distance_m"] for p in whole["items"]]
        check(distances == sorted(distances) and distances[-1] <= 1000, f"nearest first, up to {distances[-1:]} m")
    if "routing" in running:
        _, found = client.ask("get_route", from_lon=105.8525, from_lat=21.0288, to_lon=106.7009, to_lat=10.7769)
        points = len(found.get("geometry", {}).get("coordinates", []))
        check(1.4e6 < found.get("distance_m", 0) < 2e6 and points > 1000, f"Hà Nội - Hồ Chí Minh: {found.get('distance_m')} m, {found.get('duration_s')} s, {points} points")
        check(abs(sum(s["distance_m"] for s in found["steps"]) - found["distance_m"]) < 0.01 * found["distance_m"]
              and all(s["geometry_index"] < points for s in found["steps"]), f"{len(found['steps'])} steps add up")
        for mode in ("motorbike", "bicycle", "foot"):
            _, found = client.ask("get_route", from_lon=108.2022, from_lat=16.0544, to_lon=108.2478, to_lat=16.061, mode=mode, language="en")
            check(2000 < found.get("distance_m", 0) < 20000, f"route by {mode}: {shown(found, 200)}")
        # The largest table that openapi.json allows.
        points = [{"lon": round(108.16 + i % 10 / 200, 3), "lat": round(16.03 + i // 10 / 200, 3)} for i in range(50)]
        status, found = client.ask("get_matrix", {"origins": points, "destinations": points, "mode": "motorbike"})
        check(status == 200 and len(found["distances_m"]) == 50 and found["distances_m"][0][1], f"50 x 50 distances: HTTP {status} {shown(found, 200)}")
        status, found = client.ask("get_route", from_lon=108.2022, from_lat=16.0544, to_lon=111.92, to_lat=8.645)
        check(status == 422 and found["code"] in ("no_route", "too_far"), f"no road to Trường Sa: HTTP {status} {shown(found)}")
        status, found = client.ask("get_route", from_lon=105.8525, from_lat=21.0288, to_lon=106.7009, to_lat=10.7769, mode="foot")
        check(status == 422 and found["code"] == "too_far", f"too far on foot: HTTP {status} {shown(found)}")
    if "address" in running:
        _, found = client.ask("convert_address", address="5 Mai Thị Lựu, Phường Đa Kao, Quận 1, TP.HCM", geocode="true")
        check(found["status"] in ("ambiguous", "geocoded") and len(found["candidates"]) == 2, f"on the map: {found['status']} {shown(found['result'])}")


def main(running, base="http://localhost:8092"):
    client = Client(base.rstrip("/"))
    check_examples(client, running)
    check_answers(client, running)
    check_islands(client, running)


if __name__ == "__main__":
    if len(sys.argv) < 2 or not set(sys.argv[1].split(",")) <= set(ADDONS):
        sys.exit(__doc__)
    main(set(sys.argv[1].split(",")), *sys.argv[2:])
    print(f"\n{len(failures)} CHECKS FAILED" if failures else "\nALL CHECKS PASSED")
    sys.exit(1 if failures else 0)
