import csv
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from addons.roads.network import Network
from addons.roads.review import export


class NetworkTest(unittest.TestCase):
    def setUp(self):
        self.net = Network({10: [1, 2], 11: [3, 4], 12: [2, 5]},
                           {1: (108, 16), 2: (108.01, 16), 3: (108.005, 15.99),
                            4: (108.005, 16.01), 5: (108.02, 16)})

    def test_crossing(self):
        self.assertEqual(list(self.net.crossings()), [(11, 10, (108.005, 16))])

    def test_components(self):
        self.assertEqual(list(self.net.islands(lambda xy: True)), [(11, 1)])
        self.assertEqual(list(self.net.islands(lambda xy: xy[1] >= 16)), [])

    def test_link(self):
        def suggest(x):
            feature = {"properties": {"direction": "backward"}, "geometry": {"coordinates": [x, 16.00001]}}
            self.net.suggest(feature)
            return feature["properties"]
        self.assertEqual(suggest(108.001)["heading"], 270)
        self.assertEqual(suggest(108.001)["way_id"], 10)
        self.assertEqual(suggest(108.005)["link_status"], "ambiguous")
        self.assertNotIn("way_id", suggest(108.005))
        self.assertEqual(suggest(109)["link_status"], "unmatched")

    def test_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            def dataset(name, refs):
                path = folder / name
                path.write_text(json.dumps({"features": [
                    {"properties": {"osm_type": "node", "osm_id": i, "other_way": 42,
                                    "code": "possible_gap", "review": "dismissed" if i == 3 else "open"},
                     "geometry": {"coordinates": [108, 16]}} for i in refs]}))
                return path
            with patch("addons.roads.review.build_opener") as opener:
                opener.return_value.open.return_value = BytesIO(b'<osm version="0.6"/>')
                export(dataset("now", [1, 2, 3]), folder, dataset("then", [1, 4]), 8088)
                self.assertEqual(opener.return_value.open.call_args.args[0], "http://127.0.0.1:8088/api/interpreter")
            self.assertEqual(ET.parse(folder / "review.osm").getroot().tag, "osm")
            self.assertEqual(len(ET.parse(folder / "review.gpx").findall("{*}wpt")), 2)
            self.assertIn("node(id:1,2);", (folder / "review.ql").read_text())
            self.assertIn("way(id:42);", (folder / "review.ql").read_text())
            with (folder / "review.csv").open(encoding="utf-8-sig") as f:
                self.assertEqual([r["change"] for r in csv.DictReader(f)], ["existing", "new", "new", "absent"])
