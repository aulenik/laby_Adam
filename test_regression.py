"""Testy regresji po wzmocnieniu walidacji planu."""
import contextlib
import copy
import dataclasses
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import courier


class ValidatorRegressionTests(unittest.TestCase):
    def setUp(self):
        self.pk = [courier.Package("A", 3, 4, 50.0),
                   courier.Package("B", 3, 4, 50.0),
                   courier.Package("C", 100, 100, 1.0)]
        self.params = courier.Params(b=6, c=8, g=1, m=2, v=30, d=2)
        self.plan = courier.optimize(self.pk, self.params, iterations=100)
        self.assertEqual(self.plan.delivered_count, 2)
        self.assertEqual(courier.check_plan(self.plan, self.pk), [])

    def test_independent_recalculation_of_metrics(self):
        fields = ["return_km", "distance_km", "travel_min", "delivery_min",
                  "fuel_cost", "fuel_liters", "reward", "start_min"]
        for field in fields:
            with self.subTest(field=field):
                bad = copy.deepcopy(self.plan)
                setattr(bad.trips[0], field, getattr(bad.trips[0], field) + 1)
                self.assertTrue(courier.check_plan(bad, self.pk))

    def test_incorrect_leg_and_nan_are_rejected(self):
        for value in (0, float("nan")):
            with self.subTest(value=value):
                bad = copy.deepcopy(self.plan)
                bad.trips[0].stops[0].leg_km = value
                self.assertTrue(courier.check_plan(bad, self.pk))

    def test_underreported_time_cannot_hide_time_violation(self):
        bad = copy.deepcopy(self.plan)
        bad.params = dataclasses.replace(self.params, g=0.1)
        bad.trips[0].travel_min = 0
        bad.trips[0].delivery_min = 0
        errors = courier.check_plan(bad, self.pk)
        self.assertTrue(any("przekracza limit" in e for e in errors), errors)

    def test_source_premiums_and_coordinates_are_verified(self):
        for change in ({"reward": 1000}, {"x": 99}):
            with self.subTest(change=change):
                bad = copy.deepcopy(self.plan)
                stop = bad.trips[0].stops[0]
                stop.packages[0] = dataclasses.replace(stop.packages[0], **change)
                self.assertTrue(any("zmienione dane" in e for e in courier.check_plan(bad, self.pk)))

    def test_partition_must_be_exact_not_only_count(self):
        bad = copy.deepcopy(self.plan)
        bad.undelivered[0] = bad.trips[0].stops[0].packages[0]
        self.assertTrue(any("dostarczona i niedostarczona" in e for e in courier.check_plan(bad, self.pk)))

    def test_cli_rejects_bad_plan_before_writing_files(self):
        bad = copy.deepcopy(self.plan)
        bad.trips[0].fuel_cost = 0
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "input.csv"
            source.write_text("id,x,y,premia\nA,3,4,50\nB,3,4,50\nC,100,100,1\n", encoding="utf-8")
            output = root / "report.txt"
            graph = root / "graph.png"
            json = root / "plan.json"
            err = io.StringIO()
            with patch("courier.optimize", return_value=bad), contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = courier.main([str(source), "--report", str(output), "--graph", str(graph), "--json", str(json)])
            self.assertEqual(code, 1)
            self.assertIn("plan odrzucony", err.getvalue())
            for path in (output, graph, json):
                self.assertFalse(path.exists())

    def test_cli_report_contains_comparison(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "input.csv"
            source.write_text("id,x,y,premia\nA,3,4,50\nB,3,4,50\n", encoding="utf-8")
            report = root / "report.txt"
            with contextlib.redirect_stdout(io.StringIO()):
                code = courier.main([str(source), "--report", str(report), "--compare", "--iterations", "100"])
            self.assertEqual(code, 0)
            self.assertIn("PORÓWNANIE ALGORYTMÓW", report.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
