# System optymalizacji zysków kuriera

Aplikacja wybiera, które paczki dostarczyć, w ilu kursach i w jakiej kolejności, tak aby zysk
(suma premii minus koszt paliwa) był jak największy przy limicie czasu pracy `g` i pojemności auta `m`.

## Instalacja

Zalecany Python 3.12. Wersja końcowa sprawdzona z Pythonem 3.12.16 oraz zależnościami zapisanymi w requirements.txt.

Na macOS / Linux, po rozpakowaniu projektu, przejdź w terminalu do jego katalogu:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Na Windows użyj `py -3.12 -m venv .venv`, następnie w PowerShell `.\.venv\Scripts\Activate.ps1`
i uruchom polecenie instalacyjne. Środowisko wirtualne nie jest częścią archiwum.

Sam solver (`courier.py`) działa na bibliotece standardowej; `matplotlib` jest potrzebny do grafu,
`openpyxl` do plików XLSX, `streamlit` i `pandas` do interfejsu graficznego.

## Interfejs graficzny (edycja danych wejściowych)

```
python -m streamlit run app.py
```

W przeglądarce można: edytować tabelę paczek (dodawać, usuwać i zmieniać wiersze), wczytać plik CSV/XLSX,
wygenerować dane przykładowe, ustawić parametry b, c, g, m, v, d, uruchomić optymalizację, obejrzeć kursy,
graf skierowany i porównanie z algorytmem zachłannym oraz pobrać dane (CSV), raport (TXT), plan (JSON) i graf (PNG).
Po zmianie danych lub parametrów aplikacja ostrzega, że wynik jest nieaktualny.

## Wiersz poleceń

```
python courier.py --generate-sample dane.csv --n 40        # przykładowe dane
python courier.py dane.csv --b 6.5 --c 8 --g 8 --m 10 --v 50 --d 5 --graph trasa.png
python courier.py dane.xlsx --report wynik.txt --json plan.json --compare
python courier.py baza.db --table paczki
```

Parametry: `--b` cena paliwa [zł/l], `--c` spalanie [l/100 km], `--g` limit pracy [h], `--m` pojemność [paczek],
`--v` prędkość [km/h], `--d` czas doręczenia jednej paczki [min].
Dodatkowo: `--compare` (porównanie z algorytmem zachłannym), `--seed`, `--restarts`, `--iterations`,
`--time-limit` (strojenie obliczeń), `--graph`, `--report`, `--json`.

## Format danych

Jeden wiersz = jedna paczka. Kolumny: `id` (opcjonalna), `x`, `y` (liczby całkowite dodatnie, km), `premia` (zł).
Kilka wierszy z tymi samymi `x`,`y` to kilka paczek pod jednym adresem. Pusty zbiór daje plan pusty.

## Status rozwiązania

Dla zbiorów do 8 paczek wynik jest potwierdzany pełnym przeglądem (status „optymalne”).
Dla większych zbiorów jest to heurystyka (status „przybliżone”): plan spełnia wszystkie ograniczenia,
ale optimum nie zostało udowodnione.

## Testy

```
python -m unittest -v test_courier test_acceptance test_regression test_app
```

- `test_courier.py`: walidacja danych, przykład t = 10 + 3d + 10, porównanie z rozwiązaniem dokładnym.
- `test_acceptance.py`: kryteria akceptacji KA-01…KA-16 ze specyfikacji SRS.
- `test_app.py`: interfejs Streamlit (AppTest, bez przeglądarki; wymaga streamlit).
- `test_regression.py`: niezależne przeliczanie metryk, kontrola danych źródłowych, blokada zapisu niepoprawnego planu i zapis porównania algorytmów.

## Powtórzenie przykładowego wyniku

```bash
python courier.py dane_przykladowe.csv --b 6.5 --c 8 --g 8 --m 10 --v 50 --d 5 --seed 0 --compare --report wynik_przyklad.txt --json plan_przyklad.json --graph trasa_przyklad.png
```

Przy standardowych parametrach i w testowanym środowisku: 37 z 40 paczek, 4 kursy,
241,32 km, 1 971,25 zł zysku. Wynik przybliżony; czas wykonania zależy od komputera.
Na grafie wspólny adres różnych kursów ma etykiety K:P (kurs:punkt). Krzywizna strzałek służy wyłącznie czytelności; koszt oblicza się z odległości euklidesowej.

## Dokumentacja

- SRS (DOCX): obowiązkowe wymagania, propozycje, UML, model i kryteria akceptacji. Zachowana wersja 1.0.
- RAPORT_TESTOW.md i wyniki_testow.txt: wynik testów końcowych.
- WYKORZYSTANIE_AI.md: opis wykorzystania AI i ręcznej weryfikacji przewidzianej po stronie zespołu.
- wynik_przyklad.txt, plan_przyklad.json i trasa_przyklad.png: przykładowe wyniki z tego samego uruchomienia.

## Zmiany w wersji końcowej

Walidator niezależnie przelicza trasę, czas, paliwo, premie i podział paczek.
Interfejs i CLI odrzucają niepoprawne plany przed publikacją. Zmiana danych lub ustawień
optymalizacji oznacza wynik jako nieaktualny. W raporcie TXT zapisywane jest porównanie
algorytmów, jeśli je wybrano. Podajemy wynik heurystyczny jako przybliżony.

