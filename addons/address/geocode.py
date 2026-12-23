"""Settle an ambiguous address on the map, with the search and gis add-ons when they run.

The street is searched in each candidate, and `locate` says in which commune the result lies. The address
is settled only when the street is found in one candidate and in no other. Status: `geocoded`, never `exact`.
"""
import json
import time
import urllib.parse
import urllib.request

from convert import fold, split_type, tokenize

RETRY = 60  # seconds before asking again an add-on that did not answer
STREET_TYPES = ("duong ", "pho ")


def same_place(a, b):
    """Compare without the type: OpenStreetMap may be older or newer than changes.tsv."""
    def key(name):
        try:
            name = split_type(name)[1]
        except StopIteration:
            pass
        return [t.exact for t in tokenize(name)]
    return key(a or "") == key(b or "")


class Locator:
    def __init__(self, search_url, gis_url):
        self.search_url, self.gis_url, self.down_until = search_url.rstrip("/"), gis_url.rstrip("/"), 0

    def get(self, url, **params):
        with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(params)}", timeout=5) as r:
            return json.load(r)

    def found_in(self, street, candidate):
        """The street exists in this commune."""
        for r in self.get(f"{self.search_url}/search", q=f"{street}, {candidate['commune']}, {candidate['province']}",
                          format="jsonv2", addressdetails=1, limit=10, countrycodes="vn"):
            road = fold(r.get("address", {}).get("road", ""))
            for t in STREET_TYPES:
                road = road[len(t):] if road.startswith(t) else road
            if not road or f" {road} " not in f" {fold(street)} ":
                continue  # the search dropped the street and answered with something else
            for f in self.get(f"{self.gis_url}/functions/locate/items.json", lon=r["lon"], lat=r["lat"])["features"]:
                if same_place(f["properties"]["commune"], candidate["commune"]) and \
                        same_place(f["properties"]["province"], candidate["province"]):
                    return True
        return False

    def settle(self, answer):
        if answer["status"] != "ambiguous" or not answer["street"] or len(answer["candidates"]) < 2 \
                or not (self.search_url and self.gis_url) or time.monotonic() < self.down_until:
            return answer
        try:
            found = [c for c in answer["candidates"] if self.found_in(answer["street"], c)]
        except (OSError, ValueError, KeyError):
            self.down_until = time.monotonic() + RETRY
            return answer
        if len(found) != 1:
            return answer
        note = f"Chọn theo vị trí tuyến đường trên bản đồ, không phải theo văn bản: chỉ {found[0]['commune']} có tuyến đường này."
        return {**answer, **{k: found[0][k] for k in ("address", "commune", "commune_code", "province", "province_code")},
                "status": "geocoded", "note": " ".join(filter(None, [answer["note"], note]))}
