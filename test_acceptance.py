# -*- coding: utf-8 -*-
"""Kryteria akceptacji KA-01..KA-16 ze specyfikacji SRS (python -m unittest -v test_acceptance)."""

import contextlib
import io
import os
import random
import tempfile
import time
import unittest

import courier
from courier import (DataError, Instance, Package, Params, State, check_plan, format_report, greedy_init,
                     load_packages, optimize)


def tmp_file(content, suffix=".csv", binary=False) -> str:
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "wb" if binary else "w", **({} if binary else {"encoding": "utf-8"})) as f:
        f.write(content)
    return path


def delivered_ids(plan):
    return [p.id for t in plan.trips for s in t.stops for p in s.packages]


def solve(pk, **kw):
    return optimize(pk, Params(**kw), restarts=2, iterations=6000, seed=1)


class AcceptanceTests(unittest.TestCase):
    def test_ka01_accepts_valid_data_and_parameters(self):
        pk = load_packages(tmp_file("id,x,y,premia\n1,3,4,10\n2,6,8,13\n"))
        Params(b=6, c=8, g=1, m=3, v=30, d=2).validate()
        self.assertEqual(len(pk), 2)

    def test_ka02_distance_3_4_is_5km(self):
        inst = Instance([Package("1", 3, 4, 10)], Params())
        self.assertAlmostEqual(inst.D[0][1], 5.0)

    def test_ka03_five_packages_three_trips(self):
        pk = [Package(str(i), 3, 4, 20) for i in range(5)]
        plan = solve(pk, b=6, c=10, v=60, d=1, g=2, m=2)
        self.assertEqual(plan.delivered_count, 5)
        self.assertEqual(len(plan.trips), 3)
        self.assertTrue(all(t.n_packages <= 2 for t in plan.trips))
        self.assertAlmostEqual(plan.profit, 82.0, places=2)
        self.assertAlmostEqual(plan.work_min, 35.0, places=2)

    def test_ka04_package_does_not_fit_in_time(self):
        plan = solve([Package("1", 3, 4, 1000)], v=30, d=2, g=0.3)
        self.assertEqual(delivered_ids(plan), [])

    def test_ka05_three_packages_reference_example(self):
        pk = [Package(str(i), 3, 4, 10) for i in range(3)]
        plan = solve(pk, b=6, c=8, v=30, d=2, m=3, g=1)
        self.assertAlmostEqual(plan.distance_km, 10.0, places=2)
        self.assertAlmostEqual(plan.work_min, 26.0, places=2)
        self.assertAlmostEqual(plan.fuel_cost, 4.80, places=2)
        self.assertAlmostEqual(plan.reward, 30.0, places=2)
        self.assertAlmostEqual(plan.profit, 25.20, places=2)

    def test_ka06_each_id_once(self):
        pk = [Package("A", 3, 4, 50), Package("B", 3, 4, 50)]
        plan = solve(pk, m=5)
        ids = delivered_ids(plan)
        self.assertEqual(sorted(ids), ["A", "B"])
        self.assertAlmostEqual(plan.reward, 100.0)
        with self.assertRaises(DataError):
            load_packages(tmp_file("id,x,y,premia\nA,3,4,50\nA,3,4,50\n"))

    def test_ka07_summary_and_graph(self):
        pk = [Package(str(i), 3, 4, 20) for i in range(5)]
        plan = solve(pk, b=6, c=10, v=60, d=1, g=2, m=2)
        text = format_report(plan)
        for fragment in ("Kurs 1", "Kurs 2", "Kolejność dostaw", "koszt paliwa", "czas pracy", "Suma premii",
                         "ZYSK", "GRAF SKIEROWANY", "Magazyn (0,0)"):
            self.assertIn(fragment.lower(), text.lower())
        path = tmp_file("", ".png")
        self.assertTrue(courier.draw_graph(plan, path))
        self.assertGreater(os.path.getsize(path), 5000)

    def test_ka08_matches_exact_optimum(self):
        pk = [Package("A", 3, 4, 12), Package("B", 6, 8, 13)]
        plan = solve(pk, b=6, c=10, v=30, g=1, m=1, d=0)
        self.assertAlmostEqual(plan.profit, 7.0, places=6)
        self.assertEqual(len(plan.trips), 2)
        self.assertAlmostEqual(plan.work_min, 60.0, places=6)

    def test_ka09_invalid_input_rejected_with_message(self):
        bad = {
            "ujemna premia": tmp_file("x,y,premia\n1,1,-5\n"),
            "niecałkowite X": tmp_file("x,y,premia\n1.5,1,5\n"),
            "duplikat ID": tmp_file("id,x,y,premia\n1,1,1,5\n1,2,2,5\n"),
            "uszkodzony CSV (binarny)": tmp_file(bytes(range(128, 256)) * 4, binary=True),
            "uszkodzony XLSX": tmp_file(b"to nie jest xlsx", ".xlsx", binary=True),
            "uszkodzona baza": tmp_file(b"to nie jest baza sqlite" * 20, ".db", binary=True),
        }
        for name, path in bad.items():
            with self.subTest(name):
                with self.assertRaises(DataError):
                    load_packages(path)
        with self.assertRaises(DataError):
            Params(v=0).validate()

    def test_ka09_cli_does_not_crash_on_bad_input(self):
        path = tmp_file(bytes(range(128, 256)) * 4, binary=True)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = courier.main([path])
        self.assertEqual(code, 2)
        self.assertIn("Błąd", err.getvalue())
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(courier.main([path, "--v", "0"]), 2)

    def test_ka10_empty_plan(self):
        plan = solve([Package("1", 3, 4, 1)], b=6, c=10, v=30)       # trasa kosztuje 6 zł, premia 1 zł
        self.assertEqual((len(plan.trips), plan.profit, plan.work_min), (0, 0.0, 0.0))
        empty = load_packages(tmp_file("id,x,y,premia\n"))
        self.assertEqual(empty, [])
        plan0 = optimize(empty, Params())
        self.assertEqual((len(plan0.trips), plan0.profit, plan0.work_min), (0, 0.0, 0.0))

    def test_ka11_whole_process_without_code_changes(self):
        path = tmp_file("id,x,y,premia\n1,3,4,100\n2,6,8,100\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = courier.main([path, "--b", "6", "--c", "8", "--g", "2", "--m", "2", "--v", "40", "--d", "3"])
        self.assertEqual(code, 0)
        self.assertIn("ZYSK KURIERA", out.getvalue())

    def test_ka12_extra_metrics_and_status(self):
        pk = [Package(str(i), 3 + i, 4, 40) for i in range(4)]
        plan = solve(pk, m=2)
        text = format_report(plan)
        for fragment in ("Łączny dystans", "paliwa", "Niewykorzystany czas", "Status rozwiązania", "Liczba kursów"):
            self.assertIn(fragment.lower(), text.lower(), fragment)
        self.assertTrue(plan.status.startswith("optymalne"))          # mała instancja: pełny przegląd

    def test_ka13_hundred_packages_under_30s(self):
        rng = random.Random(3)
        pk = [Package(str(i), rng.randint(1, 30), rng.randint(1, 30), round(rng.uniform(10, 80), 2))
              for i in range(100)]
        t0 = time.time()
        plan = optimize(pk, Params(), seed=1)
        self.assertLess(time.time() - t0, 30)
        self.assertEqual(check_plan(plan, pk), [])
        self.assertGreater(plan.elapsed_s, 0)
        self.assertTrue(plan.status.startswith("przybliżone"))

    def test_ka14_validator_rejects_invalid_plans(self):
        pk = [Package(str(i), 3, 4, 20) for i in range(4)]
        plan = solve(pk, m=2, g=5)
        self.assertEqual(check_plan(plan, pk), [])
        # przekroczony czas
        plan.params = Params(m=2, g=0.1)
        self.assertTrue(any("czas" in e.lower() for e in check_plan(plan, pk)))
        # przekroczona pojemność
        plan.params = Params(m=1, g=5)
        self.assertTrue(any("pojemno" in e.lower() for e in check_plan(plan, pk)))
        # zduplikowane ID
        plan.params = Params(m=2, g=5)
        plan.trips[0].stops[0].packages.append(plan.trips[1].stops[0].packages[0])
        self.assertTrue(any("razy" in e for e in check_plan(plan, pk)))

    def test_ka15_precision_and_format(self):
        pk = [Package(str(i), 3, 4, 10) for i in range(3)]
        plan = solve(pk, b=6, c=8, v=30, d=2, m=3, g=1)
        text = format_report(plan)
        self.assertIn("25,20 zł", text)
        self.assertIn("26,00 min", text)           # czas z dokładnością 0,01 min
        self.assertIn("4,80 zł", text)
        self.assertLessEqual(abs(plan.profit - 25.20), 0.01)

    def test_ka16_two_algorithms_same_model(self):
        rng = random.Random(11)
        pk = [Package(str(i), rng.randint(1, 20), rng.randint(1, 20), round(rng.uniform(10, 60), 2))
              for i in range(40)]
        prm = Params(m=6, g=6)
        greedy = courier.greedy_plan(pk, prm)
        best = optimize(pk, prm, seed=1)
        for plan in (greedy, best):
            self.assertEqual(check_plan(plan, pk), [])
            self.assertGreater(plan.elapsed_s, 0)
        self.assertGreaterEqual(best.profit, greedy.profit - 1e-9)
        table = courier.format_comparison([greedy, best])
        self.assertIn("zachłanny", table)
        self.assertIn("wyżarzanie", table)


if __name__ == "__main__":
    unittest.main()
