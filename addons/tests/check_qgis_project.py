#!/usr/bin/env python3
"""Check the QGIS files of addons/data/qgis/ without QGIS: layers, fields, addresses. Exits with 1 on failure.

    python check_qgis_project.py

Layers and fields must be those admin_layers.py writes, and those of vietnam-admin.gpkg when it exists.
This does not prove that QGIS draws the project as intended.
"""
import ast
import os
import re
import sqlite3
import sys
import urllib.parse
import xml.etree.ElementTree as ET

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
PROJECT, DATABASE = os.path.join(DATA, "qgis", "vn-basemap.qgs"), os.path.join(DATA, "qgis", "postgis.qlr")
GPKG = os.path.join(DATA, "out", "vietnam-admin.gpkg")
# Fields of the OpenStreetMap tables that ogr2ogr creates, as far as postgis.qlr uses them.
OSM = {"points": {"name"}, "lines": {"name", "highway"}, "multipolygons": {"name", "building"}}
# Services that may be running. Anything else would put an outside map, with its own names, in the project.
PORTS = {"8080", "8085"}
failures = []


def check(ok, text):
    print("ok  " if ok else "FAIL", text)
    if not ok:
        failures.append(text)
    return ok


def written_layers():
    """{layer: fields}, read from the source of admin_layers.py."""
    with open(os.path.join(DATA, "admin_layers.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())

    def keys(node):
        return {k.value for k in node.keys}

    layers = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "append" and isinstance(n.args[0], ast.Tuple):
            layers.setdefault(n.func.value.id, set()).update(keys(n.args[0].elts[0]))
        elif isinstance(n, ast.Call) and getattr(n.func, "id", None) == "write" and isinstance(n.args[2], ast.ListComp):
            layers.setdefault(n.args[1].value, set()).update(keys(n.args[2].elt.elts[0]))
        elif isinstance(n, ast.For) and isinstance(n.iter, ast.Name):
            for s in ast.walk(n):   # for p, g in communes: p["province"] = ...
                if isinstance(s, ast.Subscript) and isinstance(s.ctx, ast.Store):
                    layers.setdefault(n.iter.id, set()).add(ast.literal_eval(s.slice))
    return layers


def used_fields(layer):
    """Every field a layer mentions: labels, filters, geometry, display name, aliases."""
    expressions = [layer.findtext("previewExpression") or ""]
    fields = {a.get("field") for a in layer.iter("alias")}
    for s in layer.iter("text-style"):
        if s.get("isExpression") == "1":
            expressions.append(s.get("fieldName"))
        else:
            fields.add(s.get("fieldName"))
    expressions += [r.get("filter", "") for r in layer.iter("rule")]
    expressions += [p.get("geometryGenerator", "") for p in layer.iter("placement")]
    return fields.union(*(re.findall(r'"([^"]+)"', e) for e in expressions))


def check_address(name, provider, source):
    if provider == "ogr":
        path = source.split("|")[0]
        check(path == "../out/vietnam-admin.gpkg", f"{name}: relative path {path}")
    elif provider == "wms":
        url = urllib.parse.parse_qs(source).get("url", [""])[0]
        address = urllib.parse.urlsplit(url)
        check(address.scheme == "http" and address.hostname == "localhost" and str(address.port) in PORTS
              and source.count("://") == 1, f"{name}: {url}")
    elif provider == "postgres":
        check(re.findall(r"\b(?:host|hostaddr|service)=(\S+)", source) == ["localhost"] and " port=5433 " in source,
              f"{name}: database on this computer")
        check("password" not in source and "authcfg" not in source, f"{name}: no stored password")
    else:
        check(False, f"{name}: unexpected provider {provider}")


def check_file(path, group, fields):
    root = ET.parse(path).getroot()
    layers = root.findall(f"{group}/maplayer")
    nodes = list(root.iter("layer-tree-layer"))
    for node in nodes:
        layer = next((x for x in layers if x.findtext("id") == node.get("id")), None)
        if check(layer is not None, f"{node.get('name')}: in the layer list"):
            check((node.get("source"), node.get("providerKey"), node.get("name")) ==
                  tuple(layer.findtext(t) for t in ("datasource", "provider", "layername")), f"{node.get('name')}: same source")
    check(len(nodes) == len(layers), f"{os.path.basename(path)}: {len(layers)} layers")
    for layer in layers:
        name, source, provider = (layer.findtext(t) for t in ("layername", "datasource", "provider"))
        check_address(name, provider, source)
        if layer.get("type") == "vector":
            table = re.search(r'layername=(\w+)$|table="osm"\."(\w+)"', source)
            table = table and (table[1] or table[2])
            used = used_fields(layer) | set(re.findall(r'"(\w+)"', source.partition(" sql=")[2]))
            check(table in fields and used <= fields[table], f"{name}: {table} has {sorted(used)}")
    # Nothing outside the layers may point elsewhere. Credits are links, not data.
    text = [v for e in root.iter() for k, v in [("", e.text or ""), *e.attrib.items()] if k != "href"]
    hosts = {h for t in text for h in re.findall(r"://([^/:]+)", urllib.parse.unquote(t))}
    check(hosts <= {"localhost"}, f"{os.path.basename(path)}: addresses {sorted(hosts)}")
    return root, layers


def check_islands(root, layers):
    islands = next(x for x in layers if x.findtext("datasource").endswith("layername=islands"))
    first = next(root.iter("layer-tree-layer"))
    check(first.get("id") == islands.findtext("id") and first.get("checked") == "Qt::Checked"
          and first in root.find("layer-tree-group"), "islands on top, outside any group")
    check(islands.get("hasScaleBasedVisibilityFlag") == "0" and islands.get("labelsEnabled") == "1",
          "islands shown and labelled at every scale")
    # Labels that may overlap are never dropped. Together their rules must leave no gap between scales.
    rules = [(int(r.get("scalemindenom", 0)), int(r.get("scalemaxdenom", 0)) or float("inf"))
             for r in islands.iter("rule") if r.find("settings/placement").get("overlapHandling") == "AllowOverlapIfRequired"]
    reach = 0
    for low, high in sorted(rules):
        if low <= reach:
            reach = max(reach, high)
    check(reach == float("inf"), f"island labels that are never dropped: {sorted(rules)}")


def main():
    fields = written_layers()
    check(set(fields) == {"country", "provinces", "communes", "islands"}, f"layers of admin_layers.py: {sorted(fields)}")
    if os.path.exists(GPKG):
        db = sqlite3.connect(f"file:{urllib.parse.quote(os.path.abspath(GPKG))}?mode=ro", uri=True)
        for layer, wanted in fields.items():
            found = {row[1] for row in db.execute(f'PRAGMA table_info("{layer}")')}
            check(wanted <= found, f"vietnam-admin.gpkg: {layer} has {sorted(found)}")
    else:
        print("     vietnam-admin.gpkg not prepared: compared with admin_layers.py only")
    check_islands(*check_file(PROJECT, "projectlayers", fields))
    check_file(DATABASE, "maplayers", OSM)
    print(f"\n{len(failures)} CHECKS FAILED" if failures else "\nALL CHECKS PASSED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
