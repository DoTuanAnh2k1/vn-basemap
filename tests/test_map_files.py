"""serve.py and build/trim_fonts.py, without a map:  python3 -m unittest tests/test_map_files.py"""
import gzip
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "build")]
import serve  # noqa: E402
import trim_fonts  # noqa: E402


def message(number, value):
    """A protobuf field: a number or bytes."""
    if isinstance(value, int):
        return trim_fonts.encode_varint(number << 3) + trim_fonts.encode_varint(value)
    return trim_fonts.encode_varint(number << 3 | 2) + trim_fonts.encode_varint(len(value)) + value


class Fonts(unittest.TestCase):
    def test_trim(self):
        glyphs = {c: message(3, message(1, c) + message(2, b"x" * 300)) for c in (0x4E00, 0x4E2D)}
        head = message(1, b"Noto Sans") + message(2, b"19968-20223")
        data = message(1, head + b"".join(glyphs.values()))
        self.assertEqual(trim_fonts.trim(data, set(glyphs)), data)
        self.assertEqual(trim_fonts.trim(data, {0x4E2D}), message(1, head + glyphs[0x4E2D]))
        self.assertEqual(trim_fonts.trim(data, set()), message(1, head))


def varints(numbers):
    return b"".join(map(trim_fonts.encode_varint, numbers))


def directory(entries):
    """entries: (tile id, run length, size, offset)"""
    ids, runs, sizes, offsets = zip(*entries)
    deltas = [b - a for a, b in zip((0,) + ids, ids)]
    return gzip.compress(varints([len(ids), *deltas, *runs, *sizes, *(o + 1 for o in offsets)]))


class Tiles(unittest.TestCase):
    def test_tile_ids(self):
        # From the specification of PMTiles
        for zxy, wanted in {(0, 0, 0): 0, (1, 0, 0): 1, (1, 0, 1): 2, (1, 1, 1): 3, (1, 1, 0): 4, (2, 0, 0): 5,
                            (12, 3423, 1763): 19078479}.items():
            self.assertEqual(serve.PMTiles.tile_id(*zxy), wanted, zxy)
        for z in range(6):
            ids = sorted(serve.PMTiles.tile_id(z, x, y) for x in range(2 ** z) for y in range(2 ** z))
            first = (4 ** z - 1) // 3
            self.assertEqual(ids, list(range(first, first + 4 ** z)))

    def test_read(self):
        tiles = b"AABBB"
        leaf = directory([(1, 2, 2, 0), (4, 1, 3, 2)])  # tiles 1 and 2 are the same one, 3 is missing
        root = directory([(0, 1, 2, 0), (1, 0, len(leaf), 0)])
        meta = gzip.compress(b"{}")
        parts, at, places = [root, meta, leaf, tiles], 127, []
        for part in parts:
            places += [at, len(part)]
            at += len(part)
        header = b"PMTiles\x03" + b"".join(n.to_bytes(8, "little") for n in places + [0, 0, 0])
        header += bytes([1, 2, 2, 1, 0, 1]) + bytes(25)
        self.assertEqual(len(header), 127)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.pmtiles")
            with open(path, "wb") as f:
                f.write(header + b"".join(parts))
            t = serve.PMTiles(path)
            self.assertEqual([t.tile(*zxy) for zxy in ((0, 0, 0), (1, 0, 0), (1, 0, 1), (1, 1, 1), (1, 1, 0), (2, 0, 0), (1, 2, 0))],
                             [b"AA", b"AA", b"AA", None, b"BBB", None, None])
            t.data.close()

    def test_files_outside(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "map", "files"))
            for name, text in (("secret", "x"), ("map/config.json", json.dumps({"styles": {}, "data": {}})), ("map/files/a.js", "a")):
                with open(os.path.join(d, name), "w") as f:
                    f.write(text)
            m = serve.Map(os.path.join(d, "map"))
            self.assertEqual(m.answer("/files/a.js", "")[0], b"a")
            for path in ("/files/../../secret", "/files/" + os.path.join(d, "secret"), "/files/", "/files", "/secret"):
                self.assertIsNone(m.answer(path, ""), path)

    def test_release(self):
        for compose in ("compose.yml", "compose.vietnam.yml"):
            version, file, digest = serve.release(compose)
            self.assertRegex(version, r"^\d{4}\.\d{4}\.\d{1,4}$")
            self.assertRegex(file, r"^vn-basemap.*\.tar(\.gz)?$")
            self.assertRegex(digest, "^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
