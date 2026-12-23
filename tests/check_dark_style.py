#!/usr/bin/env python3
"""The dark style must be the light one with other colours: python check_dark_style.py <style> <dark style>"""
import json
import sys


def without_colours(style):
    s = json.loads(json.dumps(style))
    s.pop("name")
    for layer in s["layers"]:
        layer["paint"] = {k: v for k, v in layer.get("paint", {}).items()
                          if not k.endswith("-color") and k != "text-halo-width"}
    return s


light, dark = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:3])
if without_colours(light) != without_colours(dark):
    sys.exit("FAIL the dark style differs from the light one in more than colours")
background = next(x["paint"]["background-color"] for x in dark["layers"] if x["type"] == "background")
if background == next(x["paint"]["background-color"] for x in light["layers"] if x["type"] == "background"):
    sys.exit("FAIL the dark style has a light background")
print(f"ok dark style, {len(dark['layers'])} layers")
