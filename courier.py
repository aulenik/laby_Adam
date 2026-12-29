#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""System optymalizacji zysków kuriera z dostawy paczek (problem komiwojażera z premiami).

Kurier startuje z magazynu (0, 0), jeździ "na skos" (odległość euklidesowa, 1 jednostka osi = 1 km),
w jednym kursie wozi najwyżej m paczek, a cały dzień pracy trwa najwyżej g godzin. Program wybiera,
które paczki dostarczyć, w ilu kursach i w jakiej kolejności, aby zysk (premie - paliwo) był największy.

Przykłady:
    python courier.py --generate-sample dane.csv --n 40
    python courier.py dane.csv --b 6.5 --c 8 --g 8 --m 10 --v 50 --d 5 --graph trasa.png
    python courier.py dane.xlsx --json plan.json
    python courier.py baza.db --table paczki
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
import random
import re
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, NamedTuple, Optional, Sequence

WAREHOUSE = (0, 0)


# =============================================================================
# Dane wejściowe
# =============================================================================

class DataError(ValueError):
    """Błąd w danych wejściowych lub w parametrach."""


@dataclass(frozen=True)
class Params:
    b: float = 6.5     # cena paliwa [zł/l]
    c: float = 8.0     # spalanie [l/100 km]
    g: float = 8.0     # maksymalny czas pracy [h]
    m: int = 10        # pojemność samochodu [paczek]
    v: float = 50.0    # prędkość [km/h]
    d: float = 5.0     # czas doręczenia jednej paczki [min]

    def validate(self) -> None:
        def finite(x) -> bool:
            return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

        if not (finite(self.b) and self.b >= 0):
            raise DataError(f"Parametr b (cena paliwa) musi być liczbą >= 0 (podano {self.b!r}).")
        if not (finite(self.c) and self.c >= 0):
            raise DataError(f"Parametr c (spalanie) musi być liczbą >= 0 (podano {self.c!r}).")
        if not (finite(self.g) and self.g >= 0):
            raise DataError(f"Parametr g (czas pracy) musi być liczbą >= 0 (podano {self.g!r}).")
        if not (finite(self.v) and self.v > 0):
            raise DataError(f"Parametr v (prędkość) musi być liczbą > 0 (podano {self.v!r}).")
        if not (finite(self.d) and self.d >= 0):
            raise DataError(f"Parametr d (czas doręczenia) musi być liczbą >= 0 (podano {self.d!r}).")
        if not (isinstance(self.m, int) and not isinstance(self.m, bool) and self.m >= 1):
            raise DataError(f"Parametr m (pojemność) musi być liczbą całkowitą >= 1 (podano {self.m!r}).")


@dataclass(frozen=True)
class Package:
    id: str
    x: int
    y: int
    reward: float

    @property
    def loc(self) -> tuple[int, int]:
        return (self.x, self.y)


_ALIASES = {
    "id": {"id", "nr", "numer", "paczka", "package", "lp"},
    "x": {"x"},
    "y": {"y"},
    "reward": {"premia", "reward", "wynagrodzenie", "premium", "wynagrodzenie_zl"},
}


def _to_number(value, what: str, where: str) -> float:
    if value is None or (isinstance(value, str) and value.strip() == ""):
        raise DataError(f"{where}: brak wartości w kolumnie {what}.")
    if isinstance(value, bool):
        raise DataError(f"{where}: nieprawidłowa wartość w kolumnie {what}: {value!r}.")
    if isinstance(value, (int, float)):
        num = float(value)
    else:
        text = str(value).strip().replace(" ", "").replace("\u00a0", "").replace(",", ".")
        try:
            num = float(text)
        except ValueError:
            raise DataError(f"{where}: nieprawidłowa liczba w kolumnie {what}: {value!r}.") from None
    if not math.isfinite(num):
        raise DataError(f"{where}: nieprawidłowa liczba w kolumnie {what}: {value!r}.")
    return num


def _to_coord(value, name: str, where: str) -> int:
    num = _to_number(value, name, where)
    if num != int(num):
        raise DataError(f"{where}: współrzędna {name} musi być liczbą całkowitą (podano {value!r}).")
    num = int(num)
    if num < 1:
        raise DataError(f"{where}: współrzędna {name} musi być dodatnia (podano {num}).")
    return num


def _build_packages(header: Sequence, rows: Iterable[Sequence], first_row: int = 2,
                    label: str = "Wiersz") -> list[Package]:
    names = [str(h).strip().lower().lstrip("\ufeff") if h is not None else "" for h in header]
    col: dict[str, int] = {}
    for canon, aliases in _ALIASES.items():
        for i, name in enumerate(names):
            if name in aliases and canon not in col:
                col[canon] = i
    missing = [c for c in ("x", "y", "reward") if c not in col]
    if missing:
        pretty = {"x": "x", "y": "y", "reward": "premia"}
        raise DataError("Brak wymaganych kolumn: " + ", ".join(pretty[m] for m in missing)
                        + f". Znaleziono: {', '.join(n for n in names if n) or '(nic)'}.")

    packages: list[Package] = []
    seen_ids: set[str] = set()
    for offset, row in enumerate(rows):
        where = f"{label} {first_row + offset}"
        row = list(row)
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in row):
            continue

        def cell(key: str):
            idx = col[key]
            return row[idx] if idx < len(row) else None

        x = _to_coord(cell("x"), "x", where)
        y = _to_coord(cell("y"), "y", where)
        reward = _to_number(cell("reward"), "premia", where)
        if reward < 0:
            raise DataError(f"{where}: premia nie może być ujemna (podano {reward}).")
        if "id" in col and cell("id") not in (None, ""):
            raw = cell("id")
            pid = str(int(raw)) if isinstance(raw, float) and raw == int(raw) else str(raw).strip()
        else:
            pid = str(len(packages) + 1)
        if pid in seen_ids:
            raise DataError(f"{where}: powtórzony identyfikator paczki {pid!r}.")
        seen_ids.add(pid)
        packages.append(Package(pid, x, y, reward))
    return packages


def packages_from_rows(header: Sequence, rows: Iterable[Sequence]) -> list[Package]:
    """Buduje paczki z tabeli w pamięci (np. edytowanej w interfejsie); wiersze numerowane od 1."""
    return _build_packages(header, rows, first_row=1)


