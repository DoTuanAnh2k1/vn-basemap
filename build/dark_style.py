"""Dark version of the finished light style: same layers, filters and labels, other colours.

Every layer must match a rule below, so a new layer cannot slip in with its light colours.
"""
import copy
import re

LAND = "#1b1f24"
HALO = "rgba(18,21,25,0.9)"

# First match wins: (layer id pattern, colour of the fill, line or text).
RULES = [(re.compile(p), c) for p, c in (
    (r"^background$|^road_(area_)?pier$|^bridge-path-casing$", LAND),
    # Land and water
    (r"^landcover-(glacier|ice-shelf)$", "#30353b"),
    (r"^landcover-sand$", "#2c2a22"),
    (r"^(park|landcover-wood|landcover-grass|landuse-cemetery)", "#22302a"),
    (r"^landuse-", "#23282e"),
    (r"^water(-intermittent)?$", "#10202e"),
    (r"^waterway[_-](tunnel|other|stream|river)", "#1d3a50"),
    (r"^reef-fill$", "#1f4853"),
    (r"^reef-outline$", "#37707e"),
    (r"^building", "#282d33"),
    # Roads: casings just above the land colour, fills lighter the bigger the road
    (r"^(tunnel|highway|bridge)-.*casing$", "#20252b"),
    (r"motorway", "#8a6c42"),
    (r"trunk|primary", "#6b5d43"),
    (r"^(tunnel|highway|bridge)-(secondary|link)", "#514a3c"),
    (r"^(tunnel|highway|bridge)-(minor|service)", "#3f4650"),
    (r"^(tunnel|highway|bridge)-path$", "#454039"),
    (r"^highway-area$", "#2a2f36"),
    (r"railway|^cablecar", "#4d535b"),
    (r"^ferry$", "#35586f"),
    (r"^aeroway", "#30353d"),
    # Boundaries
    (r"^boundary-province$", "#80688a"),
    (r"^boundary-commune$", "#4d4654"),
    (r"^boundary_", "#8a8e9b"),
    # Labels
    (r"^waterway_line_label$|^water_name|^sea-name$", "#7ba3c6"),
    (r"^poi_transit$", "#86aecb"),
    (r"^(poi_|airport$|highway-name|highway-shield|road_)", "#a2a9b3"),
    (r"^label-province$", "#c9a9cf"),
    (r"^label-commune$", "#a08fa8"),
    (r"^sovereignty-archipelago$", "#f0b48a"),
    (r"^sovereignty-island$", "#a9c8d8"),
    (r"^label_(other|village)$", "#c3c8d0"),
    (r"^label_", "#e6e9ee"),
)]
# These keep a light background from the sprite, so their text stays dark.
UNCHANGED = re.compile(r"^(highway-shield|road_shield|road_oneway)")


def make_dark(light):
    style = copy.deepcopy(light)
    style["name"] = light["name"] + "-dark"
    for layer in style["layers"]:
        id_ = layer["id"]
        if UNCHANGED.search(id_):
            continue
        colour = next((c for pattern, c in RULES if pattern.search(id_)), None)
        if colour is None:
            raise SystemExit(f"dark_style.py: no colour for layer {id_}")
        paint = layer.setdefault("paint", {})
        if layer["type"] == "symbol":
            paint.update({"text-color": colour, "text-halo-color": HALO})
            paint.setdefault("text-halo-width", 1.2)
        else:
            paint[f"{layer['type']}-color"] = colour
            if "fill-outline-color" in paint:
                paint["fill-outline-color"] = "#37707e" if id_ == "reef-fill" else "#353b43"
    return style
