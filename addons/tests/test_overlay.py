"""Static road changes and isolated offline graph input."""
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

from addons.roads.overlay import build, edit_way, junction, plan

LINE = [[108.0, 16.0], [108.1, 16.0]]


def change(**kwargs):
    p = {"review": "confirmed", **kwargs}
    if "restriction" in p:
        p.update(way_id=1, to_way_id="2")
        kind, xy = "Point", LINE[-1]
    else:
        p.update(osm_id="1", osm_type="way")
        kind, xy = "LineString", LINE
    return {"type": "Feature", "properties": p, "geometry": {"type": kind, "coordinates": xy}}


def collection(*changes):
    return {"type": "FeatureCollection", "features": list(changes)}


class OverlayTest(unittest.TestCase):
    def test_reviewed(self):
        roads, turns = plan(collection(change(maxspeed=30), change(review="dismissed", access="no"),
                                       change(restriction="no_left_turn")))
        self.assertEqual(roads[1], ({"maxspeed": "30"}, LINE))
        self.assertEqual(turns[1], (2, "no_left_turn", LINE[-1], None))

    def test_reject(self):
        for item in (change(access="yes"), change(maxspeed="signals"), change(maxspeed=-10),
                     change(access="no", heading=0), change(restriction="unknown"),
                     change(maxspeed="50", sample=True), change(review="open", maxspeed="30"),
                     change(**{"access:conditional": "no @ (Mo-Fr)"})):
            with self.assertRaises(ValueError):
                plan(collection(item))
        with self.assertRaises(ValueError):
            plan(collection(change(maxspeed=50), change(access="no")))

    def test_preserve(self):
        self.assertEqual(edit_way({"name": "Test"}, {"access": "no"}), {"name": "Test", "access": "no"})
        with self.assertRaises(ValueError):
            edit_way({"motorcar": "yes"}, {"access": "no"})
        with self.assertRaises(ValueError):
            edit_way({"maxspeed:forward": "40"}, {"maxspeed": "30"})

    def test_junction(self):
        self.assertEqual(junction(1, 2, {1: [1, 2], 2: [3, 2]}), 2)
        for line in ([3, 4], [3, 2, 4], [1, 2], [2, 3, 2]):
            with self.assertRaises(ValueError):
                junction(1, 2, {1: [1, 2], 2: line})

    @unittest.skipUnless(shutil.which("osmium") and importlib.util.find_spec("osmium"), "Needs data image")
    def test_pbf(self):
        import osmium
        from osmium.osm import mutable

        with tempfile.TemporaryDirectory() as tmp:
            source, out = (Path(tmp) / f"{name}.osm.pbf" for name in ("source", "result"))
            writer = osmium.SimpleWriter(str(source))
            for i, point in enumerate(LINE + [[108.1, 16.1]], 1):
                writer.add_node(mutable.Node(id=i, version=1, location=tuple(point)))
            for i in (1, 2):
                writer.add_way(mutable.Way(id=i, version=1, nodes=[i, i + 1], tags={"highway": "primary"}))
            writer.close()
            before = source.read_bytes()
            changes = collection(change(maxspeed=40), change(restriction="no_left_turn"))
            build(source, out, changes)
            self.assertEqual(source.read_bytes(), before)
            tags = [dict(obj.tags) for obj in osmium.FileProcessor(str(out)) if not obj.is_node()]
            self.assertEqual(tags, [{"highway": "primary", "maxspeed": "40"}, {"highway": "primary"},
                                    {"type": "restriction", "restriction": "no_left_turn"}])
            with self.assertRaises(ValueError):
                build(out, source, changes)
            self.assertEqual(source.read_bytes(), before)
