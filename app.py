# -*- coding: utf-8 -*-
"""Interfejs graficzny (Streamlit): edycja danych wejściowych, parametry, optymalizacja, wyniki i graf.

Uruchomienie:  streamlit run app.py
"""

import hashlib
import io
import json
import os
import tempfile

import pandas as pd
import streamlit as st

from courier import (DataError, Params, check_plan, format_comparison, format_report, generate_sample,
                     greedy_plan, hm, km, load_packages, make_figure, optimize, packages_from_rows, zl)

COLUMNS = ["id", "x", "y", "premia"]

st.set_page_config(page_title="Optymalizacja zysków kuriera", layout="wide")


# ----------------------------------------------------------------------------- dane

def sample_df(n: int, seed: int) -> pd.DataFrame:
    fd, path = tempfile.mkstemp(suffix=".csv")
    os.close(fd)
    try:
        generate_sample(path, n=int(n), seed=int(seed))
        return pd.read_csv(path, dtype={"id": str})
    finally:
        os.remove(path)


def packages_to_df(packages) -> pd.DataFrame:
    return pd.DataFrame([{"id": p.id, "x": p.x, "y": p.y, "premia": p.reward} for p in packages], columns=COLUMNS)


def df_to_packages(df: pd.DataFrame):
    rows = df.astype(object).where(df.notna(), None).values.tolist()
    return packages_from_rows(list(df.columns), rows)


def set_table(df: pd.DataFrame) -> None:
    st.session_state.df = df
    st.session_state.ver += 1          # nowy klucz edytora = czysty stan edycji
    st.session_state.pop("result", None)


if "df" not in st.session_state:
    st.session_state.ver = 0
    st.session_state.df = sample_df(40, 1)

# ----------------------------------------------------------------------------- parametry

with st.sidebar:
    st.header("Parametry kuriera")
    b = st.number_input("b – cena paliwa [zł/l]", min_value=0.0, value=6.5, step=0.1, key="b")
    c = st.number_input("c – spalanie [l/100 km]", min_value=0.0, value=8.0, step=0.1, key="c")
    g = st.number_input("g – limit czasu pracy [h]", min_value=0.0, value=8.0, step=0.5, key="g")
    m = st.number_input("m – pojemność samochodu [paczek]", min_value=1, value=10, step=1, key="m")
    v = st.number_input("v – prędkość [km/h]", min_value=0.1, value=50.0, step=1.0, key="v")
    d = st.number_input("d – czas doręczenia paczki [min]", min_value=0.0, value=5.0, step=1.0, key="d")
    st.header("Obliczenia")
    compare = st.checkbox("Porównaj z algorytmem zachłannym", key="compare")
    with st.expander("Ustawienia zaawansowane"):
        seed = st.number_input("Ziarno losowości", min_value=0, value=0, step=1, key="seed")
        restarts = st.number_input("Liczba restartów", min_value=1, value=3, step=1, key="restarts")
        iterations = st.number_input("Iteracji na restart", min_value=100, value=30000, step=1000, key="iterations")

# ----------------------------------------------------------------------------- tabela paczek

st.title("System optymalizacji zysków kuriera")
st.caption("Edytuj tabelę paczek bezpośrednio (dodawaj, usuwaj, zmieniaj wiersze), wczytaj plik albo wygeneruj dane, "
           "ustaw parametry po lewej i kliknij „Optymalizuj”.")

col_a, col_b, col_c, col_d = st.columns([3, 1.4, 1.4, 1.4])
with col_a:
    upload = st.file_uploader("Wczytaj dane z pliku (CSV lub XLSX)", type=["csv", "xlsx"], key="upload")
with col_b:
    n_sample = st.number_input("Liczba paczek", min_value=1, max_value=500, value=40, step=1, key="n_sample")
with col_c:
    st.write("")
    if st.button("Dane przykładowe", key="gen"):
        set_table(sample_df(n_sample, int(st.session_state.get("seed", 0)) + 1))
        st.rerun()
with col_d:
    st.write("")
    if st.button("Wyczyść tabelę", key="clear"):
        set_table(pd.DataFrame({"id": pd.Series(dtype=str), "x": pd.Series(dtype="Int64"),
                                "y": pd.Series(dtype="Int64"), "premia": pd.Series(dtype=float)}))
        st.rerun()

upload_key = (upload.name, hashlib.sha256(upload.getvalue()).hexdigest()) if upload is not None else None
if upload is not None and st.session_state.get("loaded") != upload_key:
    suffix = os.path.splitext(upload.name)[1].lower()
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(upload.getvalue())
        tmp_path = tmp.name
    try:
        set_table(packages_to_df(load_packages(tmp_path)))
        st.session_state.loaded = upload_key
        st.rerun()
    except DataError as exc:
        st.error(f"Nie wczytano pliku: {exc}")
    finally:
        os.remove(tmp_path)

edited = st.data_editor(
    st.session_state.df,
    key=f"editor_{st.session_state.ver}",
    num_rows="dynamic",
    width="stretch",
    column_config={
        "id": st.column_config.TextColumn("id", help="Unikalny identyfikator paczki (może być pusty)"),
        "x": st.column_config.NumberColumn("x [km]", min_value=1, step=1, format="%d", help="Liczba całkowita ≥ 1"),
        "y": st.column_config.NumberColumn("y [km]", min_value=1, step=1, format="%d", help="Liczba całkowita ≥ 1"),
        "premia": st.column_config.NumberColumn("premia [zł]", min_value=0.0, step=0.5, format="%.2f"),
    },
)
st.download_button("Pobierz dane (CSV)", edited.to_csv(index=False).encode("utf-8"), "paczki.csv", "text/csv",
                   key="dl_csv")

