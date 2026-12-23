#!/usr/bin/env python3
"""Check the running MCP server as a client would, over HTTP and stdio. Needs Python and Docker only.

    python check_mcp.py gis,routing [http://localhost:8088/mcp]

The first argument names the add-ons that are running. The tools of the others must say what to start.
Exits with 1 if any check fails. Every labelled island must be in Vietnam, in the right province.
"""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

from check_services import FOREIGN_SCRIPT, PROVINCES, check, failures, labels, open_sea

COMPOSE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mcp", "compose.yml")
VERSION = "2025-11-25"
HANOI, SAIGON, DA_NANG = (21.0288, 105.8525), (10.7769, 106.7009), (16.0544, 108.2022)
TOOLS = {
    "search": {
        "search_place": {"query": "Hà Nội"},
        "reverse_geocode": {"lat": HANOI[0], "lon": HANOI[1]}},
    "gis": {
        "locate": {"lat": HANOI[0], "lon": HANOI[1]},
        "nearby": {"lat": HANOI[0], "lon": HANOI[1], "tag": "amenity", "value": "cafe", "limit": 5}},
    "population": {  # in the gis add-on, but loaded on its own
        "population": {"lat": HANOI[0], "lon": HANOI[1], "radius_m": 2000}},
    "routing": {
        "route": {"from_lat": HANOI[0], "from_lon": HANOI[1], "to_lat": SAIGON[0], "to_lon": SAIGON[1]},
        "isochrone": {"lat": DA_NANG[0], "lon": DA_NANG[1], "minutes": 15, "mode": "motor_scooter"}},
    "address": {
        "convert_address": {"address": "12 Lê Lợi, P. Bến Nghé, Q1, TP.HCM"}}}


class Client:
    """One MCP connection. `send` delivers a message and returns the answer to it, or None for a notification."""

    def __init__(self, send):
        self.send, self.last = send, 0

    def ask(self, method, **params):
        self.last += 1
        answer = self.send({"jsonrpc": "2.0", "id": self.last, "method": method, "params": params})
        if "result" not in answer or answer.get("id") != self.last:
            sys.exit(f"FAIL {method}: {answer}")
        return answer["result"]

    def connect(self):
        hello = self.ask("initialize", protocolVersion=VERSION, capabilities={}, clientInfo={"name": "check", "version": "1"})
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return hello

    def call(self, tool, **arguments):
        """(answer, "") or ({}, error text)"""
        result = self.ask("tools/call", name=tool, arguments=arguments)
        text = result["content"][0]["text"]
        if result.get("isError"):
            return {}, text
        if result["structuredContent"] != json.loads(text):
            check(False, f"{tool}: text and structured content differ")
        if len(text) > 12000:
            check(False, f"{tool}: {len(text)} characters")
        return result["structuredContent"], ""

    def example(self, addon, tool):
        answer, error = self.call(tool, **TOOLS[addon][tool])
        return answer or sys.exit(f"FAIL {tool}: {error}")


def over_http(url, **headers):
    def send(message):
        request = urllib.request.Request(url, json.dumps(message).encode(), {
            "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": VERSION, **headers})
        with urllib.request.urlopen(request, timeout=60) as r:
            return json.loads(r.read() or "null")
    return send


def over_stdio(process):
    def send(message):
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()
        return json.loads(process.stdout.readline()) if "id" in message else None
    return send


def check_connection(name, client, running):
    hello = client.connect()
    check(hello["protocolVersion"] == VERSION and "tools" in hello["capabilities"], f"{name}: connected to {hello['serverInfo']}")
    tools = client.ask("tools/list")["tools"]
    names = [t["name"] for t in tools]
    check(sorted(names) == sorted(t for examples in TOOLS.values() for t in examples), f"{name}: tools {names}")
    check(all(t["annotations"]["readOnlyHint"] and t["description"] for t in tools), f"{name}: tools described, read-only")
    for addon, examples in TOOLS.items():
        for tool, arguments in examples.items():
            answer, error = client.call(tool, **arguments)
            if addon in running:
                check(answer, f"{name}: {tool} {error or json.dumps(answer, ensure_ascii=False)[:150]}")
            else:
                check(("addons/gis/compose.yml" if addon == "population" else f"addons/{addon}/compose.yml up -d") in error, f"{name}: {tool} without {addon}: {error}")


