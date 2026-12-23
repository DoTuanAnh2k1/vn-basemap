"""Test addons/terrain/download.py without the network. Run it the same way as test_data.py."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from http.client import IncompleteRead
from unittest import mock

from pmtiles.reader import MmapSource, Reader
from shapely.geometry import box, mapping

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "terrain"))
import download  # noqa: E402

HOANG_SA = box(110.9, 15.5, 113.2, 17.3)
PLACES = ((111.6, 16.533), (112.339, 16.834))


def picture(url, timeout):
    """Stands for urlopen: a tile holds its own address."""
    return io.BytesIO(url.split("terrarium/")[1].encode())


class Download(unittest.TestCase):
    def test_tile_bounds(self):
        for tile, expected in (((0, 0, 0), (-180, -85.0511288, 180, 85.0511288)), ((1, 1, 0), (0, 0, 180, 85.0511288)),
                               ((2, 3, 1), (90, 0, 180, 66.5132604))):
            for a, b in zip(download.tile_bounds(*tile), expected):
                self.assertAlmostEqual(a, b, places=6)

    def test_children_cover_their_parent(self):
        west, south, east, north = zip(*(download.tile_bounds(*t) for t in download.children(7, 103, 56)))
        for a, b in zip((min(west), min(south), max(east), max(north)), download.tile_bounds(7, 103, 56)):
            self.assertAlmostEqual(a, b)

    def test_tiles_over(self):
        tiles = download.tiles_over(HOANG_SA, 8)
        self.assertEqual(len(tiles), len(set(tiles)))
        self.assertEqual({z for z, _, _ in tiles}, set(range(9)))
        for lon, lat in PLACES:
            for z in range(9):
                bounds = [download.tile_bounds(*t) for t in tiles if t[0] == z]
                self.assertTrue(any(w <= lon <= e and s <= lat <= n for w, s, e, n in bounds), (lon, lat, z))
        # 2.3 by 1.8 degrees, tiles of 1.4 degrees
        self.assertLessEqual(len([t for t in tiles if t[0] == 8]), 9)

    def test_fetch_retries(self):
        with tempfile.TemporaryDirectory() as cache, mock.patch("time.sleep"):
            short = mock.MagicMock()
            short.__enter__.return_value.read.side_effect = IncompleteRead(b"half")
            with mock.patch("urllib.request.urlopen", side_effect=[OSError("reset"), short, io.BytesIO(b"tile")]) as get:
                download.fetch((3, 6, 3), cache)
                download.fetch((3, 6, 3), cache)  # already there
                self.assertEqual(get.call_count, 3)
            with open(os.path.join(cache, "3-6-3.png"), "rb") as f:
                self.assertEqual(f.read(), b"tile")
            with mock.patch("urllib.request.urlopen", side_effect=OSError("down")), self.assertRaises(SystemExit):
                download.fetch((3, 6, 4), cache)
            self.assertEqual(os.listdir(cache), ["3-6-3.png"])

    def test_archive(self):
        with tempfile.TemporaryDirectory() as out, mock.patch.dict(os.environ, MAX_ZOOM="6"), \
                contextlib.redirect_stdout(io.StringIO()):
            source = os.path.join(out, "coverage.geojson")
            with open(source, "w") as f:
                json.dump({"features": [{"geometry": mapping(HOANG_SA)}]}, f)
            with mock.patch("urllib.request.urlopen", side_effect=picture):
                download.main(source, out)
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("downloaded twice")):
                download.main(source, out)
            self.assertFalse(os.path.exists(os.path.join(out, "cache")))
            with open(os.path.join(out, "elevation.pmtiles"), "rb") as f:
                reader = Reader(MmapSource(f))
                self.assertEqual((reader.header()["min_zoom"], reader.header()["max_zoom"]), (0, 6))
                self.assertEqual(reader.metadata()["encoding"], "terrarium")
                self.assertEqual(reader.get(6, 51, 29), b"6/51/29.png")
                self.assertIsNone(reader.get(6, 0, 0))


if __name__ == "__main__":
    unittest.main()
