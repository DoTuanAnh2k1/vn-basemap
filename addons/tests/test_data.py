"""Run addons/data/prepare.sh from end to end on a small made-up country, in seconds.

    docker compose -f addons/data/compose.yml run --rm prepare python3 -B -m unittest discover -s addons/tests

The country has what makes the real data difficult: Da Nang ends at the coast, nothing in Hoang Sa, scattered
outlines in Truong Sa with a hole in one of them, a reef just outside its outline, and foreign names.
"""
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.sax.saxutils import quoteattr

import osmium
import shapely
from shapely.geometry import Point, shape

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..", "..")
sys.path[:0] = [os.path.join(HERE, "..", "data"), os.path.join(REPO, "build")]
from admin_labels import read_features  # noqa: E402
from clean_osm import FOREIGN_SCRIPT  # noqa: E402
from sovereignty import areas, islands  # noqa: E402

DATE = "2026-12-01T00:00:00Z"
COMMUNES = 100  # per province


class Osm:
    """An OSM XML file. Points at the same position share a node."""

    def __init__(self):
        self.points, self.node_tags, self.ways, self.relations = {}, {}, [], []

    def node(self, lon, lat, tags=None):
        i = self.points.setdefault((f"{lon:.7f}", f"{lat:.7f}"), len(self.points) + 1)
        if tags:
            self.node_tags[i] = tags
        return i

    def way(self, points):
        self.ways.append([self.node(*p) for p in points])
        return len(self.ways)

    def box(self, west, south, east, north):
        return self.way([(west, south), (east, south), (east, north), (west, north), (west, south)])

    def boundary(self, level, name, outer, inner=(), **tags):
        self.relations.append(([("way", w, "outer") for w in outer] + [("way", w, "inner") for w in inner],
                               {"type": "boundary", "boundary": "administrative", "admin_level": level,
                                "name": name, **{k.replace("_", ":"): v for k, v in tags.items()}}))

    def write(self, path):
        def tag(tags):
            return "".join(f"<tag k={quoteattr(k)} v={quoteattr(v)}/>" for k, v in tags.items())

        meta = f'version="1" timestamp="{DATE}" changeset="1" uid="1" user="test"'
        with open(path, "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6">\n')
            for (lon, lat), i in self.points.items():
                f.write(f'<node id="{i}" {meta} lon="{lon}" lat="{lat}">{tag(self.node_tags.get(i, {}))}</node>\n')
            for i, refs in enumerate(self.ways, 1):
                f.write(f'<way id="{i}" {meta}>{"".join(f"""<nd ref="{r}"/>""" for r in refs)}</way>\n')
            for i, (members, tags) in enumerate(self.relations, 1):
                members = "".join(f'<member type="{kind}" ref="{r}" role="{role}"/>' for kind, r, role in members)
                f.write(f'<relation id="{i}" {meta}>{members}{tag(tags)}</relation>\n')
            f.write("</osm>\n")


def country(coast=109.02):
    """34 provinces of 2 by 0.5 degrees between 105 E, 9 N and 109 E, 17.5 N. Da Nang reaches east to `coast`."""
    osm = Osm()
    # The end of Da Nang is a way of its own, shared with the country.
    west = coast - 0.01
    cape = osm.way([(west, 16), (coast, 16), (coast, 16.5), (west, 16.5)])
    danang = osm.way([(west, 16.5), (107, 16.5), (107, 16), (west, 16)])
    land = osm.way([(west, 16.5), (109, 16.5), (109, 17.5), (105, 17.5), (105, 9), (109, 9), (109, 16), (west, 16)])
    # Waters in Truong Sa. The hole holds Da Tu Nghia.
    waters = [osm.box(111.4, 7.6, 113.6, 9.2), osm.box(114, 9.5, 114.9, 11.6)]
    hole = osm.box(114.39, 9.71, 114.55, 10.1)
    osm.boundary("2", "Việt Nam", [land, cape] + waters, [hole], **{"ISO3166-1": "VN"})

    for i in range(34):
        x, y = 105 + i % 2 * 2, 9 + i // 2 * 0.5
        if (x, y) == (107, 16):
            osm.boundary("4", "Thành phố Đà Nẵng", [danang, cape])
        elif (x, y) == (107, 12):
            osm.boundary("4", "Tỉnh Khánh Hòa", [osm.box(x, y, x + 2, y + 0.5)] + waters, [hole])
        else:
            osm.boundary("4", f"Tỉnh Thử {i}", [osm.box(x, y, x + 2, y + 0.5)])
        for n in range(COMMUNES):
            cx, cy = x + 0.1 + n % 10 * 0.15, y + 0.04 + n // 10 * 0.04
            osm.boundary("6", f"Xã Thử {i}.{n}", [osm.box(cx, cy, cx + 0.002, cy + 0.002)])
    reefs = []
    for name, a, lon, lat in islands():
        if a["group"] == "truong-sa" and 7.6 < lat < 11.6 and lon < 114.9:
            # As in OSM, the label of Da Len Dao is about 10 m outside the outline of the reef.
            south = lat + 0.0001 if name == "Đá Len Đao" else lat - 0.002
            reefs.append(osm.box(lon - 0.002, south, lon + 0.002, lat + 0.002))
    osm.boundary("6", "Đặc khu Trường Sa", reefs)

    # What has to disappear
    # Former provinces. Being members of the country, they come along when its boundary is filtered out.
    for name, west in (("Tỉnh An Giang cũ", 105), ("Tỉnh Khánh Hòa", 107)):
        osm.boundary("4", name, [osm.box(west + 0.01, 12.01, west + 1, 12.4)])
        osm.relations[-1][1]["boundary"] = "historic"
        osm.relations[0][0].append(("relation", len(osm.relations), "subarea"))
    osm.boundary("2", "ລາວ", [osm.box(103, 16, 104.99, 17)], **{"ISO3166-1": "LA"})
    osm.boundary("4", "ແຂວງວຽງຈັນ", [osm.box(103, 16, 104.99, 16.5)], name_vi="Tỉnh Viêng Chăn")
    osm.boundary("5", "三沙市", [osm.box(111, 15.6, 113, 17.2)], name_vi="Tam Sa")
    osm.node(112.339, 16.834, {"place": "island", "name": "永兴岛", "name:vi": "Đảo Vĩnh Hưng"})
    osm.node(114.365, 10.373, {"place": "island", "name": "太平島", "name:en": "Itu Aba"})
    osm.node(115, 15, {"place": "sea", "name": "南海", "name:vi": "Biển Đông"})
    osm.node(106, 10.2, {"place": "province", "name": "Tỉnh Cũ"})
    # What has to stay
    osm.node(108.2, 16.1, {"amenity": "cafe", "name": "Cà phê"})
    return osm


def run(directory, *command):
    env = dict(os.environ, PYTHONPATH="build", PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run(command, cwd=directory, env=env, encoding="utf-8",
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.returncode:
        raise AssertionError(f"{command} exited with {p.returncode}\n{p.stdout}")
    return p.stdout


def workspace(test, osm):
    """Directory with a copy of the scripts and `osm` as the downloaded region."""
    directory = tempfile.mkdtemp()
    test.addClassCleanup(shutil.rmtree, directory)
    for name in ("addons/data", "addons/tests", "build", "scripts"):
        shutil.copytree(os.path.join(REPO, name), os.path.join(directory, name),
                        ignore=shutil.ignore_patterns("out", "__pycache__"))
    os.mkdir(os.path.join(directory, "region"))
    osm.write(os.path.join(directory, "region", "region.osm"))
    run(directory, "osmium", "cat", "region/region.osm", "-o", "region/region.osm.pbf")
    return directory


class Prepare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = workspace(cls, country())
        cls.out = os.path.join(cls.dir, "addons", "data", "out")
        run(cls.dir, "bash", "addons/data/prepare.sh")
        cls.layers = {name: cls.layer(cls.out, name) for name in ("country", "provinces", "communes", "islands")}

    @staticmethod
    def layer(directory, name):
        with open(os.path.join(directory, name + ".geojson"), encoding="utf-8") as f:
            return [(x["properties"], shape(x["geometry"])) for x in json.load(f)["features"]]

    def osm_path(self):
        return os.path.join(self.out, "vietnam.osm.pbf")

    def test_archipelagos_at_every_level(self):
        for a, area in areas():
            for layer, key, name in (("country", "name", "Việt Nam"), ("provinces", "full_name", a["province"]),
                                     ("communes", "full_name", a["zone"])):
                with self.subTest(archipelago=a["name"], name=name):
                    (properties, boundary), = [x for x in self.layers[layer] if x[0][key] == name]
                    self.assertTrue(boundary.covers(area))
                    if layer == "communes":
                        self.assertEqual(properties["province"], a["province"])
            for name, b, lon, lat in islands():
                if b is a:
                    owners = [p["full_name"] for p, g in self.layers["communes"] if g.covers(Point(lon, lat))]
                    self.assertEqual(owners, [a["zone"]], name)

    def test_mainland_is_kept(self):
        provinces = {p["full_name"]: g for p, g in self.layers["provinces"]}
        self.assertTrue(provinces["Thành phố Đà Nẵng"].covers(Point(109.015, 16.25)))
        self.assertTrue(provinces["Tỉnh Khánh Hòa"].covers(Point(108, 12.25)))
        self.assertFalse(self.layers["country"][0][1].covers(Point(109.5, 14)))

    def test_layers(self):
        self.assertEqual({k: len(v) for k, v in self.layers.items()},
                         {"country": 1, "provinces": 34, "communes": 34 * COMMUNES + 2, "islands": len(islands())})
        self.assertNotIn("Viêng Chăn", [p["name"] for p, _ in self.layers["provinces"]])
        commune = next(p for p, _ in self.layers["communes"] if p["full_name"] == "Xã Thử 0.0")
        self.assertEqual(commune, {"name": "Thử 0.0", "full_name": "Xã Thử 0.0", "type": "Xã", "province": "Tỉnh Thử 0"})

    def test_osmium_builds_every_boundary(self):
        """osmium export leaves out an invalid relation without a word."""
        found = [f for f in read_features(os.path.join(self.dir, "region", "addon-admin.geojsonseq"))
                 if f["properties"]["boundary"] == "administrative"]
        self.assertEqual(len(found), 1 + 34 + 34 * COMMUNES + 2)
        for f in found:
            self.assertTrue(shape(f["geometry"]).is_valid, f["properties"])

    def test_osm_file(self):
        def info(key):
            return run(self.out, "osmium", "fileinfo", "-e", "-g", key, "vietnam.osm.pbf").strip()

        self.assertEqual(info("data.objects_ordered"), "yes")
        self.assertEqual(info("data.multiple_versions"), "no")
        self.assertEqual(info("header.option.osmosis_replication_timestamp"), DATE)

        names, zones = set(), 0
        for o in osmium.FileProcessor(self.osm_path()):
            tags = dict(o.tags)
            self.assertFalse([v for v in tags.values() if FOREIGN_SCRIPT.search(v)], tags)
            if o.is_node():
                names.add(tags.get("name"))
                if tags.get("name") == "Tỉnh Cũ":
                    self.assertNotIn("place", tags)
            zones += tags.get("name", "").startswith("Đặc khu ")
        self.assertEqual(zones, 2)
        self.assertLessEqual({n for n, *_ in islands()} | {a["name"] for a, _ in areas()} | {"Biển Đông"}, names)
        self.assertFalse(names & {"Đảo Vĩnh Hưng", "Itu Aba", "Tam Sa"})

    def test_country_grid(self):
        with gzip.open(os.path.join(self.out, "country_osm_grid.sql.gz"), "rt", encoding="utf-8") as f:
            sql = f.read()
        (code, wkb), = re.findall(r"SELECT '(\w+)', [\d.]+, public\.ST_Subdivide\('([0-9A-F]+)'::public\.geometry", sql)
        self.assertEqual(code, "vn")
        grid = shapely.from_wkb(wkb)
        self.assertEqual(shapely.get_srid(grid), 4326)  # as the places Nominatim compares it with
        self.assertTrue(grid.is_valid)
        for a, area in areas():
            self.assertTrue(grid.covers(area), a["name"])
        self.assertFalse(grid.covers(Point(104, 16.2)))

    def test_gdal_reads_the_result(self):
        found = run(self.out, "ogrinfo", "-ro", "-so", "-al", "vietnam-admin.gpkg")
        counts = dict(zip(re.findall(r"^Layer name: (\w+)", found, re.M), re.findall(r"^Feature Count: (\d+)", found, re.M)))
        self.assertEqual(counts, {k: str(len(v)) for k, v in self.layers.items()})
        # The columns used by addons/gis/sql/functions.sql. GDAL refuses blocks compressed over 100 times, which
        # real data never reaches but thousands of nearly identical communes do.
        run(self.dir, "osmium", "cat", self.osm_path(), "-f", "pbf,pbf_compression=none", "-o", "region/plain.osm.pbf")
        found = run(self.dir, "ogrinfo", "-ro", "region/plain.osm.pbf", "points")
        for column in ("osm_id", "name", "place", "highway", "barrier", "man_made", "ref", "other_tags"):
            self.assertRegex(found, rf"(?m)^{column}: String")
        self.assertIn('"amenity"=>"cafe"', found)

    def test_check_fails_without_the_additions(self):
        with tempfile.TemporaryDirectory() as before:
            run(self.dir, sys.executable, "addons/data/admin_layers.py", "region/admin.geojsonseq", before)
            shutil.copy(os.path.join(self.dir, "region", "vietnam.osm.pbf"), before)
            p = subprocess.run([sys.executable, "-B", "addons/tests/check_data.py", before], cwd=self.dir,
                               encoding="utf-8", stdout=subprocess.PIPE)
        self.assertEqual(p.returncode, 1)
        for text in ("0 boundaries named Đặc khu Hoàng Sa", "Quần đảo Hoàng Sa is not inside Thành phố Đà Nẵng",
                     "Quần đảo Trường Sa is not inside Tỉnh Khánh Hòa", "Quần đảo Trường Sa is not inside Việt Nam",
                     "Đá Len Đao is not inside Đặc khu Trường Sa", "names missing"):
            self.assertIn(text, p.stdout)


class BoundaryAcrossAnArea(unittest.TestCase):
    """No boundary crosses the edge of an area today. One that does has to stay whole and valid."""

    def test_da_nang_reaching_into_hoang_sa(self):
        directory = workspace(type(self), country(coast=111.5))

        def export(source):
            run(directory, "osmium", "export", source, "--geometry-types=polygon", "-f", "geojsonseq", "-o", source + ".seq")
            return {f["properties"]["name"]: shape(f["geometry"])
                    for f in read_features(os.path.join(directory, source + ".seq"))}

        source = "region/region.osm.pbf"
        export(source)
        run(directory, sys.executable, "addons/data/add_sovereignty.py", source + ".seq", source, "region/add.osc")
        run(directory, "osmium", "apply-changes", source, "region/add.osc", "-o", "region/after.osm.pbf")
        found = export("region/after.osm.pbf")
        hoang_sa = areas()[0][1]
        for name in ("Việt Nam", "Thành phố Đà Nẵng", "Đặc khu Hoàng Sa"):
            with self.subTest(name=name):
                self.assertTrue(found[name].is_valid)
                self.assertGreater(found[name].intersection(hoang_sa).area / hoang_sa.area, 0.99)
                for island, a, lon, lat in islands():
                    if a["group"] == "hoang-sa":
                        self.assertTrue(found[name].covers(Point(lon, lat)), island)
        self.assertTrue(found["Thành phố Đà Nẵng"].covers(Point(110, 16.25)))


if __name__ == "__main__":
    unittest.main()