# ----------------------------------------------------------------------------- optymalizacja


def signature() -> str:
    return json.dumps([b, c, g, int(m), v, d, compare, seed, restarts, iterations, edited.astype(object).where(edited.notna(), None).values.tolist()],
                      default=str)


if st.button("Optymalizuj", type="primary", key="run"):
    try:
        params = Params(b=float(b), c=float(c), g=float(g), m=int(m), v=float(v), d=float(d))
        params.validate()
        packages = df_to_packages(edited)
        with st.spinner("Trwa optymalizacja…"):
            plan = optimize(packages, params, restarts=int(restarts), iterations=int(iterations), seed=int(seed))
            greedy = greedy_plan(packages, params) if compare else None
        problems = check_plan(plan, packages)
        if greedy is not None:
            problems.extend("Algorytm zachłanny: " + err for err in check_plan(greedy, packages))
        if problems:
            raise DataError("Plan odrzucony przez walidator: " + "; ".join(problems))
        st.session_state.result = {"plan": plan, "greedy": greedy, "packages": packages, "sig": signature()}
    except DataError as exc:
        st.session_state.pop("result", None)
        st.error(f"Błąd danych: {exc}")

# ----------------------------------------------------------------------------- wyniki

res = st.session_state.get("result")
if res:
    plan, greedy, packages = res["plan"], res["greedy"], res["packages"]
    if res["sig"] != signature():
        st.warning("Dane lub parametry zmieniły się od ostatniej optymalizacji. Kliknij „Optymalizuj”, aby odświeżyć wynik.")
    problems = check_plan(plan, packages)
    if problems:
        st.session_state.pop("result", None)
        st.error("Plan odrzucony przez walidator: " + "; ".join(problems))
        st.stop()
    st.subheader("Wynik")
    cols = st.columns(6)
    cols[0].metric("Zysk kuriera", zl(plan.profit))
    cols[1].metric("Suma premii", zl(plan.reward))
    cols[2].metric("Koszt paliwa", zl(plan.fuel_cost))
    cols[3].metric("Czas pracy", f"{hm(plan.work_min)} h")
    cols[4].metric("Dystans", km(plan.distance_km))
    cols[5].metric("Kursy / paczki", f"{len(plan.trips)} / {plan.delivered_count}")
    st.caption(f"Status: {plan.status}. Niewykorzystany czas: {plan.unused_min:.2f} min. "
               f"Niedostarczone paczki: {len(plan.undelivered)}. Czas obliczeń: {plan.elapsed_s:.2f} s.")

    if not plan.trips:
        st.info("Brak opłacalnych dostaw: plan pusty (0 kursów, zysk 0).")
    left, right = st.columns([1, 1])
    with left:
        for tr in plan.trips:
            with st.expander(f"Kurs {tr.number}: {tr.n_packages} paczek, {km(tr.distance_km)}, "
                             f"zysk {zl(tr.profit)}", expanded=tr.number <= 2):
                st.dataframe(pd.DataFrame([
                    {"Lp.": i, "Adres": f"({s.location[0]}, {s.location[1]})", "Odcinek [km]": round(s.leg_km, 2),
                     "Paczki": ", ".join(p.id for p in s.packages), "Premie [zł]": round(s.reward, 2)}
                    for i, s in enumerate(tr.stops, 1)]), hide_index=True, width="stretch")
                st.caption(f"Powrót do magazynu: {km(tr.return_km)}. Czas kursu: {tr.time_min:.2f} min "
                           f"(jazda {tr.travel_min:.2f} + doręczenia {tr.delivery_min:.2f}). "
                           f"Paliwo: {zl(tr.fuel_cost)}.")
        if plan.undelivered:
            st.write("**Niedostarczone paczki:** " + ", ".join("#" + p.id for p in plan.undelivered))
    with right:
        fig = make_figure(plan)
        if fig is None:
            st.warning("Brak pakietu matplotlib – nie można narysować grafu.")
        else:
            st.pyplot(fig)
            buf = io.BytesIO()
            fig.savefig(buf, format="png", dpi=140)
            from matplotlib import pyplot as plt
            plt.close(fig)
            st.download_button("Pobierz graf (PNG)", buf.getvalue(), "trasa.png", "image/png", key="dl_png")

    if greedy is not None:
        st.subheader("Porównanie algorytmów")
        st.code(format_comparison([greedy, plan]), language=None)

    with st.expander("Raport tekstowy"):
        report = format_report(plan)
        if greedy is not None:
            report += "\n\n" + format_comparison([greedy, plan])
        st.code(report, language=None)
        st.download_button("Pobierz raport (TXT)", report.encode("utf-8"), "wynik.txt", "text/plain", key="dl_txt")
        st.download_button("Pobierz plan (JSON)", json.dumps(plan.to_dict(), ensure_ascii=False, indent=2).encode("utf-8"),
                           "plan.json", "application/json", key="dl_json")
