"""Validate review requests without starting PostGIS."""
import unittest

from addons.roads import server


class TestReview(unittest.TestCase):
    def setUp(self):
        self.point = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [108, 16]},
                      "properties": {"code": "detour", "regression": True}}
        self.body = {"version": 0, "data": {"type": "FeatureCollection", "features": [
            self.point, {"type": "Feature", "geometry": None, "properties": {"review": "confirmed"}},
            {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[108, 16], [108, 17]]}}]}}

    def test_counts(self):
        stats = server.validate(self.body)
        self.assertEqual(stats["by_review"], {"open": 2, "confirmed": 1})
        self.assertEqual(stats["by_code"], {"detour": 1})
        self.assertEqual(stats["regressions"], 1)

    def test_invalid_geometry(self):
        for coords in ([108, 91], [True, 16], [1000, 16], [108], None, [float("nan"), 16]):
            self.point["geometry"]["coordinates"] = coords
            with self.assertRaises(server.Problem):
                server.validate(self.body)

    def test_invalid_input(self):
        for key, value in (("version", -1), ("version", False), ("note", "a" * 1001), ("data", {})):
            with self.assertRaises(server.Problem):
                server.validate(dict(self.body, **{key: value}))

    def test_paths(self):
        self.assertEqual(server.DATASET.fullmatch("/api/datasets/abc-1/versions/2")[3], "2")
        for path in ("../view", "x/y", "name/versions/0", "abc#"):
            self.assertIsNone(server.DATASET.fullmatch("/api/datasets/" + path))
