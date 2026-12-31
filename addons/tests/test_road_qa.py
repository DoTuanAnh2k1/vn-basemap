"""Road topology on small graphs and a complete extract in the add-on image."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from addons.roads.audit import audit, gaps, tag_errors


class Roads(unittest.TestCase):
    def test_gap_to_interior_node(self):
        roads = {10: [1, 2], 20: [3, 4, 5]}
        points = {1: (108, 16), 2: (108.01, 16), 3: (108.01, 15.99),
                  4: (108.01, 16.00002), 5: (108.01, 16.01)}
        self.assertEqual(list(gaps(roads, points, set())), [(2, 4, 2.22)])
        self.assertEqual(list(gaps(roads, points, {2})), [])
        points[4] = (108.01, 16.00003)
        self.assertEqual(list(gaps(roads, points, set())), [])

    def test_shared_node_and_short_segment(self):
        self.assertEqual(list(gaps({1: [1, 2], 2: [2, 3]},
                                   {1: (108, 16), 2: (108, 16.00001), 3: (108, 16.01)}, set())), [])

    def test_tags(self):
        self.assertEqual(list(tag_errors({"lanes": "2", "lanes:forward": "2", "lanes:backward": "1"})),
                         ["conflicting_lane_counts"])
        self.assertEqual(list(tag_errors({"lanes": "0", "oneway": "forward"})),
                         ["check_oneway", "check_lane_count"])
        self.assertEqual(list(tag_errors({"lanes": "3", "lanes:forward": "1", "oneway": "-1"})), [])

    @unittest.skipUnless(shutil.which("osmium") and importlib.util.find_spec("osmium"), "needs data image")
    def test_extract(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "roads.osm"
            source.write_text("""<osm version="0.6">
              <node id="1" lat="16" lon="108"><tag k="highway" v="speed_camera"/></node>
              <node id="2" lat="16" lon="108.01"/>
              <node id="3" lat="16.00002" lon="108.01"/>
              <node id="4" lat="16.01" lon="108.01"/>
              <way id="10"><nd ref="1"/><nd ref="2"/><tag k="highway" v="primary"/>
                <tag k="maxspeed" v="50"/></way>
              <way id="20"><nd ref="3"/><nd ref="4"/><tag k="highway" v="primary"/></way>
              <way id="30"><nd ref="4"/><nd ref="3"/><tag k="highway" v="primary"/></way>
              <relation id="40"><member type="way" ref="10" role="from"/>
                <member type="node" ref="2" role="via"/><member type="way" ref="20" role="to"/>
                <tag k="type" v="restriction"/><tag k="restriction" v="no_left_turn"/></relation>
            </osm>""")
            audit(source, (107.9, 15.9, 108.1, 16.1), root)

            def layer(name):
                return [f["properties"] for f in json.loads((root / (name + ".geojson")).read_text())["features"]]

            self.assertEqual(layer("traffic-points")[0]["category"], "speed_camera")
            self.assertEqual(layer("traffic-lines")[0]["maxspeed"], "50")
            self.assertCountEqual([p["code"] for p in layer("issues")],
                                  ["duplicate_road", "possible_gap", "disconnected_restriction", "isolated_component"])