def load_csv(path: str | Path) -> list[Package]:
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            text = f.read()
    except UnicodeDecodeError:
        raise DataError("Plik CSV jest uszkodzony lub nie jest zapisany w UTF-8 (nie da się go odczytać jako tekst).") from None
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise DataError("Plik CSV jest pusty.")
    delim = max([",", ";", "\t"], key=lambda ch: lines[0].count(ch))
    try:
        rows = list(csv.reader(lines, delimiter=delim))
    except csv.Error as exc:
        raise DataError(f"Plik CSV jest uszkodzony: {exc}") from None
    return _build_packages(rows[0], rows[1:])


def load_xlsx(path: str | Path) -> list[Package]:
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise DataError("Do wczytania plików XLSX potrzebny jest pakiet openpyxl: pip install openpyxl") from None
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            rows = list(wb.worksheets[0].iter_rows(values_only=True))
        finally:
            wb.close()
    except Exception as exc:  # uszkodzony ZIP/XML, brak arkusza itp.
        raise DataError(f"Nie można odczytać pliku XLSX (uszkodzony lub w złym formacie): {exc}") from None
    if not rows:
        raise DataError("Arkusz jest pusty.")
    return _build_packages(rows[0], rows[1:])


def load_sqlite(path: str | Path, table: str = "paczki") -> list[Package]:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
        raise DataError(f"Niepoprawna nazwa tabeli: {table!r}.")
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        try:
            cur = con.execute(f'SELECT * FROM "{table}"')
        except sqlite3.Error as exc:
            raise DataError(f"Nie można odczytać tabeli {table!r}: {exc}") from None
        header = [d[0] for d in cur.description]
        rows = cur.fetchall()
    finally:
        con.close()
    return _build_packages(header, rows, first_row=1, label="Rekord")


def load_packages(path: str | Path, table: Optional[str] = None) -> list[Package]:
    p = Path(path)
    if not p.exists():
        raise DataError(f"Nie znaleziono pliku: {path}")
    ext = p.suffix.lower()
    if ext in (".csv", ".txt", ".tsv"):
        return load_csv(p)
    if ext in (".xlsx", ".xlsm"):
        return load_xlsx(p)
    if ext in (".db", ".sqlite", ".sqlite3"):
        return load_sqlite(p, table or "paczki")
    raise DataError(f"Nieobsługiwany format pliku {ext!r}. Obsługiwane: .csv, .xlsx, .db/.sqlite/.sqlite3.")


def generate_sample(path: str | Path, n: int = 40, seed: int = 1, max_coord: int = 30) -> None:
    """Zapisuje przykładowy plik CSV (część adresów ma po kilka paczek)."""
    rng = random.Random(seed)
    n_locs = max(1, min(int(n * 0.7), max_coord * max_coord))
    locs: set[tuple[int, int]] = set()
    while len(locs) < n_locs:
        locs.add((rng.randint(1, max_coord), rng.randint(1, max_coord)))
    locs_list = sorted(locs)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "x", "y", "premia"])
        for i in range(1, n + 1):
            x, y = rng.choice(locs_list)
            reward = round(rng.uniform(10, 40) + 1.2 * math.hypot(x, y), 2)
            w.writerow([i, x, y, f"{reward:.2f}"])


# =============================================================================
# Instancja problemu i trasy (problem komiwojażera dla pojedynczego kursu)
# =============================================================================

def held_karp(D: list[list[float]], pts: Sequence[int]) -> tuple[float, tuple[int, ...]]:
    """Dokładna najkrótsza trasa 0 -> pts -> 0 (programowanie dynamiczne, n <= ~12)."""
    n = len(pts)
    inf = float("inf")
    size = 1 << n
    dp = [[inf] * n for _ in range(size)]
    parent = [[-1] * n for _ in range(size)]
    for j in range(n):
        dp[1 << j][j] = D[0][pts[j]]
    for mask in range(size):
        row = dp[mask]
        for j in range(n):
            cur = row[j]
            if cur == inf:
                continue
            dj = D[pts[j]]
            for k in range(n):
                if mask >> k & 1:
                    continue
                nm = mask | (1 << k)
                val = cur + dj[pts[k]]
                if val < dp[nm][k]:
                    dp[nm][k] = val
                    parent[nm][k] = j
    full = size - 1
    best, last = min((dp[full][j] + D[pts[j]][0], j) for j in range(n))
    order = []
    mask, j = full, last
    while j != -1:
        order.append(pts[j])
        pj = parent[mask][j]
        mask ^= 1 << j
        j = pj
    order.reverse()
    return best, tuple(order)


class Instance:
    """Dane problemu: paczki, parametry, macierz odległości i pamięć podręczna tras."""

    def __init__(self, packages: Sequence[Package], params: Params):
        params.validate()
        if not packages:
            raise DataError("W danych nie ma żadnej paczki.")
        self.packages = list(packages)
        self.params = params
        self.n = len(self.packages)
        self.locs: list[tuple[int, int]] = [WAREHOUSE]
        index: dict[tuple[int, int], int] = {}
        for pk in self.packages:
            if pk.loc not in index:
                index[pk.loc] = len(self.locs)
                self.locs.append(pk.loc)
        self.loc_of = [index[pk.loc] for pk in self.packages]
        self.packages_at: list[list[int]] = [[] for _ in self.locs]
        for p, li in enumerate(self.loc_of):
            self.packages_at[li].append(p)
        self.reward = [pk.reward for pk in self.packages]
        self.D = [[math.hypot(a[0] - b[0], a[1] - b[1]) for b in self.locs] for a in self.locs]
        self.fuel_per_km = params.c / 100.0 * params.b      # zł za 1 km
        self.time_limit = params.g * 60.0                    # minuty
        self._cache: dict[frozenset, tuple[float, tuple[int, ...]]] = {}
        self._exact_cache: dict[frozenset, tuple[float, tuple[int, ...]]] = {}

    # --- trasy -------------------------------------------------------------
    def route(self, key: frozenset) -> tuple[float, tuple[int, ...]]:
        """Szybka (heurystyczna dla > 5 adresów) trasa przez zbiór adresów; z pamięcią podręczną."""
        hit = self._cache.get(key)
        if hit is None:
            hit = self._cache[key] = self._heuristic_route(key)
        return hit

    def exact_route(self, key: frozenset, limit: int = 11) -> tuple[float, tuple[int, ...]]:
        """Trasa optymalna dla <= limit adresów, w przeciwnym razie heurystyczna."""
        if len(key) > limit:
            return self.route(key)
        hit = self._exact_cache.get(key)
        if hit is None:
            pts = sorted(key)
            hit = self._exact_cache[key] = (0.0, ()) if not pts else held_karp(self.D, pts)
        return hit

    def _heuristic_route(self, key: frozenset) -> tuple[float, tuple[int, ...]]:
        pts = sorted(key)
        n = len(pts)
        D = self.D
        if n == 0:
            return 0.0, ()
        if n <= 5:
            best = None
            for perm in itertools.permutations(pts):
                dist = D[0][perm[0]] + D[perm[-1]][0]
                for i in range(n - 1):
                    dist += D[perm[i]][perm[i + 1]]
                if best is None or dist < best[0]:
                    best = (dist, perm)
            return best  # type: ignore[return-value]
        remaining = set(pts)
        tour = [0]
        cur = 0
        while remaining:
            nxt = min(remaining, key=lambda j: D[cur][j])
            tour.append(nxt)
            remaining.remove(nxt)
            cur = nxt
        tour.append(0)
        improved = True
        while improved:
            improved = False
            for i in range(1, len(tour) - 2):
                for j in range(i + 1, len(tour) - 1):
                    a, b, c_, d_ = tour[i - 1], tour[i], tour[j], tour[j + 1]
                    if D[a][c_] + D[b][d_] < D[a][b] + D[c_][d_] - 1e-12:
                        tour[i:j + 1] = reversed(tour[i:j + 1])
                        improved = True
        dist = sum(D[tour[i]][tour[i + 1]] for i in range(len(tour) - 1))
        return dist, tuple(tour[1:-1])


