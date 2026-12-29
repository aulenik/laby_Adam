# -*- coding: utf-8 -*-
"""Testy automatyczne: python -m unittest -v test_courier"""

import os
import random
import sqlite3
import tempfile
import unittest

from courier import (DataError, Instance, Package, Params, check_plan, format_report, generate_sample,
                     load_packages, optimize)


def write_tmp(text: str, suffix: str = ".csv") -> str:
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class LoaderTests(unittest.TestCase):
    def test_csv_ok_with_aliases_and_decimal_comma(self):
        path = write_tmp("id;x;y;wynagrodzenie\n1;3;4;12,5\n2;3;4;7\n")
        pk = load_packages(path)
        self.assertEqual([(p.id, p.x, p.y, p.reward) for p in pk], [("1", 3, 4, 12.5), ("2", 3, 4, 7.0)])

    def test_id_optional(self):
        pk = load_packages(write_tmp("x,y,premia\n1,2,3\n4,5,6\n"))
        self.assertEqual([p.id for p in pk], ["1", "2"])

    def test_rejects_bad_data(self):
        bad = {
            "x,y,premia\n1.5,2,3\n": "całkowitą",
            "x,y,premia\n0,2,3\n": "dodatnia",
            "x,y,premia\n1,2,-3\n": "ujemna",
            "x,y\n1,2\n": "Brak wymaganych kolumn",
            "id,x,y,premia\n1,1,1,5\n1,2,2,5\n": "powtórzony",
            "x,y,premia\n1,abc,3\n": "nieprawidłowa",
            "": "pusty",
        }
        for text, fragment in bad.items():
            with self.subTest(text=text):
                with self.assertRaises(DataError) as cm:
                    load_packages(write_tmp(text))
                self.assertIn(fragment, str(cm.exception))

    def test_error_mentions_row_number(self):
        with self.assertRaises(DataError) as cm:
            load_packages(write_tmp("x,y,premia\n1,1,5\n2,2,5\n3,-1,5\n"))
        self.assertIn("Wiersz 4", str(cm.exception))

    def test_sqlite(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE paczki (id INTEGER, x INTEGER, y INTEGER, premia REAL)")
        con.executemany("INSERT INTO paczki VALUES (?,?,?,?)", [(1, 2, 3, 10.0), (2, 4, 5, 20.0)])
        con.commit()
        con.close()
        pk = load_packages(path, "paczki")
        self.assertEqual(len(pk), 2)
        self.assertEqual(pk[1].reward, 20.0)

    def test_parameters_validation(self):
        for kw in ({"v": 0}, {"g": -1}, {"m": 0}, {"d": -5}, {"b": -1}):
            with self.subTest(kw=kw):
                with self.assertRaises(DataError):
                    Params(**kw).validate()

    def test_generate_sample_roundtrip(self):
        path = write_tmp("", ".csv")
        generate_sample(path, n=25, seed=3, max_coord=12)
        self.assertEqual(len(load_packages(path)), 25)


class ModelTests(unittest.TestCase):
    def test_example_from_assignment(self):
        # Adres (3,4) jest 5 km od magazynu; przy v = 30 km/h to 10 min w jedną stronę.
        # Trzy paczki pod jednym adresem: t = 10 + 3*d + 10.
        d = 7.0
        pk = [Package(str(i), 3, 4, 100.0) for i in range(3)]
        plan = optimize(pk, Params(b=6.0, c=10.0, g=8, m=3, v=30.0, d=d), restarts=1, iterations=2000)
        self.assertEqual(len(plan.trips), 1)
        self.assertAlmostEqual(plan.trips[0].time_min, 10 + 3 * d + 10, places=6)
        self.assertAlmostEqual(plan.trips[0].distance_km, 10.0, places=6)
        self.assertAlmostEqual(plan.fuel_cost, 10.0 * 10.0 / 100.0 * 6.0, places=6)
        self.assertAlmostEqual(plan.profit, 300.0 - 6.0, places=6)

    def test_unprofitable_package_is_skipped(self):
        # Paliwo na dojazd i powrót (2 x ~28 km) jest droższe niż premia.
        pk = [Package("a", 20, 20, 1.0), Package("b", 1, 1, 50.0)]
        plan = optimize(pk, Params(), restarts=1, iterations=3000)
        delivered = {p.id for t in plan.trips for s in t.stops for p in s.packages}
        self.assertEqual(delivered, {"b"})

    def test_time_limit_makes_far_packages_undeliverable(self):
        pk = [Package("far", 100, 100, 10_000.0), Package("near", 2, 2, 20.0)]
        plan = optimize(pk, Params(g=1.0, v=50.0), restarts=1, iterations=3000)  # 1 h = 50 km zasięgu w obie strony
        delivered = {p.id for t in plan.trips for s in t.stops for p in s.packages}
        self.assertEqual(delivered, {"near"})
        self.assertEqual(check_plan(plan, pk), [])

    def test_capacity_forces_multiple_trips(self):
        pk = [Package(str(i), 5, 5, 100.0) for i in range(7)]
        plan = optimize(pk, Params(m=3, g=8, d=5), restarts=1, iterations=4000)
        self.assertEqual(plan.delivered_count, 7)
        self.assertEqual(len(plan.trips), 3)
        self.assertEqual(check_plan(plan, pk), [])

    def test_nothing_profitable_gives_empty_plan(self):
        plan = optimize([Package("a", 10, 10, 0.5)], Params(), restarts=1, iterations=500)
        self.assertEqual(plan.trips, [])
        self.assertEqual(plan.profit, 0.0)
        self.assertIn("brak dostaw", format_report(plan))

    def test_large_random_instance_is_feasible(self):
        rng = random.Random(7)
        pk = [Package(str(i), rng.randint(1, 30), rng.randint(1, 30), round(rng.uniform(10, 80), 2))
              for i in range(120)]
        plan = optimize(pk, Params(m=8, g=8), restarts=1, iterations=6000, seed=1)
        self.assertEqual(check_plan(plan, pk), [])
        self.assertGreater(plan.profit, 0)
        # zysk w raporcie = premie - paliwo
        self.assertAlmostEqual(plan.profit, plan.reward - plan.fuel_cost, places=6)


def brute_force_profit(inst: Instance) -> float:
    """Dokładne rozwiązanie przez pełny przegląd podziałów paczek na kursy (tylko małe instancje)."""
    n, prm = inst.n, inst.params
    best = 0.0

    def evaluate(assign, k):
        nonlocal best
        trips = [[] for _ in range(k)]
        for p, t in enumerate(assign):
            if t >= 0:
                trips[t].append(p)
        dist = 0.0
        reward = 0.0
        count = 0
        for members in trips:
            if len(members) > prm.m:
                return
            if members:
                dist += inst.exact_route(frozenset(inst.loc_of[p] for p in members), 20)[0]
                reward += sum(inst.reward[p] for p in members)
                count += len(members)
        if 60.0 * dist / prm.v + prm.d * count > inst.time_limit + 1e-9:
            return
        best = max(best, reward - inst.fuel_per_km * dist)

    def rec(i, assign, k):
        if i == n:
            evaluate(assign, k)
            return
        for t in [-1] + list(range(k + 1)):
            assign.append(t)
            rec(i + 1, assign, max(k, t + 1))
            assign.pop()

    rec(0, [], 0)
    return best


class OptimalityTests(unittest.TestCase):
    def test_matches_brute_force_on_small_instances(self):
        for seed in range(8):
            rng = random.Random(seed)
            n = rng.randint(5, 7)
            pk = [Package(str(i), rng.randint(1, 9), rng.randint(1, 9), round(rng.uniform(5, 40), 2))
                  for i in range(n)]
            prm = Params(b=6.5, c=9.0, g=rng.choice([1.5, 2.0, 3.0]), m=3, v=30.0, d=rng.choice([5.0, 10.0]))
            expected = brute_force_profit(Instance(pk, prm))
            plan = optimize(pk, prm, restarts=3, iterations=6000, seed=seed)
            self.assertEqual(check_plan(plan, pk), [])
            self.assertAlmostEqual(plan.profit, expected, places=6, msg=f"seed={seed}")


if __name__ == "__main__":
    unittest.main()
