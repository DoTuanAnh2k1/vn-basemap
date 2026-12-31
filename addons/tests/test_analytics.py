"""Routing regression cases with offline Valhalla responses."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROADS = Path(__file__).resolve().parents[1] / "roads"
sys.path.insert(0, str(ROADS))
import analytics  # noqa: E402

HEADER = "id,from_lon,from_lat,to_lon,to_lat,mode,actual_s\n"
ROW = "a,108,16,108.001,16,auto,150\n"


def trip(km, seconds):
    return {"trip": {"summary": {"length": km, "time": seconds}, "legs": [{"shape": "__qo]_ox~lEgEoK"}]}}


class TestAnalytics(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.input, self.output = root / "cases.csv", root / "baseline.geojson"
        self.input.write_text(HEADER + ROW + "b,108,16,108.002,16,motor_scooter,\n")
        self.study = analytics.cases(self.input)
        self.service = Mock()
        self.service.ask_routing.side_effect = [trip(.2, 140), trip(.3, 180)]
        self.base = analytics.analyze(self.service, self.study, "one")
        self.output.write_text(json.dumps(self.base))

    def test_regressions(self):
        self.assertEqual(self.base["summary"]["eta_mae_s"], 10)
        self.assertEqual(self.base["summary"]["measured_routes"], 1)
        self.assertEqual(self.service.ask_routing.call_args.kwargs["costing"], "motor_scooter")
        ref = analytics.baseline(self.output, self.study)
        self.service.ask_routing.side_effect = [trip(.5, 250), analytics.ServiceError("no route", "refused", "routing", 442)]
        run = analytics.analyze(self.service, self.study, "two", ref)
        self.assertEqual(run["baseline_version"], "one")
        self.assertEqual(run["summary"]["success_rate"], .5)
        self.assertEqual(run["summary"]["regressions"], 2)
        first, second = run["features"]
        p = first["properties"]
        self.assertEqual(p["delta_distance_m"], 300)
        self.assertEqual(p["delta_duration_s"], 110)
        self.assertEqual(p["delta_abs_error_s"], 90)
        self.assertEqual(set(p["diagnostics"].split(",")),
                         {"longer_route", "slower_route", "worse_eta", "endpoint_gap", "detour", "eta_error"})
        self.assertEqual(second["properties"]["code"], "route_failure")
        self.assertEqual(second["geometry"]["type"], "Point")

    def test_changed_case(self):
        self.study["a"]["mode"] = "bicycle"
        with self.assertRaises(ValueError):
            analytics.baseline(self.output, self.study)

    def test_bad_input(self):
        for rows in ("", ROW * 2, ROW.replace("150", "NaN"), ROW.replace("108.001", "108")):
            self.input.write_text(HEADER + rows)
            with self.assertRaises(ValueError):
                analytics.cases(self.input)

    def test_service_failure_is_not_no_route(self):
        for response in (analytics.ServiceError("offline", "off"), {"trip": {}}):
            self.service.ask_routing.side_effect = [response]
            with self.assertRaises(analytics.ServiceError):
                analytics.analyze(self.service, self.study, "two")

    def test_ci_exit_status(self):
        out = self.output.with_name("run.geojson")
        argv = ["analytics.py", str(self.input), str(out), "--baseline", str(self.output),
                "--version", "two", "--fail-on-regression"]
        with patch.object(sys, "argv", argv), patch.object(analytics.Services, "ask_routing") as ask, patch("builtins.print"):
            ask.side_effect = [trip(.2, 140), trip(.3, 180)]
            analytics.main()
            self.assertEqual(json.loads(out.read_text())["summary"]["regressions"], 0)
            ask.side_effect = [trip(.5, 140), trip(.3, 180)]
            with self.assertRaises(SystemExit) as status:
                analytics.main()
            self.assertEqual(status.exception.code, 1)
            self.assertEqual(json.loads(out.read_text())["summary"]["regressions"], 1)