# =============================================================================
# Stan rozwiązania i przeszukiwanie lokalne
# =============================================================================

class Eval(NamedTuple):
    delta: float
    moves: list
    touched: dict
    sizes: dict
    dists: dict
    d_reward: float
    d_n: int
    total_dist: float


class State:
    """Przydział paczek do kursów: assign[p] = -1 (niedostarczona) albo numer kursu."""

    def __init__(self, inst: Instance):
        self.inst = inst
        n = inst.n
        self.assign = [-1] * n
        self.cnt: list[dict[int, int]] = [dict() for _ in range(n)]   # kurs -> {adres: liczba paczek}
        self.size = [0] * n
        self.dist = [0.0] * n
        self.total_dist = 0.0
        self.total_n = 0
        self.total_reward = 0.0
        self.active_list: list[int] = []
        self.active_set: set[int] = set()

    # --- miary -------------------------------------------------------------
    @property
    def profit(self) -> float:
        return self.total_reward - self.inst.fuel_per_km * self.total_dist

    @property
    def minutes(self) -> float:
        p = self.inst.params
        return 60.0 * self.total_dist / p.v + p.d * self.total_n

    def load(self, assign: Sequence[int]) -> None:
        inst = self.inst
        self.__init__(inst)  # type: ignore[misc]
        for p, t in enumerate(assign):
            self.assign[p] = t
            if t >= 0:
                li = inst.loc_of[p]
                self.cnt[t][li] = self.cnt[t].get(li, 0) + 1
                self.size[t] += 1
                self.total_n += 1
                self.total_reward += inst.reward[p]
        for t in range(inst.n):
            if self.size[t]:
                self.dist[t] = inst.route(frozenset(self.cnt[t]))[0]
                self.total_dist += self.dist[t]
                self.active_list.append(t)
                self.active_set.add(t)

    def targets(self) -> list[int]:
        """Dozwolone cele przeniesienia paczki: brak dostawy, kursy niepuste i jeden pusty."""
        t = 0
        while t in self.active_set:
            t += 1
        out = [-1] + self.active_list
        if t < self.inst.n:
            out.append(t)
        return out

    # --- ruchy -------------------------------------------------------------
    def evaluate(self, moves: list[tuple[int, int]]) -> Optional[Eval]:
        inst = self.inst
        assign = self.assign
        touched: dict[int, dict[int, int]] = {}
        d_reward = 0.0
        d_n = 0
        changed = False
        for p, t_new in moves:
            t_old = assign[p]
            if t_old == t_new:
                continue
            changed = True
            li = inst.loc_of[p]
            if t_old >= 0:
                c = touched.get(t_old)
                if c is None:
                    c = touched[t_old] = dict(self.cnt[t_old])
                if c[li] == 1:
                    del c[li]
                else:
                    c[li] -= 1
            else:
                d_reward += inst.reward[p]
                d_n += 1
            if t_new >= 0:
                c = touched.get(t_new)
                if c is None:
                    c = touched[t_new] = dict(self.cnt[t_new])
                c[li] = c.get(li, 0) + 1
            else:
                d_reward -= inst.reward[p]
                d_n -= 1
        if not changed:
            return None
        sizes: dict[int, int] = {}
        dists: dict[int, float] = {}
        total_dist = self.total_dist
        cap = inst.params.m
        for t, c in touched.items():
            sz = sum(c.values())
            if sz > cap:
                return None
            sizes[t] = sz
            nd = inst.route(frozenset(c))[0] if c else 0.0
            dists[t] = nd
            total_dist += nd - self.dist[t]
        total_n = self.total_n + d_n
        minutes = 60.0 * total_dist / inst.params.v + inst.params.d * total_n
        if minutes > inst.time_limit + 1e-9:
            return None
        delta = d_reward - inst.fuel_per_km * (total_dist - self.total_dist)
        return Eval(delta, moves, touched, sizes, dists, d_reward, d_n, total_dist)

    def apply(self, ev: Eval) -> None:
        for t, c in ev.touched.items():
            was = self.size[t] > 0
            self.cnt[t] = c
            self.size[t] = ev.sizes[t]
            self.dist[t] = ev.dists[t]
            now = self.size[t] > 0
            if was and not now:
                self.active_list.remove(t)
                self.active_set.discard(t)
            elif now and not was:
                self.active_list.append(t)
                self.active_set.add(t)
        for p, t in ev.moves:
            self.assign[p] = t
        self.total_dist = ev.total_dist
        self.total_n += ev.d_n
        self.total_reward += ev.d_reward


def greedy_init(st: State) -> None:
    """Zachłanny start: paczki od najwyższej premii, każda do kursu o największym zysku krańcowym."""
    inst = st.inst
    for p in sorted(range(inst.n), key=lambda i: -inst.reward[i]):
        best = None
        for t in st.targets():
            if t == -1:
                continue
            ev = st.evaluate([(p, t)])
            if ev is not None and ev.delta > 1e-9 and (best is None or ev.delta > best.delta):
                best = ev
        if best is not None:
            st.apply(best)


