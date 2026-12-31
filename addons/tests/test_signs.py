"""Traffic inventory on synthetic OSM objects."""
import unittest

from addons.roads.signs import inventory
from addons.roads.catalog import describe


POINT = (108.2, 16.05)
LINE = [POINT, (108.21, 16.06)]


class InventoryTests(unittest.TestCase):
    def test_sign(self):
        tags = {"traffic_sign": "VN:P.127", "direction": "90", "name": "ignored"}
        feature = inventory("node", 12, tags, POINT)
        self.assertEqual(feature["id"], "node/12")
        self.assertEqual(feature["geometry"], {"type": "Point", "coordinates": POINT})
        self.assertEqual(feature["properties"], {
            "osm_type": "node", "osm_id": 12, "category": "traffic_sign",
            "traffic_sign": "VN:P.127", "direction": "90",
            "sign_standard": "QCVN 41:2024/BGTVT", "sign_code": "P.127",
            "sign_label": "Giới hạn tốc độ", "sign_check": "verify_speed",
        })

    def test_catalog(self):
        self.assertEqual(describe("vn:p123A")["sign_code"], "P.123a")
        self.assertEqual(describe("VN:P.127[60]", "50")["sign_check"], "speed_conflict")
        self.assertNotIn("sign_check", describe("VN:P.127[60]", "60"))
        for raw in ("US:P.127", "P.123a;P.123b", "P.999"):
            self.assertEqual(describe(raw), {"sign_check": "unmapped"})

    def test_camera(self):
        tags = {"highway": "speed_camera", "camera:direction": "120", "maxspeed": "50"}
        props = inventory("node", 5, tags, POINT)["properties"]
        self.assertEqual(props["category"], "speed_camera")
        self.assertEqual(props["camera:direction"], "120")
        self.assertEqual(props["maxspeed"], "50")

    def test_qualified_rules(self):
        tags = {"highway": "primary", "maxspeed:forward": "60", "lanes": "3", "oneway": "-1",
                "turn:lanes:forward": "left|through", "hgv:conditional": "no @ (06:00-09:00)"}
        feature = inventory("way", 12, tags, LINE)
        self.assertEqual(feature["id"], "way/12")
        self.assertEqual(feature["geometry"], {"type": "LineString", "coordinates": LINE})
        self.assertEqual(feature["properties"], {
            "osm_type": "way", "osm_id": 12, "category": "road_rules", **tags,
        })

    def test_no_inferred_limits(self):
        for tags in ({"highway": "stop"}, {"highway": "traffic_signals"}, {"traffic_sign:forward": "stop"}):
            self.assertNotIn("maxspeed", inventory("node", 1, tags, POINT)["properties"])

    def test_skip(self):
        for tags in ({"highway": "primary"}, {"railway": "rail", "maxspeed": "80"},
                     {"highway": "pedestrian", "area": "yes", "access": "private"}):
            self.assertIsNone(inventory("way", 1, tags, LINE))
        self.assertIsNone(inventory("way", 1, {"highway": "primary", "lanes": "2"}, [POINT]))
        self.assertIsNone(inventory("node", 1, {"access": "private"}, POINT))
