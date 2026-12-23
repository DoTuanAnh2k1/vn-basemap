"""Test addons/imagery on made-up files, without the network. Run it the same way as test_data.py."""
import contextlib
import io
import json
import os
import re
import struct
import sys
import tempfile
import unittest
import urllib.error
import zlib
from unittest import mock

import numpy as np
from PIL import Image
from pmtiles.reader import MmapSource, Reader
from shapely.geometry import box, mapping

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "imagery"))
import build_tiles  # noqa: E402
from cog import Cog  # noqa: E402

LANDCOVER, SATELLITE = build_tiles.LAYERS
CODES = np.array(list(build_tiles.CLASSES), np.uint8)
HOANG_SA = box(110.9, 15.5, 113.2, 17.3)
BLOCK = 64


def tiff(levels, predictor=1):
    """A cloud-optimised GeoTIFF of these arrays (rows, columns, bands), full size first."""
    kind = levels[0].dtype
    images = []
    for a in levels:
        rows, columns = (-(-n // BLOCK) for n in a.shape[:2])
        whole = np.zeros((rows * BLOCK, columns * BLOCK, a.shape[2]), kind)
        whole[:a.shape[0], :a.shape[1]] = a
        if predictor == 2:
            whole = whole.reshape(rows * BLOCK, columns, BLOCK, -1)
            whole = np.diff(whole, axis=2, prepend=np.zeros_like(whole[:, :, :1])).reshape(rows * BLOCK, columns * BLOCK, -1)
        images.append([zlib.compress(whole[r * BLOCK:(r + 1) * BLOCK, c * BLOCK:(c + 1) * BLOCK].tobytes())
                       for r in range(rows) for c in range(columns)])
    # Directories, then their arrays, then the blocks from the smallest image to the full size.
    entries = 11
    arrays_at = 8 + len(levels) * (2 + 12 * entries + 4)
    data_at = arrays_at + sum(8 * len(blocks) + 2 * levels[0].shape[2] for blocks in images)
    offsets, at = {}, data_at
    for i in reversed(range(len(levels))):
        offsets[i] = [at + sum(map(len, images[i][:n])) for n in range(len(images[i]))]
        at += sum(map(len, images[i]))
    head, arrays = struct.pack("<4sI", b"II*\0", 8), b""

    def entry(tag, code, values):
        nonlocal arrays
        data = struct.pack(f"<{len(values)}{code}", *values)
        if len(data) > 4:
            data, arrays = struct.pack("<I", arrays_at + len(arrays)), arrays + data
        return struct.pack("<HHI4s", tag, {"H": 3, "I": 4}[code], len(values), data)

    for i, a in enumerate(levels):
        tags = [entry(256, "H", [a.shape[1]]), entry(257, "H", [a.shape[0]]), entry(258, "H", [kind.itemsize * 8] * a.shape[2]),
                entry(259, "H", [8]), entry(277, "H", [a.shape[2]]), entry(284, "H", [1]), entry(317, "H", [predictor]),
                entry(322, "H", [BLOCK]), entry(323, "H", [BLOCK]), entry(324, "I", offsets[i]), entry(325, "I", list(map(len, images[i])))]
        following = 8 + (i + 1) * (2 + 12 * entries + 4) if i + 1 < len(levels) else 0
        head += struct.pack("<H", entries) + b"".join(tags) + struct.pack("<I", following)
    return (head + arrays).ljust(data_at, b"\0") + b"".join(b for i in reversed(range(len(levels))) for b in images[i])


def class_at(lon, lat):
    """Squares of a fifth of a degree, each of one class."""
    return CODES[(np.floor(lon * 5).astype(int) + 3 * np.floor(lat * 5).astype(int)) % len(CODES)]


class Bucket:
    """Stands for urlopen. Holds 111-114° E, 15-18° N only. `down` makes it fail after that many answers."""

    def __init__(self, down=None):
        self.down, self.asked = down, []
        width = 600
        lon, lat = 111 + (np.arange(width) + 0.5) * 3 / width, 18 - (np.arange(width) + 0.5) * 3 / width
        classes = class_at(lon[None, :], lat[:, None])[..., None]
        self.files = {"N15E111_Map": tiff([classes, classes[::2, ::2]])}
        colour = np.zeros((200, 200, 4), np.uint16)
        colour[:, :100] = (3000, 750, 0, 60000)  # the east half has no data
        self.files["N16E112_S2RGBNIR"] = tiff([colour, colour[::2, ::2]], predictor=2)

    def __call__(self, request, timeout):
        name = re.search(r"v200_(\w+)\.tif$", request.full_url)[1]
        if self.down is not None and len(self.asked) >= self.down:
            raise OSError("down")
        self.asked.append(name)
        if name not in self.files:
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)
        start, end = map(int, request.get_header("Range")[6:].split("-"))
        answer = io.BytesIO(self.files[name][start:end + 1])
        answer.status = 206
        return answer


class Pixels(unittest.TestCase):
    def test_majority(self):
        def one(*four):
            return int(build_tiles.majority(np.array(four, np.uint8).reshape(2, 2))[0, 0])
        for four, expected in (((10, 10, 10, 10), 10), ((10, 80, 80, 80), 80), ((50, 10, 40, 10), 10), ((50, 40, 10, 10), 10),
                               ((10, 10, 40, 80), 10), ((50, 10, 40, 80), 50), ((0, 0, 0, 50), 50), ((0, 0, 0, 0), 0),
                               ((0, 0, 10, 10), 10), ((10, 0, 0, 0), 10)):
            self.assertEqual(one(*four), expected, four)

    def test_majority_never_makes_a_new_class(self):
        a = np.random.default_rng(1).choice(np.append(CODES, 0), (512, 512)).astype(np.uint8)
        self.assertLessEqual(set(np.unique(build_tiles.majority(a))), {0, *CODES.tolist()})

    def test_average_leaves_out_missing_pixels(self):
        a = np.zeros((2, 2, 4), np.uint8)
        self.assertEqual(build_tiles.average(a)[0, 0].tolist(), [0, 0, 0, 0])
        a[0, 0], a[1, 1] = (255, 100, 0, 255), (253, 50, 0, 255)
        self.assertEqual(build_tiles.average(a)[0, 0].tolist(), [254, 75, 0, 255])

    def test_natural_colour(self):
        pixels = np.array([[0, 0, 0, 9], [1, 0, 0, 0], [65535, 3000, 300, 0]], np.uint16)
        out = build_tiles.natural_colour(pixels)
        self.assertEqual(out[:, 3].tolist(), [0, 255, 255])
        self.assertEqual(out[2, :2].tolist(), [255, 255])
        self.assertTrue(0 < out[2, 2] < 255)
        self.assertTrue((np.diff(build_tiles.TONES.astype(int)) >= 0).all())

    def test_missing_pixels_do_not_darken_the_edge(self):
        a = np.zeros((256, 256, 4), np.uint8)
        a[:, :101] = (200, 180, 160, 255)
        out = np.asarray(Image.open(io.BytesIO(build_tiles.webp(a))).convert("RGBA")).astype(int)
        self.assertLess(abs(out[:, :101, :3] - (200, 180, 160)).max(), 8)
        self.assertEqual((out[:, :101, 3].min(), out[:, 101:, 3].max()), (255, 0))

    def test_groups(self):
        self.assertEqual(build_tiles.groups(np.array([4, 4, 5, 7, 7])), [(4, slice(0, 2)), (5, slice(2, 3)), (7, slice(3, 5))])


class Files(unittest.TestCase):
    def test_read_a_block(self):
        rng = np.random.default_rng(2)
        for kind, bands, predictor in ((np.uint8, 1, 1), (np.dtype("<u2"), 4, 2)):
            a = rng.integers(0, np.iinfo(kind).max, (150, 150, bands), kind)
            data = tiff([a, a[::2, ::2]], predictor)
            cog = Cog(data[:4096])
            self.assertEqual((cog.widths, cog.bands), ([150, 75], bands))
            self.assertEqual([cog.level(w) for w in (151, 150, 76, 75, 1)], [0, 0, 0, 1, 1])
            offset, size = cog.position(0, 1, 2)
            block = cog.decode(data[offset:offset + size])
            np.testing.assert_array_equal(block[:22], a[128:, 64:128])
            self.assertFalse(block[22:].any())

    def test_refuse_other_files(self):
        data = tiff([np.zeros((150, 150, 1), np.uint8)])
        for bad in (b"<html>", data[:60], data.replace(struct.pack("<HHIH", 259, 3, 1, 8), struct.pack("<HHIH", 259, 3, 1, 5))):
            with self.assertRaises(ValueError):
                Cog(bad)

    def test_names(self):
        self.assertTrue(LANDCOVER.file(105, 6).endswith("/map/ESA_WorldCover_10m_2021_v200_N06E105_Map.tif"))
        self.assertTrue(SATELLITE.file(112, 8).endswith("/2021/N08/ESA_WorldCover_10m_2021_v200_N08E112_S2RGBNIR.tif"))

    def test_zoom_fits_the_overviews(self):
        for layer, widths in ((LANDCOVER, (36000, 18000, 9000, 4500, 2250)), (SATELLITE, (12000, 6000, 3000, 1500, 750))):
            for i, width in enumerate(widths):
                self.assertTrue(width / 1.1 < layer.width_needed(14 - i) <= width)

    def test_fetch(self):
        class Answer(io.BytesIO):
            status = 206
        whole = Answer(b"whole file")
        whole.status = 200
        with mock.patch("time.sleep"):
            with mock.patch("urllib.request.urlopen", side_effect=[OSError("reset"), whole, Answer(b"part")]):
                self.assertEqual(build_tiles.fetch("https://a/b", 5, 4), b"part")
            with mock.patch("urllib.request.urlopen", side_effect=OSError("down")), self.assertRaises(SystemExit):
                build_tiles.fetch("https://a/b", 5, 4)


class Tiles(unittest.TestCase):
    def test_pixels_are_inside_their_tile(self):
        for z, x, y in ((8, 207, 116), (14, 13296, 7435)):
            west, south, east, north = build_tiles.tile_bounds(z, x, y)
            lon, lat = build_tiles.longitudes(z, x, 256), build_tiles.latitudes(z, y, 256)
            self.assertTrue(west < lon[0] < lon[-1] < east and north > lat[0] > lat[-1] > south)
            self.assertAlmostEqual(lon[0] - west, east - lon[-1], places=9)

    def run_main(self, out, bucket, landcover="8", satellite="8", area=HOANG_SA):
        source = os.path.join(out, "coverage.geojson")
        with open(source, "w") as f:
            json.dump({"features": [{"geometry": mapping(area)}]}, f)
        with mock.patch.dict(os.environ, LANDCOVER_MAX_ZOOM=landcover, SATELLITE_MAX_ZOOM=satellite), mock.patch("time.sleep"), \
                mock.patch.object(build_tiles, "CHUNK", 2), mock.patch("urllib.request.urlopen", side_effect=bucket), contextlib.redirect_stdout(io.StringIO()):
            build_tiles.main(source, out)

    def picture(self, out, name, lon, lat, zoom):
        """The tile over a place, and the place in it."""
        with open(os.path.join(out, name + ".pmtiles"), "rb") as f:
            x = (lon + 180) / 360 * 2 ** zoom
            y = (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * 2 ** zoom
            data = Reader(MmapSource(f)).get(zoom, int(x), int(y))
        return Image.open(io.BytesIO(data)), int(x % 1 * 256), int(y % 1 * 256)

    def test_archives(self):
        with tempfile.TemporaryDirectory() as out:
            bucket = Bucket()
            self.run_main(out, bucket)
            count = len(bucket.asked)
            self.run_main(out, bucket)
            self.assertEqual(len(bucket.asked), count, "downloaded twice")
            self.assertEqual(sorted(os.listdir(out)), ["coverage.geojson", "landcover.done", "landcover.pmtiles", "satellite.done", "satellite.pmtiles"])

            # Middle of squares of one class, over the whole file: every pixel is in its place.
            for lon in np.arange(111.1, 113.2, 0.2):
                for lat in np.arange(15.5, 17.3, 0.2):
                    tile, x, y = self.picture(out, "landcover", lon, lat, 8)
                    self.assertEqual(tile.getpixel((x, y)), class_at(lon, lat), (lon, lat))
            code = tile.getpixel((x, y))
            self.assertEqual(tile.convert("RGBA").getpixel((x, y)), (*build_tiles.CLASSES[code], 255))
            for zoom in range(8):
                tile, _, _ = self.picture(out, "landcover", 112, 16.5, zoom)
                self.assertLessEqual({c for _, c in tile.getcolors()}, {0, *CODES.tolist()})
                self.assertGreater(len(tile.getcolors()), 1)

            tile, x, y = self.picture(out, "landcover", 110.95, 16.5, 8)
            self.assertEqual(tile.convert("RGBA").getpixel((x, y))[3], 0, "no file there: transparent")
            for zoom in (0, 5, 8):
                tile, x, y = self.picture(out, "satellite", 112.2, 16.6, zoom)
                seen = tile.convert("RGBA").getpixel((x, y))
                if zoom:
                    self.assertEqual((seen[0] > 240, 80 < seen[1] < 130, seen[2] < 25, seen[3]), (True, True, True, 255), (zoom, seen))
            tile, x, y = self.picture(out, "satellite", 112.8, 16.6, 8)
            self.assertEqual(tile.convert("RGBA").getpixel((x, y))[3], 0, "zeros in the file: transparent")

            for name in ("landcover", "satellite"):
                with open(os.path.join(out, name + ".pmtiles"), "rb") as f:
                    reader = Reader(MmapSource(f))
                    self.assertEqual((reader.header()["min_zoom"], reader.header()["max_zoom"]), (0, 8))
                    for part in ("© ESA WorldCover project 2021", "Contains modified Copernicus Sentinel data (2021)", "CC BY 4.0"):
                        self.assertIn(part, reader.metadata()["attribution"])
                    self.assertIsNone(reader.get(8, 0, 0))

    def test_resume(self):
        with tempfile.TemporaryDirectory() as whole, tempfile.TemporaryDirectory() as out:
            normal = Bucket()
            self.run_main(whole, normal)
            again = []
            for down in (2, 5, 9):
                again.append(Bucket(down))
                with self.assertRaises(SystemExit):
                    self.run_main(out, again[-1])
            again.append(Bucket())
            self.run_main(out, again[-1])
            self.assertEqual(sum(len(b.asked) for b in again), len(normal.asked), "asked again for something it had")
            for name in ("landcover", "satellite"):
                with open(os.path.join(whole, name + ".pmtiles"), "rb") as a, open(os.path.join(out, name + ".pmtiles"), "rb") as b:
                    a, b = Reader(MmapSource(a)), Reader(MmapSource(b))
                    for tile in build_tiles.tiles_over(build_tiles.prep(HOANG_SA), 8):
                        self.assertEqual(a.get(*tile), b.get(*tile), tile)

    def test_another_zoom_starts_over(self):
        with tempfile.TemporaryDirectory() as out:
            with self.assertRaises(SystemExit):
                self.run_main(out, Bucket(5))
            for zoom in ("7", "2", "0"):
                self.run_main(out, Bucket(), zoom, zoom)
                with open(os.path.join(out, "landcover.pmtiles"), "rb") as f:
                    self.assertEqual(Reader(MmapSource(f)).header()["max_zoom"], int(zoom))
            for bad in ("15", "-1"):
                with self.assertRaises(SystemExit):
                    self.run_main(out, Bucket(), bad)

    def test_nothing_there(self):
        """The open sea around An Bang and Chu Thap has no files at all."""
        with tempfile.TemporaryDirectory() as out:
            self.run_main(out, Bucket(), area=box(112.8, 7.8, 113, 9.6))
            for name in ("landcover", "satellite"):
                tile, _, _ = self.picture(out, name, 112.921, 7.892, 8)
                self.assertEqual(tile.convert("RGBA").getextrema()[3], (0, 0))


if __name__ == "__main__":
    unittest.main()