def hill_climb(st: State, max_passes: int = 50) -> None:
    """Przeszukiwanie lokalne: przenoszenie pojedynczych paczek i całych adresów, aż do braku poprawy."""
    inst = st.inst
    for _ in range(max_passes):
        improved = False
        for p in range(inst.n):
            best = None
            cur = st.assign[p]
            for t in st.targets():
                if t == cur:
                    continue
                ev = st.evaluate([(p, t)])
                if ev is not None and ev.delta > 1e-9 and (best is None or ev.delta > best.delta):
                    best = ev
            if best is not None:
                st.apply(best)
                improved = True
        for li in range(1, len(inst.locs)):
            best = None
            for t in st.targets():
                moves = [(p, t) for p in inst.packages_at[li] if st.assign[p] != t]
                if not moves:
                    continue
                ev = st.evaluate(moves)
                if ev is not None and ev.delta > 1e-9 and (best is None or ev.delta > best.delta):
                    best = ev
            if best is not None:
                st.apply(best)
                improved = True
        if not improved:
            break


def anneal(st: State, iterations: int, rng: random.Random, deadline: Optional[float] = None) -> list[int]:
    """Symulowane wyżarzanie; zwraca najlepszy znaleziony przydział."""
    inst = st.inst
    n = inst.n
    n_locs = len(inst.locs)
    avg_reward = sum(inst.reward) / n if n else 1.0
    t0 = max(0.5 * avg_reward, 1e-6)
    t1 = max(0.005 * avg_reward, 1e-7)
    best_assign = list(st.assign)
    best_profit = st.profit
    for it in range(iterations):
        if deadline is not None and (it & 127) == 0 and time.perf_counter() > deadline:
            break
        temp = t0 * (t1 / t0) ** (it / iterations)
        r = rng.random()
        if r < 0.55:
            p = rng.randrange(n)
            t = rng.choice(st.targets())
            if t == st.assign[p]:
                continue
            moves = [(p, t)]
        elif r < 0.80:
            p, q = rng.randrange(n), rng.randrange(n)
            if p == q or st.assign[p] == st.assign[q]:
                continue
            moves = [(p, st.assign[q]), (q, st.assign[p])]
        else:
            if n_locs < 2:
                continue
            li = rng.randrange(1, n_locs)
            t = rng.choice(st.targets())
            moves = [(p, t) for p in inst.packages_at[li] if st.assign[p] != t]
            if not moves:
                continue
        ev = st.evaluate(moves)
        if ev is None:
            continue
        if ev.delta >= 0 or rng.random() < math.exp(ev.delta / temp):
            st.apply(ev)
            if st.profit > best_profit + 1e-9:
                best_profit = st.profit
                best_assign = list(st.assign)
    return best_assign


# =============================================================================
# Plan dnia
# =============================================================================

@dataclass
class Stop:
    location: tuple[int, int]
    packages: list[Package]
    leg_km: float = 0.0           # odległość od poprzedniego punktu

    @property
    def reward(self) -> float:
        return sum(p.reward for p in self.packages)


@dataclass
class TripPlan:
    number: int
    stops: list[Stop]
    return_km: float
    distance_km: float
    travel_min: float
    delivery_min: float
    fuel_cost: float
    fuel_liters: float
    reward: float
    start_min: float = 0.0

    @property
    def time_min(self) -> float:
        return self.travel_min + self.delivery_min

    @property
    def end_min(self) -> float:
        return self.start_min + self.time_min

    @property
    def profit(self) -> float:
        return self.reward - self.fuel_cost

    @property
    def n_packages(self) -> int:
        return sum(len(s.packages) for s in self.stops)


@dataclass
class Plan:
    params: Params
    trips: list[TripPlan]
    undelivered: list[Package]
    n_packages: int
    elapsed_s: float = 0.0
    status: str = ""
    algorithm: str = ""

    @property
    def delivered_count(self) -> int:
        return sum(t.n_packages for t in self.trips)

    @property
    def distance_km(self) -> float:
        return sum(t.distance_km for t in self.trips)

    @property
    def fuel_cost(self) -> float:
        return sum(t.fuel_cost for t in self.trips)

    @property
    def fuel_liters(self) -> float:
        return sum(t.fuel_liters for t in self.trips)

    @property
    def work_min(self) -> float:
        return sum(t.time_min for t in self.trips)

    @property
    def unused_min(self) -> float:
        return max(0.0, self.params.g * 60.0 - self.work_min)

    @property
    def reward(self) -> float:
        return sum(t.reward for t in self.trips)

    @property
    def profit(self) -> float:
        return self.reward - self.fuel_cost

    def to_dict(self) -> dict:
        return {
            "parametry": vars(self.params) if hasattr(self.params, "__dict__") else {},
            "podsumowanie": {
                "paczek_w_danych": self.n_packages,
                "paczek_dostarczonych": self.delivered_count,
                "liczba_kursow": len(self.trips),
                "dystans_km": round(self.distance_km, 4),
                "paliwo_litry": round(self.fuel_liters, 4),
                "koszt_paliwa_zl": round(self.fuel_cost, 2),
                "czas_pracy_min": round(self.work_min, 2),
                "suma_premii_zl": round(self.reward, 2),
                "zysk_zl": round(self.profit, 2),
                "niewykorzystany_czas_min": round(self.unused_min, 2),
                "status": self.status,
                "algorytm": self.algorithm,
                "czas_obliczen_s": round(self.elapsed_s, 3),
            },
            "kursy": [
                {
                    "numer": t.number,
                    "start_min": round(t.start_min, 2),
                    "koniec_min": round(t.end_min, 2),
                    "dystans_km": round(t.distance_km, 4),
                    "powrot_do_magazynu_km": round(t.return_km, 4),
                    "czas_jazdy_min": round(t.travel_min, 2),
                    "czas_doreczen_min": round(t.delivery_min, 2),
                    "paliwo_litry": round(t.fuel_liters, 4),
                    "koszt_paliwa_zl": round(t.fuel_cost, 2),
                    "premie_zl": round(t.reward, 2),
                    "zysk_zl": round(t.profit, 2),
                    "trasa": [
                        {
                            "adres": list(s.location),
                            "odcinek_km": round(s.leg_km, 4),
                            "paczki": [{"id": p.id, "premia": p.reward} for p in s.packages],
                        }
                        for s in t.stops
                    ],
                }
                for t in self.trips
            ],
            "niedostarczone": [p.id for p in self.undelivered],
        }


