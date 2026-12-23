#!/usr/bin/env python3
"""Ask addons/api from Python, without a package.

    python3 examples/api.py [http://localhost:8092]
"""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

SERVER = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8092"  # behind the gateway: https://map.example.vn/api


class ApiError(Exception):
    def __init__(self, problem):
        super().__init__(problem["detail"])
        self.code = problem["code"]  # decide by this, not by the text


def ask(path, body=None, **parameters):
    url = f"{SERVER}/v1/{path}" + (f"?{urllib.parse.urlencode(parameters)}" if parameters else "")
    data = json.dumps(body).encode() if body else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, {"Content-Type": "application/json"}), timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise ApiError(json.load(e)) from None


def main():
    for place in ask("places", q="Đảo Phú Lâm", limit=1)["items"]:
        print(f"{place['address']}: {place['lon']}, {place['lat']}")

    found = ask("locate", lon=111.92, lat=8.645)
    if found["country"]:
        print(f"{found['commune']['name']}, {found['province']['name']}")

    old = ["12 Lê Lợi, P. Bến Nghé, Q1, TP.HCM", "Phường Đa Kao, Quận 1, TP.HCM"]
    for converted in ask("convert-address", {"addresses": old})["items"]:
        if converted["result"]:
            print(f"{converted['input']} -> {converted['result']['address']}")
        else:  # several units fit: let a person choose
            print(f"{converted['input']} -> ? {[c['address'] for c in converted['candidates']]}")

    route = ask("route", from_lon=108.2022, from_lat=16.0544, to_lon=108.2478, to_lat=16.061, mode="motorbike")
    print(f"{route['distance_m'] / 1000:.1f} km, {route['duration_s'] // 60} min")


if __name__ == "__main__":
    try:
        main()
    except ApiError as e:
        sys.exit(f"{e.code}: {e}")
