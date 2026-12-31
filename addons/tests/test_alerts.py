"""GPS replay with synthetic points. No routing engine needed."""
from datetime import datetime
import unittest

from addons.roads.alerts import replay, value

NOW = datetime(2026, 12, 31, 8)
LINE = [[108, 16], [108.001, 16], [108.002, 16], [108.002, 16.001]]
ROUTE = {"type": "Feature", "geometry": {"type": "LineString", "coordinates": LINE},
         "properties": {"way_ids": [1, 1, 2]}}


def run(route=ROUTE, xy=LINE[2], **tags):
    props = {"way_id": 1, "heading": 90, "review": "confirmed", **tags}
    sign = {"type": "Feature", "properties": props, "geometry": {"type": "Point", "coordinates": xy}}
    return [f["properties"] for f in replay(route, {"features": [sign]}, NOW, ahead=150)["features"]]


class AlertsTest(unittest.TestCase):
    def test_projection(self):
        event, = run(category="speed_camera")
        self.assertFalse(event["review"])
        self.assertEqual(event["index"], 1)
        self.assertAlmostEqual(event["distance_m"], 107, delta=1)
        self.assertEqual(run(xy=[108, 16.01], access="no"), [])

    def test_applicability(self):
        for tags in (dict(heading=270), dict(way_id=2), dict(applies_to="hgv"),
                     dict(review="dismissed"), dict(motorcar="yes")):
            self.assertEqual(run(access="no", **tags), [])

    def test_turn(self):
        self.assertEqual(run(restriction="no_left_turn", to_way_id=2)[0]["kind"], "turn")
        self.assertEqual(run(restriction="only_left_turn", to_way_id=2), [])
        self.assertTrue(run(restriction="no_left_turn")[0]["review"])

    def test_review(self):
        self.assertTrue(run(review="pending", access="no")[0]["review"])
        self.assertTrue(run(route=ROUTE["geometry"], access="no")[0]["review"])
        self.assertEqual(run(**{"access:conditional": "no @ (PH)"})[0]["kind"], "review")

    def test_arrival_time(self):
        tags = {"access:conditional": "no @ (Mo-Fr 08:00-09:00)",
                "maxspeed": 50, "maxspeed:conditional": "30 @ (Th 08:00-08:10)"}
        self.assertEqual([e["kind"] for e in run(**tags)], ["closure", "speed"])
        self.assertEqual(run(maxspeed=40), [])

    def test_overnight(self):
        tags = {"access:conditional": "no @ (We 22:00-09:00)"}
        self.assertEqual(value(tags, "access", NOW), "no")
        self.assertIsNone(value(tags, "access", NOW.replace(hour=9)))

    def test_bad_route(self):
        with self.assertRaises(ValueError):
            run(route={**ROUTE, "properties": {"way_ids": []}})