def build_plan(inst: Instance, st: State, exact_limit: int = 11) -> Plan:
    prm = inst.params
    D = inst.D
    trips: list[TripPlan] = []
    for t in sorted(st.active_list):
        key = frozenset(st.cnt[t])
        _, order = inst.exact_route(key, exact_limit)
        stops: list[Stop] = []
        prev = 0
        dist = 0.0
        for li in order:
            leg = D[prev][li]
            dist += leg
            pk = [inst.packages[p] for p in inst.packages_at[li] if st.assign[p] == t]
            stops.append(Stop(inst.locs[li], pk, leg))
            prev = li
        back = D[prev][0]
        dist += back
        n_pk = sum(len(s.packages) for s in stops)
        trips.append(TripPlan(
            number=0, stops=stops, return_km=back, distance_km=dist,
            travel_min=60.0 * dist / prm.v, delivery_min=prm.d * n_pk,
            fuel_cost=dist * inst.fuel_per_km, fuel_liters=dist * prm.c / 100.0,
            reward=sum(s.reward for s in stops),
        ))
    trips.sort(key=lambda tr: -tr.profit)
    clock = 0.0
    for i, tr in enumerate(trips, 1):
        tr.number = i
        tr.start_min = clock
        clock += tr.time_min
    undelivered = [inst.packages[p] for p in range(inst.n) if st.assign[p] == -1]
    return Plan(prm, trips, undelivered, inst.n)


ALGO_SA = "wyżarzanie + przeszukiwanie lokalne"
ALGO_GREEDY = "zachłanny"
EXACT_MAX_PACKAGES = 8
STATUS_EXACT = "optymalne (potwierdzone pełnym przeglądem)"
STATUS_APPROX = "przybliżone (heurystyka; optimum nie zostało udowodnione)"


def exact_optimum(inst: Instance) -> tuple[tuple[float, float, float], list[int]]:
    """Dokładne optimum pełnym przeglądem podziałów paczek na kursy (tylko dla małych zbiorów).

    Zwraca ((zysk, czas pracy [min], dystans [km]), przydział). Przy równym zysku wygrywa krótszy czas,
    potem mniejszy dystans (reguła A-06).
    """
    n, prm = inst.n, inst.params
    best = {"key": (0.0, 0.0, 0.0), "assign": [-1] * n}

    def leaf(assign: list[int], k: int) -> None:
        groups: list[list[int]] = [[] for _ in range(k)]
        for p, t in enumerate(assign):
            if t >= 0:
                groups[t].append(p)
        dist = reward = 0.0
        count = 0
        for members in groups:
            if members:
                dist += inst.exact_route(frozenset(inst.loc_of[p] for p in members), 20)[0]
                reward += sum(inst.reward[p] for p in members)
                count += len(members)
        minutes = 60.0 * dist / prm.v + prm.d * count
        if minutes > inst.time_limit + 1e-9:
            return
        key = (reward - inst.fuel_per_km * dist, minutes, dist)
        if _better(key, best["key"]):  # type: ignore[arg-type]
            best["key"] = key
            best["assign"] = list(assign)

    def rec(i: int, assign: list[int], sizes: list[int]) -> None:
        if i == n:
            leaf(assign, len(sizes))
            return
        assign.append(-1)
        rec(i + 1, assign, sizes)
        assign.pop()
        for t in range(len(sizes)):
            if sizes[t] < prm.m:
                sizes[t] += 1
                assign.append(t)
                rec(i + 1, assign, sizes)
                assign.pop()
                sizes[t] -= 1
        sizes.append(1)
        assign.append(len(sizes) - 1)
        rec(i + 1, assign, sizes)
        assign.pop()
        sizes.pop()

    rec(0, [], [])
    return best["key"], best["assign"]  # type: ignore[return-value]


def _better(a: tuple[float, float, float], b: tuple[float, float, float], eps: float = 1e-9) -> bool:
    """Czy wynik a (zysk, czas, dystans) jest lepszy od b: większy zysk, potem krótszy czas, potem mniejszy dystans."""
    if a[0] > b[0] + eps:
        return True
    if a[0] < b[0] - eps:
        return False
    if a[1] < b[1] - eps:
        return True
    if a[1] > b[1] + eps:
        return False
    return a[2] < b[2] - eps


def optimize(packages: Sequence[Package], params: Params, *, restarts: int = 3, iterations: int = 30000,
             seed: int = 0, time_budget: Optional[float] = None, exact_limit: int = 11,
             exact_max: int = EXACT_MAX_PACKAGES) -> Plan:
    """Wyznacza plan dnia o możliwie największym zysku (wyżarzanie + przeszukiwanie lokalne).

    Dla zbiorów do `exact_max` paczek wynik jest dodatkowo potwierdzany (lub poprawiany) pełnym przeglądem.
    """
    t_start = time.perf_counter()
    params.validate()
    if not packages:
        return Plan(params, [], [], 0, time.perf_counter() - t_start, "optymalne (brak paczek)", ALGO_SA)
    inst = Instance(packages, params)
    st = State(inst)
    best_assign = [-1] * inst.n
    best_key = (0.0, 0.0, 0.0)
    for r in range(max(1, restarts)):
        rng = random.Random(seed * 1000 + r)
        st.load([-1] * inst.n)
        greedy_init(st)
        deadline = None
        if time_budget is not None:
            deadline = t_start + time_budget * (r + 1) / max(1, restarts)
        cand = anneal(st, iterations, rng, deadline)
        st.load(cand)
        hill_climb(st)
        key = (st.profit, st.minutes, st.total_dist)
        if _better(key, best_key):
            best_key = key
            best_assign = list(st.assign)
    st.load(best_assign)
    hill_climb(st)
    status = STATUS_APPROX
    if inst.n <= exact_max:
        key, assign = exact_optimum(inst)
        if _better(key, (st.profit, st.minutes, st.total_dist)):
            st.load(assign)
        status = STATUS_EXACT
    plan = build_plan(inst, st, exact_limit)
    plan.elapsed_s = time.perf_counter() - t_start
    plan.status = status
    plan.algorithm = ALGO_SA
    return plan


