#!/usr/bin/env python3
"""Check that serve.py answers like tileserver-gl for the same map.

    python3 tests/check_serve.py <address of tileserver-gl> <address of serve.py>

Exits with 1 on failure.
"""
import gzip
import json
import random
import sys
import urllib.error
import urllib.request

reference, tested = (a.rstrip("/") for a in sys.argv[1:3])
failed = 0


def check(ok, text):
    global failed
    failed += not ok
    print("ok" if ok else "FAIL", text)


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            body = r.read()
            return r.status, gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body
    except urllib.error.HTTPError as e:
        return e.code, b""


random.seed(1)
different, compared = [], 0
for name, zooms in (("vn", range(0, 15)), ("reefs", range(5, 12))):
    for z in zooms:
        n = 2 ** z
        x0, x1, y0, y1 = int(n * 0.782), int(n * 0.829), int(n * 0.43), int(n * 0.485)  # 101.5-118.4 E, 5.4-24 N
        for _ in range(25):
            path = f"/data/{name}/{z}/{random.randint(x0, x1)}/{random.randint(y0, y1)}.pbf"
            a, b = get(reference + path)[1], get(tested + path)[1]
            compared += bool(a)
            if a != b:
                different.append(path)
check(compared > 100 and not different, f"{compared} tiles are the same {different[:5]}")

for style in ("vn", "vn-dark"):
    a, b = (json.loads(get(f"{s}/styles/{style}/style.json")[1]) for s in (reference, tested))
    check(a["layers"] == b["layers"] and a["sources"].keys() == b["sources"].keys(), f"style {style}")
    for ext in (".json", ".png", "@2x.png"):
        check(get(b["sprite"] + ext)[0] == 200, f"{style}: sprite{ext}")
    for source in b["sources"].values():
        if "url" in source:
            tiles = json.loads(get(source["url"])[1])
            check(tiles["vector_layers"] and tiles["attribution"].count("<a ") == 3, f"{style}: {source['url']}")
    for font in ("Noto Sans Regular", "Noto Sans Bold", "Noto Sans Italic"):
        for characters in ("7680-7935", "19968-20223"):
            url = b["glyphs"].replace("{fontstack}", font.replace(" ", "%20")).replace("{range}", characters)
            check(get(url)[0] == 200, f"{style}: {font} {characters}")
for path in ("/files/../../serve.py", "/files/%2e%2e/%2e%2e/%2e%2e/etc/passwd", "/styles/vn/6/51/29.png", "/data/vn/99/0/0.pbf", "/x"):
    status, body = get(tested + path)
    check(status in (204, 404) and not body, f"{status} for {path}")
print(f"\n{failed} CHECKS FAILED" if failed else "\nALL CHECKS PASSED")
sys.exit(1 if failed else 0)
