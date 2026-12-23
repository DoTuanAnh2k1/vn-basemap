"""Test the loader of the population grid on small made-up rasters. Run it the same way as test_data.py.

The functions in sql/population.sql need PostGIS: check_services.py tests them on the running add-on.
"""
import contextlib
import hashlib
import http.server
import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "gis"))
import fetch  # noqa: E402
import population  # noqa: E402

WEST, NORTH, CELL = 102.25, 23.5, 0.0078125
COLUMNS, ROWS = 40, 1100  # more rows than are read at a time
FILE = bytes(range(256)) * 40
SHA256 = hashlib.sha256(FILE).hexdigest()


class Server(http.server.BaseHTTPRequestHandler):
    """Serves FILE, and closes the connection after 3000 bytes."""
    asked = []

    def do_GET(self):
        self.asked.append(self.headers["Range"])
        first = int((self.headers["Range"] or "bytes=0-")[6:-1])
        self.send_response(404 if "missing" in self.path else 206 if first else 200)
        self.send_header("Content-Length", str(len(FILE) - first))
        self.end_headers()
        self.wfile.write(FILE[first:first + 3000])

    def log_message(self, *args):
        pass


class Fetch(unittest.TestCase):
    def setUp(self):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/"
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = os.path.join(directory.name, "file")
        Server.asked = []
        for patch in (mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO())):
            patch.__enter__()
            self.addCleanup(patch.__exit__, None, None, None)

    def test_resumes(self):
        with open(self.path + ".part", "wb") as f:
            f.write(FILE[:1000])
        fetch.fetch(self.url, self.path, len(FILE), "sha256", SHA256)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), FILE)
        self.assertEqual(Server.asked, ["bytes=1000-", "bytes=4000-", "bytes=7000-", "bytes=10000-"])
        fetch.fetch(self.url, self.path, len(FILE), "sha256", SHA256)
        self.assertEqual(len(Server.asked), 4)

    def test_other_file_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "no longer the file"):
            fetch.fetch(self.url, self.path, len(FILE), "sha256", "0" * 64)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), [])

    def test_gives_up(self):
        with self.assertRaisesRegex(SystemExit, "404.*Start again to resume"):
            fetch.fetch(self.url + "missing", self.path, len(FILE), "sha256", SHA256)
        self.assertEqual(len(Server.asked), fetch.ATTEMPTS)


class Load(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.dir = directory.name
        # Both ends of a block, of a strip and of the raster, and cells that hold nobody in three ways.
        cls.people = {(0, 0): 1.5, (0, 39): 2, (15, 15): 4, (16, 16): 8.25, (16, 17): 16, (1023, 5): 32, (1024, 5): 64,
                      (1099, 39): 128}
        cells = {**cls.people, (3, 3): 0, (4, 4): "nan"}
        with open(os.path.join(cls.dir, "grid.asc"), "w") as f:
            f.write(f"ncols {COLUMNS}\nnrows {ROWS}\nxllcorner {WEST}\nyllcorner {NORTH - ROWS * CELL}\ncellsize {CELL}\nNODATA_value -99999\n")
            for row in range(ROWS):
                f.write(" ".join(str(cells.get((row, column), -99999)) for column in range(COLUMNS)) + "\n")
        for name, crs in (("grid", "EPSG:4326"), ("metres", "EPSG:32648")):
            subprocess.run(["gdal_translate", "-q", "-ot", "Float32", "-a_srs", crs, "-co", "TILED=YES", "-co", "COMPRESS=LZW",
                            "-co", "PREDICTOR=2", os.path.join(cls.dir, "grid.asc"), os.path.join(cls.dir, name + ".tif")], check=True)

    def load(self, *args):
        """What psql would get."""
        found, run = [], subprocess.run

        def fake(command, **options):
            if command[0] != "psql":
                return run(command, **options)
            with open(command[command.index("-f") + 1]) as f:
                found.append(f.read())
        with mock.patch("subprocess.run", side_effect=fake), contextlib.redirect_stdout(io.StringIO()) as out:
            population.main(args, own=self.dir)
        return found[0], out.getvalue()

    def test_every_cell_is_kept(self):
        sql, said = self.load("grid.tif", "2024")
        self.assertIn(f"VALUES ('own raster', 2024, {WEST}, {NORTH}, {CELL}, {COLUMNS}, {ROWS});", sql)
        found, keys = {}, []
        for line in re.search(r"FROM stdin;\n(.*)\\\.\n", sql, re.S)[1].splitlines():
            y, x, total, numbers, people = line.split("\t")
            keys.append((int(y), int(x)))
            people = [float(p) for p in people[1:-1].split(",")]
            self.assertEqual(float(total), sum(people))
            for n, p in zip(map(int, numbers[1:-1].split(",")), people):
                found[int(y) * 16 + n // 16, int(x) * 16 + n % 16] = p
        self.assertEqual(found, self.people)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn(f"{len(found)} cells with {sum(found.values()):.0f} people", said)

    def test_other_coordinates_are_refused(self):
        with self.assertRaisesRegex(SystemExit, "WGS 84"):
            self.load("metres.tif", "2024")

    def test_usage(self):
        for args in (["grid.tif"], ["grid.tif", "last"]):
            with self.assertRaisesRegex(SystemExit, "Usage"):
                self.load(*args)


if __name__ == "__main__":
    unittest.main()
