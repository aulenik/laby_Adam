# -*- coding: utf-8 -*-
"""Test interfejsu Streamlit bez przeglądarki: python -m unittest -v test_app"""

import unittest
from unittest.mock import patch

import courier

import pandas as pd

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # streamlit nie jest zainstalowany
    AppTest = None


@unittest.skipIf(AppTest is None, "wymaga pakietu streamlit")
class AppTests(unittest.TestCase):
    def new_app(self):
        at = AppTest.from_file("app.py", default_timeout=120)
        at.run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        return at

    def test_default_run_shows_results(self):
        at = self.new_app()
        at.button(key="run").click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertFalse(at.error, [e.value for e in at.error])
        labels = [m.label for m in at.metric]
        self.assertIn("Zysk kuriera", labels)
        profit = next(m.value for m in at.metric if m.label == "Zysk kuriera")
        self.assertTrue(profit.endswith("zł"))

    def test_changing_parameter_marks_result_stale_and_rerun_updates(self):
        at = self.new_app()
        at.button(key="run").click().run()
        first = next(m.value for m in at.metric if m.label == "Zysk kuriera")
        at.sidebar.number_input(key="m").set_value(2).run()
        self.assertTrue(any("zmieniły się" in w.value for w in at.warning))
        at.button(key="run").click().run()
        second = next(m.value for m in at.metric if m.label == "Zysk kuriera")
        self.assertNotEqual(first, second)         # mniejsza pojemność = inny (niższy) zysk

    def test_invalid_plan_not_published(self):
        at = self.new_app()
        def bad_optimize(packages, params, **kwargs):
            plan = courier.greedy_plan(packages, params)
            plan.trips[0].fuel_cost += 1
            return plan
        with patch("courier.optimize", side_effect=bad_optimize):
            at.button(key="run").click().run()
        self.assertFalse(at.exception)
        self.assertTrue(any("odrzucony" in e.value for e in at.error))
        self.assertFalse(at.metric)

    def test_change_in_solver_settings_marks_result_stale(self):
        at = self.new_app()
        at.button(key="run").click().run()
        at.sidebar.checkbox(key="compare").check().run()
        self.assertTrue(any("zmieniły się" in w.value for w in at.warning))
        at.button(key="run").click().run()
        self.assertFalse(at.exception)
        self.assertFalse(at.warning)
        self.assertTrue(any("PORÓWNANIE ALGORYTMÓW" in c.value for c in at.code))

    def test_edited_table_is_used_and_validated(self):
        at = self.new_app()
        # zmiana danych wejściowych: 3 paczki pod jednym adresem (przykład 5.4 ze specyfikacji)
        at.session_state["df"] = pd.DataFrame({"id": ["a", "b", "c"], "x": [3, 3, 3], "y": [4, 4, 4],
                                               "premia": [10.0, 10.0, 10.0]})
        at.session_state["ver"] = at.session_state["ver"] + 1
        at.sidebar.number_input(key="b").set_value(6.0)
        at.sidebar.number_input(key="c").set_value(8.0)
        at.sidebar.number_input(key="g").set_value(1.0)
        at.sidebar.number_input(key="m").set_value(3)
        at.sidebar.number_input(key="v").set_value(30.0)
        at.sidebar.number_input(key="d").set_value(2.0)
        at.run()
        at.button(key="run").click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(next(m.value for m in at.metric if m.label == "Zysk kuriera"), "25,20 zł")
        # błędne dane: ujemna premia -> komunikat, a nie awaria
        at.session_state["df"] = pd.DataFrame({"id": ["a"], "x": [3], "y": [4], "premia": [-5.0]})
        at.session_state["ver"] = at.session_state["ver"] + 1
        at.run()
        at.button(key="run").click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertTrue(any("ujemna" in e.value for e in at.error))


if __name__ == "__main__":
    unittest.main()
