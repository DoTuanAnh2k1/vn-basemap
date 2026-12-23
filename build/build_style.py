#!/usr/bin/env python3
"""Build the self-hosted basemap style from the base style (OpenFreeMap's OSM Bright, patched to
prefer name:vi).

    python3 build_style.py <base-style.json> <sovereignty-labels.geojson> <admin-labels.geojson> <out.json> <out-dark.json>

What it does:
  0. Removes every Internet URL: self-hosted fonts and sprite, unused ne2_shaded source dropped.
  1. Points the `openmaptiles` source at the tiles built here (pmtiles://{vn}).
  2. Names: Vietnamese OSM objects usually have no name:vi (the main name is already Vietnamese), so
     name:latin goes before name_en to avoid "West Lake" and "Red River".
  3. Coral reefs and shoals (source `reefs`, pmtiles://{reefs}) right above water, from z4.
  4. Administrative boundaries: stronger province lines (from z5), thin commune lines (from z10).
  5. Current administrative labels from admin-labels.geojson: provinces z6-10, communes z11+.
     The OSM province label layer (place=state) is removed, it mixes in former provinces.
  6. Sovereignty: archipelago labels from z4 (with the special zone line from z6), islands and reefs
     from z7. The East Sea label at z3-8: Planetiler only gives the sea a low zoom under its English
     name, which clean_sea.py removes, so the tiles have it from z8. As a safety net, `within` hides OSM place/water_name labels inside both areas.
"""
import json
import sys

from dark_style import make_dark

# Shown by map libraries instead of the text stored in the tiles. Naming OpenMapTiles and
# OpenStreetMap, with these links, is a condition of their licenses.
ATTRIBUTION = ('© <a href="https://openmaptiles.org/" target="_blank">OpenMapTiles</a>, '
               '<a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>, '
               '<a href="https://github.com/DoTuanAnh2k1/vn-basemap" target="_blank">chronical</a>')