def greedy_plan(packages: Sequence[Package], params: Params, exact_limit: int = 11) -> Plan:
    """Plan z samego algorytmu zachłannego (punkt odniesienia do porównania z optymalizacją)."""
    t_start = time.perf_counter()
    params.validate()
    if not packages:
        return Plan(params, [], [], 0, time.perf_counter() - t_start, "optymalne (brak paczek)", ALGO_GREEDY)
    inst = Instance(packages, params)
    st = State(inst)
    greedy_init(st)
    plan = build_plan(inst, st, exact_limit)
    plan.elapsed_s = time.perf_counter() - t_start
    plan.status = STATUS_APPROX
    plan.algorithm = ALGO_GREEDY
    return plan


def check_plan(plan: Plan, packages: Sequence[Package]) -> list[str]:
    """Niezależna kontrola planu na podstawie współrzędnych i oryginalnych danych.

    Nie ufa metrykom zapisanym przez solver. Przelicza każdy odcinek, powroty,
    czas, premię, paliwo, harmonogram oraz sprawdza pełny podział identyfikatorów.
    Tolerancja 1e-6 dotyczy błędów arytmetyki zmiennoprzecinkowej.
    """
    errs: list[str] = []
    prm = plan.params
    try:
        prm.validate()
    except DataError as exc:
        return [str(exc)]
    source = {p.id: p for p in packages}
    if len(source) != len(packages):
        errs.append("Powtórzone ID w danych źródłowych.")
    if plan.n_packages != len(packages):
        errs.append("Liczba paczek w planie nie zgadza się z danymi.")
    seen: dict[str, int] = {}
    total_min = 0.0

    def metric(actual: float, expected: float, label: str) -> None:
        if not math.isfinite(actual) or not math.isclose(actual, expected, rel_tol=0.0, abs_tol=1e-6):
            errs.append(f"{label}: zapisano {actual}, oczekiwano {expected:.6f}.")

    for i, tr in enumerate(plan.trips, 1):
        label = f"Kurs {i}"
        if tr.number != i:
            errs.append(f"{label}: niepoprawny numer kursu {tr.number}.")
        if tr.n_packages > prm.m:
            errs.append(f"{label}: {tr.n_packages} paczek > pojemność {prm.m}.")
        if tr.n_packages == 0:
            errs.append(f"{label}: pusty kurs.")
        prev = WAREHOUSE
        dist = reward = 0.0
        count = 0
        for j, stop in enumerate(tr.stops, 1):
            if not stop.packages:
                errs.append(f"{label}, punkt {j}: brak paczek.")
            leg = math.hypot(stop.location[0] - prev[0], stop.location[1] - prev[1])
            metric(stop.leg_km, leg, f"{label}, punkt {j}: dystans odcinka")
            dist += leg
            prev = stop.location
            for p in stop.packages:
                count += 1
                seen[p.id] = seen.get(p.id, 0) + 1
                original = source.get(p.id)
                if original is None:
                    errs.append(f"Paczka {p.id} spoza danych.")
                    continue
                if p != original:
                    errs.append(f"Paczka {p.id}: zmienione dane względem źródła.")
                if original.loc != stop.location:
                    errs.append(f"Paczka {p.id} dostarczona pod zły adres.")
                reward += original.reward
        back = math.hypot(prev[0] - WAREHOUSE[0], prev[1] - WAREHOUSE[1])
        dist += back
        travel = 60.0 * dist / prm.v
        delivery = count * prm.d
        fuel = dist * prm.c / 100.0
        metric(tr.return_km, back, f"{label}: powrót do magazynu")
        metric(tr.distance_km, dist, f"{label}: dystans kursu")
        metric(tr.travel_min, travel, f"{label}: czas jazdy")
        metric(tr.delivery_min, delivery, f"{label}: czas doręczeń")
        metric(tr.fuel_liters, fuel, f"{label}: zużycie paliwa")
        metric(tr.fuel_cost, fuel * prm.b, f"{label}: koszt paliwa")
        metric(tr.reward, reward, f"{label}: suma premii")
        metric(tr.start_min, total_min, f"{label}: czas rozpoczęcia")
        total_min += travel + delivery

    for pid, k in seen.items():
        if k > 1:
            errs.append(f"Paczka {pid} dostarczona {k} razy.")
    skipped: set[str] = set()
    for p in plan.undelivered:
        if p.id in skipped:
            errs.append(f"Paczka {p.id} powtórzona na liście niedostarczonych.")
        skipped.add(p.id)
        if source.get(p.id) != p:
            errs.append(f"Paczka {p.id}: niezgodne dane na liście niedostarczonych.")
    if set(seen) & skipped:
        errs.append("Paczka występuje jako dostarczona i niedostarczona.")
    if set(seen) | skipped != set(source):
        errs.append("Podział paczek dostarczonych i niedostarczonych nie zgadza się z danymi.")
    metric(plan.work_min, total_min, "Łączny czas pracy")
    if total_min > prm.g * 60 + 1e-6:
        errs.append(f"Czas pracy {total_min:.2f} min przekracza limit {prm.g * 60:.2f} min.")
    return errs


# =============================================================================
# Raport tekstowy
# =============================================================================

def zl(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",") + " zł"


def km(x: float) -> str:
    return f"{x:.2f}".replace(".", ",") + " km"


