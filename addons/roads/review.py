"""Export review tasks, compare audits, and optionally download current OSM objects from local Overpass."""
import argparse
import csv
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener
import xml.etree.ElementTree as ET


def issues(path):
    for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
        p = feature["properties"]
        if p.get("code") and p.get("osm_type") in ("node", "way", "relation"):
            yield feature


def key(feature):
    p = feature["properties"]
    return tuple(p.get(k) for k in ("osm_type", "osm_id", "code", "other_way", "other_node"))


def export(current, output, previous=None, port=None):
    before = {key(f) for f in issues(previous)} if previous else set()
    ids = {"node": set(), "way": set(), "relation": set()}
    gpx = ET.Element("gpx", version="1.1", creator="vn-basemap", xmlns="http://www.topografix.com/GPX/1/1")
    output.mkdir(parents=True, exist_ok=True)
    with (output / "review.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["osm_type", "osm_id", "code", "other_way", "other_node", "change", "review", "lon", "lat"])
        for f in issues(current):
            k = key(f)
            kind, ref, code, way, node = k
            state = ("existing" if k in before else "new") if previous else "current"
            before.discard(k)
            status = f["properties"].get("review", "open")
            xy = (f.get("geometry") or {}).get("coordinates", ["", ""])
            writer.writerow([*k, state, status, *xy])
            if status == "dismissed":
                continue
            for t, i in ((kind, ref), ("way", way), ("node", node)):
                if i and int(i) > 0:
                    ids[t].add(int(i))
            if xy[0] != "":
                point = ET.SubElement(gpx, "wpt", lon=str(xy[0]), lat=str(xy[1]))
                ET.SubElement(point, "name").text = f"{code} {kind}/{ref}"
                ET.SubElement(point, "desc").text = f"{state} / {status}"
        for k in sorted(before, key=str):
            writer.writerow([*k, "absent", "", "", ""])
    ET.ElementTree(gpx).write(output / "review.gpx", encoding="utf-8", xml_declaration=True)
    selectors = [f"{kind}(id:{','.join(map(str, sorted(refs)))});" for kind, refs in ids.items() if refs]
    query = "[out:xml][timeout:90];\n(\n" + "\n".join(selectors) + "\n);\n(._;>;);\nout meta;\n"
    (output / "review.ql").write_text(query if selectors else "", encoding="utf-8")
    if port and selectors:
        opener = build_opener(ProxyHandler({}))
        body = urlencode({"data": query}).encode()
        with opener.open(f"http://127.0.0.1:{port}/api/interpreter", body, timeout=100) as response:
            data = response.read()
        root = ET.fromstring(data)
        if root.tag != "osm" or root.find("remark") is not None:
            raise ValueError("Overpass returned an incomplete result")
        (output / "review.osm").write_bytes(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("issues", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--out", type=Path, default=Path("addons/roads/out"))
    parser.add_argument("--overpass-port", type=int)
    args = parser.parse_args()
    export(args.issues, args.out, args.previous, args.overpass_port)