MASKED_LAYERS = ("place", "water_name")
REEF_FILL = "#c3e5e8"
REEF_LINE = "#86c3cc"
PROVINCE_LINE = "hsl(300,18%,52%)"
PROVINCE_TEXT = "hsl(300,25%,38%)"
HALO = "rgba(255,255,255,0.9)"
BOUNDARY_FILTER = [["!=", ["get", "maritime"], 1], ["!=", ["get", "disputed"], 1], ["!", ["has", "claimed_by"]]]


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def main(base_path, sovereignty_path, admin_path, out_path, dark_path):
    style = load(base_path)
    g = load(sovereignty_path)
    masks = [f for f in g["features"] if f["properties"].get("kind") == "mask"]
    if not masks:
        sys.exit("sovereignty-labels.geojson: no feature with kind=mask")
    labels = [{"type": "Feature", "geometry": f["geometry"],
               "properties": {k: v for k, v in f["properties"].items() if k != "kind"}}
              for f in g["features"] if f["properties"].get("kind") == "label"]
    multi = {"type": "MultiPolygon", "coordinates": [f["geometry"]["coordinates"] for f in masks]}
    admin = load(admin_path)

    style["name"] = "vn-basemap"

    # 0. No Internet: fonts and sprite come from the tileserver directory
    #    (fonts/<fontstack>/<range>.pbf, sprites/vn/sprite*.json|png).
    style["glyphs"] = "{fontstack}/{range}.pbf"
    style["sprite"] = "vn/sprite"
    src = style["sources"]
    # No layer uses the shaded relief source, and it points at OpenFreeMap.
    src.pop("ne2_shaded", None)
    src["openmaptiles"] = {"type": "vector", "url": "pmtiles://{vn}", "attribution": ATTRIBUTION}
    src["reefs"] = {"type": "vector", "url": "pmtiles://{reefs}", "attribution": ATTRIBUTION}
    src["vn_sovereignty"] = {"type": "geojson", "data": {"type": "FeatureCollection", "features": labels}}
    src["vn_admin"] = {"type": "geojson", "data": admin}

    layers = style["layers"]

    # 2. Original Latin-script name before the English one.
    old_name = ["coalesce", ["get", "name_en"], ["get", "name"]]
    new_name = ["coalesce", ["get", "name:latin"], ["get", "name_en"], ["get", "name"]]

    def swap(x):
        if x == old_name:
            return new_name
        if isinstance(x, list):
            return [swap(v) for v in x]
        return x

    swapped = 0
    for l in layers:
        tf = l.get("layout", {}).get("text-field")
        if tf is not None and swap(tf) != tf:
            l["layout"]["text-field"] = swap(tf)
            swapped += 1

    # 3. Coral reefs right above the water layer.
    i_water = max(i for i, l in enumerate(layers) if l.get("source-layer") == "water" and l["type"] == "fill")
    layers[i_water + 1:i_water + 1] = [
        {"id": "reef-fill", "type": "fill", "source": "reefs", "source-layer": "reefs", "minzoom": 4,
         # Darker when zoomed out so reefs a few pixels wide still show, lighter up close.
         "paint": {"fill-color": ["interpolate", ["linear"], ["zoom"], 4, "#5fb4c3", 7, "#8fcfd8", 10, REEF_FILL],
                   "fill-antialias": True, "fill-outline-color": REEF_LINE}},
        {"id": "reef-outline", "type": "line", "source": "reefs", "source-layer": "reefs", "minzoom": 6,
         "paint": {"line-color": REEF_LINE,
                   "line-width": ["interpolate", ["linear"], ["zoom"], 6, 0.4, 10, 0.8, 14, 1.2]}},
    ]

    # 4. Boundaries: replace boundary_3 (levels 3-6 in one faint style) with two layers.
    i_boundary = next(i for i, l in enumerate(layers) if l["id"] == "boundary_3")
    layers[i_boundary:i_boundary + 1] = [
        {"id": "boundary-commune", "type": "line", "source": "openmaptiles", "source-layer": "boundary", "minzoom": 10,
         "filter": ["all", [">=", ["get", "admin_level"], 5], ["<=", ["get", "admin_level"], 6]] + BOUNDARY_FILTER,
         "paint": {"line-color": "hsl(300,10%,68%)", "line-dasharray": [2, 2],
                   "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.6, 14, 1.3]}},
        {"id": "boundary-province", "type": "line", "source": "openmaptiles", "source-layer": "boundary", "minzoom": 5,
         "filter": ["all", [">=", ["get", "admin_level"], 3], ["<=", ["get", "admin_level"], 4]] + BOUNDARY_FILTER,
         "paint": {"line-color": PROVINCE_LINE, "line-dasharray": [3, 1.5],
                   "line-opacity": ["interpolate", ["linear"], ["zoom"], 5, 0.6, 8, 0.9],
                   "line-width": ["interpolate", ["linear"], ["zoom"], 5, 0.7, 8, 1.3, 12, 2.2]}},
    ]

    # 5. OSM province labels include former provinces: use labels from the current boundaries.
    layers[:] = [l for l in layers if l["id"] != "label_state"]
    i_first_label = next(i for i, l in enumerate(layers) if l.get("source-layer") == "place" and l["type"] == "symbol")
    # Commune labels go BEFORE settlement labels: on collision the settlement wins.
    layers[i_first_label:i_first_label] = [
        {"id": "label-commune", "type": "symbol", "source": "vn_admin", "minzoom": 11,
         "filter": ["==", ["get", "kind"], "commune"],
         "layout": {"text-field": ["get", "name"], "text-font": ["Noto Sans Regular"],
                    "text-size": ["interpolate", ["linear"], ["zoom"], 11, 10, 14, 12.5],
                    "text-max-width": 8, "text-padding": 6},
         "paint": {"text-color": "hsl(300,12%,42%)", "text-halo-color": HALO, "text-halo-width": 1.4}},
    ]
    # Province labels go AFTER them: at z6-10 a province matters more than a town.
    i_last_label = max(i for i, l in enumerate(layers) if l.get("source-layer") == "place")
    layers[i_last_label + 1:i_last_label + 1] = [
        {"id": "label-province", "type": "symbol", "source": "vn_admin", "minzoom": 6, "maxzoom": 10.5,
         "filter": ["==", ["get", "kind"], "province"],
         "layout": {"text-field": ["upcase", ["get", "name"]], "text-font": ["Noto Sans Bold"],
                    "text-size": ["interpolate", ["linear"], ["zoom"], 6, 9.5, 8, 12.5, 10, 15],
                    "text-letter-spacing": 0.14, "text-max-width": 7, "text-padding": 8},
         "paint": {"text-color": PROVINCE_TEXT, "text-halo-color": HALO, "text-halo-width": 1.6,
                   "text-opacity": ["interpolate", ["linear"], ["zoom"], 9.5, 1, 10.5, 0]}},
    ]

    # The Hoang Sa label sits right next to "Việt Nam" at low zoom: let country labels move aside
    # instead of disappearing.
    for l in layers:
        if l["id"].startswith("label_country"):
            l["layout"].update({"text-variable-anchor": ["center", "bottom", "right", "bottom-right"],
                                "text-radial-offset": 0.4})

    # 6. Sovereignty.
    outside = ["!", ["within", multi]]
    masked = 0
    for l in layers:
        if l.get("source-layer") in MASKED_LAYERS and l["type"] == "symbol":
            f = l.get("filter")
            l["filter"] = ["all", f, outside] if f is not None else outside
            masked += 1
    title = ["get", "label"]
    title_and_subtitle = ["format", ["get", "label"], {}, "\n", {},
                          ["get", "subtitle"], {"font-scale": 0.72, "text-font": ["literal", ["Noto Sans Italic"]]}]
    layers += [
        {"id": "sea-name", "type": "symbol", "source": "vn_sovereignty", "minzoom": 3, "maxzoom": 8,
         "filter": ["==", ["get", "rank"], "sea"],
         "layout": {"text-field": title, "text-font": ["Noto Sans Italic"], "text-letter-spacing": 0.2,
                    "text-max-width": 5, "text-size": ["interpolate", ["linear"], ["zoom"], 3, 12, 8, 15]},
         "paint": {"text-color": "#495e91", "text-halo-color": "rgba(255,255,255,0.7)", "text-halo-width": 1.5}},
        {"id": "sovereignty-island", "type": "symbol", "source": "vn_sovereignty", "minzoom": 7,
         "filter": ["==", ["get", "rank"], "island"],
         "layout": {"text-field": ["get", "label"], "text-font": ["Noto Sans Italic"],
                    "text-size": ["interpolate", ["linear"], ["zoom"], 7, 10, 10, 12, 13, 13],
                    "text-anchor": "top", "text-offset": [0, 0.5], "text-max-width": 9,
                    "text-padding": 2},
         "paint": {"text-color": "#2f4f63", "text-halo-color": HALO, "text-halo-width": 1.4}},
        {"id": "sovereignty-archipelago", "type": "symbol", "source": "vn_sovereignty", "minzoom": 4,
         "filter": ["==", ["get", "rank"], "archipelago"],
         "layout": {"text-field": ["step", ["zoom"], title, 6, title_and_subtitle],
                    "text-font": ["Noto Sans Bold"],
                    "text-size": ["interpolate", ["linear"], ["zoom"], 4, 9.5, 7, 13, 10, 16],
                    "text-letter-spacing": 0.12, "text-max-width": 20,
                    # Zoomed out, the reefs span a few dozen pixels: put the label below them.
                    "text-anchor": "top",
                    "text-offset": ["interpolate", ["linear"], ["zoom"],
                                    4, ["literal", [0, 1.2]], 6, ["literal", [0, 2.2]],
                                    7, ["literal", [0, 2.6]], 8, ["literal", [0, 0]]],
                    # Always shown (allow-overlap) but still takes up space, so island names that
                    # collide with it wait for a deeper zoom.
                    "text-allow-overlap": True, "text-ignore-placement": False},
         "paint": {"text-color": "#7a3b1d", "text-halo-color": HALO, "text-halo-width": 1.8}},
    ]
    external = [u for u in _strings(style) if u.startswith(("http://", "https://"))]
    if external:
        sys.exit(f"style still points outside: {external[:5]}")
    for path, s in ((out_path, style), (dark_path, make_dark(style))):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False)
    provinces = sum(1 for f in admin["features"] if f["properties"]["kind"] == "province")
    print(f"style: {len(layers)} layers, {swapped} now prefer the original name, OSM labels masked in "
          f"{masked}, {len(labels)} sovereignty labels, {provinces} provinces, "
          f"{len(admin['features']) - provinces} communes")


if __name__ == "__main__":
    main(*sys.argv[1:6])
