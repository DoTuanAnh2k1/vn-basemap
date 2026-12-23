"""Test the loader of the building footprints on made-up files. Run it the same way as test_data.py."""
import contextlib
import gzip
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

import shapely
from shapely.geometry import box, mapping

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "data"), os.path.join(HERE, "..", "gis")]
import buildings  # noqa: E402
from sovereignty import areas  # noqa: E402

HOANG_SA, TRUONG_SA = (area for _, area in areas())
PROVINCES = {"Thành phố Đà Nẵng": box(107, 16, 108.4, 16.5).union(HOANG_SA), "Tỉnh Khánh Hòa": box(108.4, 11.5, 109.4, 13).union(TRUONG_SA),
             "Thành phố Huế": box(107, 16.5, 108.4, 17)}
FAKE_PSQL = """#!/bin/sh
# Keeps what a session reads, and answers with what was loaded before.
case "$*" in *-f*) cat "$STATE/done" 2>/dev/null; true ;; *-c*) echo "$*" >> "$STATE/commands" ;;
*) cat > "$STATE/session.$$"; grep -q '^COMMIT;$' "$STATE/session.$$" && [ -z "$FAIL" ] ;; esac
"""


def building(lon, lat, confidence=0.8):
    ring = f"{lon} {lat}, {lon + 0.0001} {lat}, {lon + 0.0001} {lat + 0.0001}, {lon} {lat}"
    return f'{lat},{lon},55.1,{confidence},"POLYGON(({ring}))",7P8M+XX\n'


class Buildings(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = directory.name
        self.provinces = os.path.join(self.dir, "provinces.geojson")
        with open(self.provinces, "w", encoding="utf-8") as f:
            json.dump({"features": [{"properties": {"name": n.split(" ", 2 if n.startswith("Thành") else 1)[-1], "full_name": n},
                                     "geometry": mapping(g)} for n, g in PROVINCES.items()]}, f)
        psql = os.path.join(self.dir, "psql")
        with open(psql, "w") as f:
            f.write(FAKE_PSQL)
        os.chmod(psql, stat.S_IRWXU)
        # Two cells: one over Da Nang and Hue, one that only the islands of Khanh Hoa touch.
        self.files = {"aaaa": [building(108, 16.2), building(108.1, 16.7, 0.7), building(107.5, 17.5)],
                      "bbbb": [building(111.92, 8.645), building(118, 9.7)]}
        cells = [("aaaa", box(106.5, 15.8, 108.1, 17.6), 1, "g", "m"), ("bbbb", box(111.5, 7, 118.5, 10), 1, "g", "m")]
        self.fetched = []
        for patch in (mock.patch.object(buildings, "cells", lambda: cells), mock.patch.object(buildings, "fetch", self.fetch),
                      mock.patch.dict(os.environ, PATH=self.dir + os.pathsep + os.environ["PATH"], STATE=self.dir, FAIL="")):
            patch.start()
            self.addCleanup(patch.stop)

    def fetch(self, url, path, *pinned):
        cell = os.path.basename(path)[:4]
        self.assertIn(f"/{cell}_buildings.csv.gz?generation=g", url)
        self.fetched.append(cell)
        with gzip.open(path, "wt") as f:
            f.writelines(self.files[cell])

    def load(self, *names):
        """(what was printed, [sessions of psql])"""
        with contextlib.redirect_stdout(io.StringIO()) as out:
            buildings.main(names, self.dir, self.provinces)
        sessions = []
        for name in sorted(os.listdir(self.dir)):
            if name.startswith("session."):
                with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                    sessions.append(f.read())
                os.remove(os.path.join(self.dir, name))
        return out.getvalue(), sessions

    def test_one_province(self):
        said, (session,) = self.load("Đà Nẵng")
        self.assertEqual(self.fetched, ["aaaa"])
        self.assertEqual(session.splitlines(), [
            "BEGIN;", "COPY vn.google_buildings (confidence, area_m2, geom) FROM stdin;",
            "0.8\t55.1\tSRID=4326;POLYGON((108 16.2, 108.0001 16.2, 108.0001 16.2001, 108 16.2))", "\\.",
            "INSERT INTO vn.google_buildings_loaded VALUES ('aaaa', 'Thành phố Đà Nẵng');", "COMMIT;"])
        self.assertIn("File 1 of 1: 1 buildings", said)
        self.assertIn("no file for Hoang Sa: that is missing data", said)
        self.assertFalse([f for f in os.listdir(self.dir) if f.endswith(".gz")])

    def test_every_province_with_the_islands(self):
        _, sessions = self.load("all")
        self.assertEqual(sorted(self.fetched), ["aaaa", "bbbb"])
        text = "".join(sessions)
        self.assertEqual(text.count("SRID=4326"), 3)
        self.assertIn("POLYGON((111.92 8.645", text)  # Truong Sa Lon
        self.assertNotIn("POLYGON((118 ", text)

    def test_one_file(self):
        _, (session,) = self.load("aaaa")
        self.assertEqual((self.fetched, session.count("SRID=4326")), (["aaaa"], 2))
        with self.assertRaisesRegex(SystemExit, "no province named aaaa"):
            self.load("aaaa", "Huế")

    def test_goes_on(self):
        with open(os.path.join(self.dir, "done"), "w", encoding="utf-8") as f:
            f.write("aaaa Thành phố Đà Nẵng\n")
        _, (session,) = self.load("Đà Nẵng", "Thành phố Huế")
        self.assertEqual(session.count("SRID=4326"), 1)
        self.assertIn("0.7\t", session)
        self.assertNotIn("'Thành phố Đà Nẵng'", session)

    def test_failure_is_reported(self):
        with mock.patch.dict(os.environ, FAIL="1"), self.assertRaisesRegex(SystemExit, "loading failed"):
            self.load("Huế")

    def test_a_broken_file_is_not_half_loaded(self):
        self.files["aaaa"].append("not,a,building\n")
        with self.assertRaises(ValueError):
            self.load("Huế")
        for name in os.listdir(self.dir):
            if name.startswith("session."):
                with open(os.path.join(self.dir, name)) as f:
                    self.assertNotIn("COMMIT", f.read())

    def test_unknown_names(self):
        for names in ((), ("Huế", "Paris")):
            with self.assertRaisesRegex(SystemExit, "Provinces: Đà Nẵng, Khánh Hòa, Huế"):
                self.load(*names)
        self.assertEqual(self.fetched, [])


class List(unittest.TestCase):
    def test_pinned_files(self):
        """The real list. It has to say so if Google ever adds files over Hoang Sa: the README calls it missing."""
        found = buildings.cells()
        self.assertEqual(len(found), 41)
        for cell, outline, size, generation, md5 in found:
            self.assertRegex(f"{cell} {generation} {md5}", r"^3[0-9a-f]{3} \d{16} [0-9a-f]{32}$")
            self.assertTrue(outline.is_valid and size > 0)
            self.assertFalse(outline.intersects(HOANG_SA), cell)
        covered = shapely.union_all([c[1] for c in found])
        for name, lon, lat in (("Hà Nội", 105.85, 21.03), ("Đà Nẵng", 108.2, 16.05), ("Hồ Chí Minh", 106.7, 10.78), ("Cà Mau", 105.15, 9.18)):
            self.assertTrue(covered.contains(shapely.Point(lon, lat)), name)


if __name__ == "__main__":
    unittest.main()