def num(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def hm(minutes: float) -> str:
    total = int(round(minutes))
    return f"{total // 60}:{total % 60:02d}"


def format_report(plan: Plan) -> str:
    p = plan.params
    L: list[str] = []
    bar = "=" * 76
    L += [bar, "PLAN DNIA KURIERA", bar]
    L.append(f"Parametry: b = {num(p.b, 2)} zł/l, c = {num(p.c)} l/100 km, g = {num(p.g)} h, "
             f"m = {p.m} paczek, v = {num(p.v)} km/h, d = {num(p.d)} min")
    L.append(f"Paczek w danych: {plan.n_packages}, dostarczonych: {plan.delivered_count}, "
             f"niedostarczonych: {len(plan.undelivered)}, kursów: {len(plan.trips)}")
    L.append("")
    for tr in plan.trips:
        L.append(f"--- Kurs {tr.number}  (praca {hm(tr.start_min)} - {hm(tr.end_min)}, czas kursu {hm(tr.time_min)}) ---")
        path = " -> ".join(["Magazyn (0,0)"] + [f"{i}. ({s.location[0]},{s.location[1]})"
                                                for i, s in enumerate(tr.stops, 1)] + ["Magazyn (0,0)"])
        L.append("  Trasa: " + path)
        for i, s in enumerate(tr.stops, 1):
            pk = ", ".join(f"#{q.id} [{zl(q.reward)}]" for q in s.packages)
            L.append(f"  {i}. adres ({s.location[0]}, {s.location[1]})  odcinek {km(s.leg_km)}  paczki: {pk}")
        L.append(f"  powrót do magazynu: {km(tr.return_km)}")
        L.append(f"  Paczek: {tr.n_packages}/{p.m} | dystans {km(tr.distance_km)} | jazda {num(tr.travel_min, 2)} min"
                 f" + doręczenia {num(tr.delivery_min, 2)} min | paliwo {zl(tr.fuel_cost)}"
                 f" | premie {zl(tr.reward)} | zysk kursu {zl(tr.profit)}")
        L.append("")
    L += [bar, "PODSUMOWANIE", bar]
    order = [f"#{q.id}" for tr in plan.trips for s in tr.stops for q in s.packages]
    L.append("Kolejność dostaw (kursy po kolei): " + (", ".join(order) if order else "brak dostaw"))
    L.append(f"Liczba kursów:               {len(plan.trips)}")
    L.append(f"Łączny dystans:              {km(plan.distance_km)} ({num(plan.fuel_liters, 2)} l paliwa)")
    L.append(f"Łączny koszt paliwa:         {zl(plan.fuel_cost)}")
    util = 100.0 * plan.work_min / (p.g * 60.0) if p.g > 0 else 0.0
    L.append(f"Łączny czas pracy:           {hm(plan.work_min)} h ({num(plan.work_min, 2)} min), "
             f"limit {num(p.g, 2)} h, wykorzystano {num(util)}%")
    L.append(f"Niewykorzystany czas:        {num(plan.unused_min, 2)} min")
    L.append(f"Suma premii za paczki:       {zl(plan.reward)}")
    L.append(f"ZYSK KURIERA (premie - paliwo): {zl(plan.profit)}")
    if plan.undelivered:
        ids = ", ".join("#" + q.id for q in plan.undelivered[:60])
        more = f" (+{len(plan.undelivered) - 60} kolejnych)" if len(plan.undelivered) > 60 else ""
        L.append(f"Niedostarczone paczki:       {ids}{more}")
    L.append(f"Status rozwiązania:          {plan.status or 'nieokreślony'}")
    if plan.algorithm:
        L.append(f"Algorytm:                    {plan.algorithm}")
    L.append("")
    L += [bar, "GRAF SKIEROWANY (krawędzie: skąd -> dokąd, długość)", bar]
    for tr in plan.trips:
        pts = [WAREHOUSE] + [s.location for s in tr.stops] + [WAREHOUSE]
        legs = [s.leg_km for s in tr.stops] + [tr.return_km]
        edges = "; ".join(f"({a[0]},{a[1]})->({b[0]},{b[1]}) {km(d)}" for a, b, d in zip(pts, pts[1:], legs))
        L.append(f"Kurs {tr.number}: {edges}")
    return "\n".join(L)


def format_comparison(plans: Sequence[Plan]) -> str:
    """Tabela porównawcza algorytmów na tych samych danych."""
    L = ["PORÓWNANIE ALGORYTMÓW (te same dane i ten sam model ograniczeń)",
         f"{'Algorytm':<38}{'Zysk':>14}{'Dystans':>14}{'Czas pracy':>13}{'Kursy':>7}{'Czas obl.':>11}"]
    for pl in plans:
        L.append(f"{pl.algorithm:<38}{zl(pl.profit):>14}{km(pl.distance_km):>14}{hm(pl.work_min) + ' h':>13}"
                 f"{len(pl.trips):>7}{num(pl.elapsed_s, 2) + ' s':>11}")
    best = max(pl.profit for pl in plans)
    for pl in plans:
        gap = best - pl.profit
        L.append(f"  {pl.algorithm}: status - {pl.status or 'nieokreślony'}; strata względem najlepszego: {zl(gap)}")
    return "\n".join(L)


# =============================================================================
# Graf skierowany (PNG)
# =============================================================================

def make_figure(plan: Plan):
    """Buduje rysunek matplotlib z grafem skierowanym kursów; None, jeśli brak matplotlib."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D
    except ImportError:
        return None

    palette = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf", "#8c564b", "#e377c2",
               "#bcbd22", "#393b79"]
    fig, ax = plt.subplots(figsize=(11, 9))
    visited = {s.location for tr in plan.trips for s in tr.stops}
    idle = sorted({q.loc for q in plan.undelivered} - visited)
    if idle:
        ax.scatter([a for a, _ in idle], [b for _, b in idle], marker="x", c="#999999", s=40, zorder=2)
    handles = []
    # Zachowujemy węzeł we właściwych współrzędnych; przy wspólnym adresie
    # odsuwamy jedynie etykiety, aby widoczne były wszystkie wizyty.
    visits: dict[tuple[int, int], list[tuple[int, int, str]]] = {}
    for k, tr in enumerate(plan.trips):
        for i, stop in enumerate(tr.stops, 1):
            visits.setdefault(stop.location, []).append((tr.number, i, palette[k % len(palette)]))
    for k, tr in enumerate(plan.trips):
        color = palette[k % len(palette)]
        pts = [WAREHOUSE] + [s.location for s in tr.stops] + [WAREHOUSE]
        rad = 0.10 + 0.04 * (k % 4)
        for a, b in zip(pts, pts[1:]):
            ax.annotate("", xy=b, xytext=a, zorder=3,
                        arrowprops=dict(arrowstyle="-|>", color=color, lw=1.6, shrinkA=9, shrinkB=9,
                                        connectionstyle=f"arc3,rad={rad}", mutation_scale=14))
        handles.append(Line2D([0], [0], color=color, lw=2.5,
                              label=f"Kurs {tr.number}: {tr.n_packages} paczek, {num(tr.distance_km)} km, "
                                    f"zysk {zl(tr.profit)}"))
    for loc, labels in visits.items():
        if len(labels) == 1:
            _, i, color = labels[0]
            ax.scatter([loc[0]], [loc[1]], s=230, c=color, edgecolors="white", zorder=4)
            ax.text(*loc, str(i), color="white", ha="center", va="center",
                    fontsize=8, fontweight="bold", zorder=5)
        else:
            ax.scatter([loc[0]], [loc[1]], s=80, c="white", edgecolors="#333333", zorder=4)
            for k, (number, i, color) in enumerate(labels):
                angle = math.pi / 4 + 2 * math.pi * k / len(labels)
                dx, dy = 22 * math.cos(angle), 22 * math.sin(angle)
                ax.annotate(f"{number}:{i}", xy=loc, xytext=(dx, dy), textcoords="offset points",
                            ha="center", va="center", fontsize=8, color="white", fontweight="bold",
                            bbox=dict(boxstyle="round,pad=0.25", fc=color, ec="white"),
                            arrowprops=dict(arrowstyle="-", color=color, lw=0.9), zorder=5)
    ax.scatter([0], [0], marker="s", s=260, c="black", zorder=6)
    ax.annotate("Magazyn (0,0)", (0, 0), textcoords="offset points", xytext=(10, -16), fontsize=9, zorder=6)
    if idle:
        handles.append(Line2D([0], [0], marker="x", color="#999999", lw=0, label="adres bez dostawy"))
    all_x = [0] + [s.location[0] for tr in plan.trips for s in tr.stops] + [a for a, _ in idle]
    all_y = [0] + [s.location[1] for tr in plan.trips for s in tr.stops] + [b for _, b in idle]
    ax.set_xlim(-1.5, max(all_x) + 2)
    ax.set_ylim(-1.5, max(all_y) + 2)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("X [km]" + ("  |  Etykieta K:P = numer kursu i punktu wspólnego" if any(len(v) > 1 for v in visits.values()) else ""))
    ax.set_ylabel("Y [km]")
    ax.grid(True, alpha=0.25)
    ax.set_title(f"Graf skierowany kolejności dostaw  |  zysk {zl(plan.profit)}, paliwo {zl(plan.fuel_cost)}, "
                 f"czas pracy {hm(plan.work_min)} h", fontsize=11)
    if handles:
        ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=2,
                  fontsize=8, framealpha=0.9)
    fig.tight_layout()
    return fig


def draw_graph(plan: Plan, path: str | Path) -> bool:
    """Zapisuje graf skierowany kursów do pliku PNG. Zwraca False, jeśli brak matplotlib."""
    fig = make_figure(plan)
    if fig is None:
        return False
    import matplotlib.pyplot as plt
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return True


# =============================================================================
# Interfejs wiersza poleceń
# =============================================================================

def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    d = Params()
    ap = argparse.ArgumentParser(description="Optymalizacja zysków kuriera (problem komiwojażera z premiami).")
    ap.add_argument("input", nargs="?", help="plik z paczkami: .csv, .xlsx lub baza SQLite (.db/.sqlite)")
    ap.add_argument("--table", default="paczki", help="nazwa tabeli w bazie SQLite (domyślnie: paczki)")
    ap.add_argument("--b", type=float, default=d.b, help=f"cena paliwa [zł/l] (domyślnie {d.b})")
    ap.add_argument("--c", type=float, default=d.c, help=f"spalanie [l/100 km] (domyślnie {d.c})")
    ap.add_argument("--g", type=float, default=d.g, help=f"limit czasu pracy [h] (domyślnie {d.g})")
    ap.add_argument("--m", type=int, default=d.m, help=f"pojemność samochodu [paczek] (domyślnie {d.m})")
    ap.add_argument("--v", type=float, default=d.v, help=f"prędkość [km/h] (domyślnie {d.v})")
    ap.add_argument("--d", type=float, default=d.d, help=f"czas doręczenia jednej paczki [min] (domyślnie {d.d})")
    ap.add_argument("--graph", metavar="PLIK.png", help="zapisz graf skierowany tras jako PNG")
    ap.add_argument("--report", metavar="PLIK.txt", help="zapisz raport tekstowy do pliku")
    ap.add_argument("--json", metavar="PLIK.json", help="zapisz plan w formacie JSON")
    ap.add_argument("--seed", type=int, default=0, help="ziarno losowości (powtarzalność wyniku)")
    ap.add_argument("--restarts", type=int, default=3, help="liczba restartów wyżarzania (domyślnie 3)")
    ap.add_argument("--iterations", type=int, default=30000, help="iteracji wyżarzania na restart (domyślnie 30000)")
    ap.add_argument("--time-limit", type=float, default=None, metavar="SEK", help="limit czasu obliczeń [s]")
    ap.add_argument("--compare", action="store_true", help="porównaj algorytm zachłanny z optymalizacją")
    ap.add_argument("--generate-sample", metavar="PLIK.csv", help="wygeneruj przykładowe dane i zakończ")
    ap.add_argument("--n", type=int, default=40, help="liczba paczek w przykładowych danych (domyślnie 40)")
    ap.add_argument("--max-coord", type=int, default=30, help="maksymalna współrzędna w przykładowych danych")
    return ap.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    args = parse_args(argv)
    try:
        if args.generate_sample:
            generate_sample(args.generate_sample, args.n, args.seed or 1, args.max_coord)
            print(f"Zapisano przykładowe dane ({args.n} paczek): {args.generate_sample}")
            return 0
        if not args.input:
            print("Podaj plik z danymi (CSV/XLSX/SQLite) albo użyj --generate-sample. Pomoc: --help", file=sys.stderr)
            return 2
        params = Params(b=args.b, c=args.c, g=args.g, m=args.m, v=args.v, d=args.d)
        params.validate()
        packages = load_packages(args.input, args.table)
        plan = optimize(packages, params, restarts=args.restarts, iterations=args.iterations,
                        seed=args.seed, time_budget=args.time_limit)
        greedy = greedy_plan(packages, params) if args.compare else None
    except (DataError, OSError) as exc:
        print(f"Błąd: {exc}", file=sys.stderr)
        return 2

    problems = check_plan(plan, packages)
    if greedy is not None:
        problems.extend("Algorytm zachłanny: " + err for err in check_plan(greedy, packages))
    if problems:
        print("Błąd: plan odrzucony przez walidator:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    report = format_report(plan)
    print(report)
    if greedy is not None:
        comparison = format_comparison([greedy, plan])
        print("\n" + comparison)
        report += "\n\n" + comparison
    if args.report:
        Path(args.report).write_text(report + "\n", encoding="utf-8")
        print(f"\nRaport zapisano: {args.report}")
    if args.json:
        Path(args.json).write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Plan JSON zapisano: {args.json}")
    if args.graph:
        if draw_graph(plan, args.graph):
            print(f"Graf zapisano: {args.graph}")
        else:
            print("Brak pakietu matplotlib - graf pominięto (pip install matplotlib).", file=sys.stderr)
    print(f"\n(czas obliczeń: {plan.elapsed_s:.1f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
