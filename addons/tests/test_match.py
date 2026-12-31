"""Run the GPS matching CLI against a local Valhalla stand-in."""
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

ROADS = Path(__file__).resolve().parents[1] / "roads"
sys.path.insert(0, str(ROADS))
import match  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.request_data = self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        self.end_headers()
        leg = {"shape": "__qo]_ox~lEgEoK", "summary": {"length": 0.024}}
        self.wfile.write(json.dumps({"trip": {"legs": [leg, leg]}}).encode())

    def log_message(self, *args):
        pass


class TestMatch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, suffix, text):
        path = self.root / ("trace." + suffix)
        path.write_text(text, encoding="utf-8")
        return path

    def test_cli(self):
        source = self.write("csv", "lat,lon\n16,108\n16.0001,108.0003\n")
        target = self.root / "out.geojson"
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                subprocess.run([sys.executable, str(ROADS / "match.py"), str(source), str(target),
                                "--mode", "motor_scooter", "--port", str(server.server_port)], check=True, timeout=10)
            finally:
                server.shutdown()
                thread.join()
        path, body = server.request_data
        self.assertEqual(path, "/trace_route")
        self.assertEqual(body["shape"][-1], {"lat": 16.0001, "lon": 108.0003})
        self.assertEqual(body["shape_match"], "map_snap")
        self.assertEqual(body["costing"], "motor_scooter")
        original, first, second = json.loads(target.read_text())["features"]
        self.assertEqual(original["geometry"]["coordinates"][-1], [108.0003, 16.0001])
        self.assertEqual(first["geometry"]["coordinates"], [[108, 16], [108.0002, 16.0001]])
        self.assertEqual(first["properties"]["distance_m"], 24)
        self.assertEqual(second["properties"]["leg"], 2)

    def test_formats(self):
        gpx = '<gpx xmlns="urn:gpx"><trk><trkseg><trkpt lon="108" lat="16"/><trkpt lon="108.1" lat="16"/></trkseg></trk></gpx>'
        geo = '{"type":"Feature","geometry":{"type":"LineString","coordinates":[[108,16,2],[108.1,16,3]]}}'
        for suffix, text in [("gpx", gpx), ("geojson", geo)]:
            self.assertEqual(match.track(self.write(suffix, text)), [[108, 16], [108.1, 16]])

    def test_invalid_tracks(self):
        for suffix, text in [("csv", "lon,lat\n16,108\n16,108.1"), ("csv", "lon,lat\n108,16"),
                             ("csv", "lon,lat\n108,16\nNaN,16"), ("geojson", '{"type":"Point"}'),
                             ("gpx", "<gpx><trkseg/><trkseg/></gpx>")]:
            with self.assertRaises((ValueError, match.ServiceError)):
                match.track(self.write(suffix, text))

    def test_way_ids(self):
        edge = {"begin_shape_index": 0, "end_shape_index": 1, "way_id": 123}
        data = {"shape": "__qo]_ox~lEgEoK", "edges": [edge]}
        result = match.attributed([], "auto", data)
        self.assertEqual(result["features"][1]["properties"]["way_ids"], [123])
        edge["begin_shape_index"] = 1
        with self.assertRaises(ValueError):
            match.attributed([], "auto", data)

    def test_empty_match(self):
        with patch.object(match.OPENER, "open") as call:
            call.return_value.__enter__.return_value.read.return_value = b'{"trip":{"legs":[]}}'
            with self.assertRaises(match.ServiceError):
                match.match([[108, 16], [108.1, 16]], "auto", 8082)