def check_islands(client, running):
    islands = [x for rank in ("island", "archipelago") for x in labels(rank)]
    check(len(islands) > 2, f"{len(islands)} labels")
    for name, group, lon, lat in islands + [("open sea", *p) for p in open_sea()]:
        name = name.replace("\n", " ")
        if "gis" in running:
            p, error = client.call("locate", lat=lat, lon=lon)
            check(p.get("country") == "Việt Nam" and PROVINCES[group] in (p.get("province") or ""), f"locate {name}: {p or error}")
        if "population" in running:
            p, error = client.call("population", lat=lat, lon=lon)
            check(p and p["people"] is None and "Không có dữ liệu" in p["note"] and f"{PROVINCES[group]}, Việt Nam" in p["note"],
                  f"population of {name}: {p or error}")
        if "search" in running:
            p, error = client.call("reverse_geocode", lat=lat, lon=lon)
            address = p.get("address") or ""
            check(p.get("country_code") == "vn" and "Việt Nam" in address and PROVINCES[group] in address
                  and not FOREIGN_SCRIPT.search(address), f"reverse_geocode {name}: {address or error}")
    for name, group, lon, lat in labels("island") if "search" in running else []:
        answer, error = client.call("search_place", query=name, limit=20)
        found = answer.get("results", [])
        near = [p for p in found if abs(p["lon"] - lon) < 0.05 and abs(p["lat"] - lat) < 0.05]
        address = near[0]["address"] if near else ""
        check(near and near[0]["country_code"] == "vn" and "Việt Nam" in address and PROVINCES[group] in address,
              f"search_place {name}: {address or error or 'not found'}")
        foreign = [p["address"] for p in found if p["country_code"] != "vn" or FOREIGN_SCRIPT.search(p["address"])]
        check(not foreign, f"search_place {name}: no foreign result {foreign[:3]}")


def check_answers(client, running):
    if "gis" in running:
        check(client.call("locate", lat=17.97, lon=102.6)[0] == {"found": False}, "Vientiane is outside Vietnam")
        cafes = client.example("gis", "nearby")["results"]
        check(cafes and len(cafes) <= 5 and cafes[0]["kind"] == "amenity=cafe", f"{len(cafes)} cafés")
    if "routing" in running:
        trip = client.example("routing", "route")
        check(1400 < trip["distance_km"] < 2000, f"Hà Nội - Hồ Chí Minh: {trip['distance_km']} km, {trip['duration_min']} min")
        check(len(trip["steps"]) <= 30 and 10 < len(trip["line"]) <= 40,
              f"{len(trip['steps'])} of {trip['steps_total']} steps, line of {len(trip['line'])} points")
        reach = client.example("routing", "isochrone")
        ring = reach["polygon"]["coordinates"][0]
        check(10 < reach["area_km2"] < 1000 and 3 < len(ring) <= 60, f"15 minutes: {reach['area_km2']} km², {len(ring)} points")
    if "address" in running:
        for address, status, found in (
                ("Huyện Hoàng Sa, Đà Nẵng", "exact", "Đặc khu Hoàng Sa, Thành phố Đà Nẵng"),
                ("Xã Song Tử Tây, Huyện Trường Sa, Khánh Hòa", "exact", "Đặc khu Trường Sa, Tỉnh Khánh Hòa"),
                ("Phường Sài Gòn, TP.HCM", "already_new", "Phường Sài Gòn, Thành phố Hồ Chí Minh"),
                ("Phường Đa Kao, Quận 1, TP.HCM", "ambiguous", None),
                ("Paris, France", "not_found", None)):
            answer, error = client.call("convert_address", address=address)
            check((answer.get("status"), answer.get("address")) == (status, found),
                  f"{address}: {error or (answer['status'], answer['address'])}")
            if status == "ambiguous":
                check({c["commune"] for c in answer.get("candidates", [])} == {"Phường Sài Gòn", "Phường Tân Định"} and answer["note"],
                      f"every candidate, and why: {answer.get('note')}")
    check(client.call("locate", lat=108.2, lon=16.05)[1], "swapped coordinates refused")


def check_refused(url, status, **headers):
    try:
        over_http(url, **headers)({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        check(False, f"request accepted with {headers}")
    except urllib.error.HTTPError as e:
        check(e.code == status, f"request refused with {headers}: HTTP {e.code}")


def main(running, url="http://localhost:8088/mcp"):
    client = Client(over_http(url))
    check_connection("http", client, running)
    check_answers(client, running)
    check_islands(client, running)
    check_refused(url, 421, Host="attacker.example:8088")
    check_refused(url, 403, Origin="http://attacker.example")
    command = ["docker", "compose", "-f", COMPOSE, "run", "--rm", "-T", "mcp", "--stdio"]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8") as process:
        check_connection("stdio", Client(over_stdio(process)), running)
        process.stdin.close()


if __name__ == "__main__":
    if len(sys.argv) < 2 or not set(sys.argv[1].split(",")) <= set(TOOLS):
        sys.exit(__doc__)
    main(set(sys.argv[1].split(",")), *sys.argv[2:])
    print(f"\n{len(failures)} CHECKS FAILED" if failures else "\nALL CHECKS PASSED")
    sys.exit(1 if failures else 0)
