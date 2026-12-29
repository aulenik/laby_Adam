# Raport z weryfikacji i testów systemu

**Projekt:** System optymalizacji zysków kuriera z dostawy paczek  
**Data:** 20.12.2026  
**Wersja implementacji:** 2 – po poprawkach walidatora i testach GUI  
**Podstawa:** specyfikacja SRS 1.0 dołączona do projektu.

## 1. Środowisko i sposób uruchomienia

Linux x86_64, Python 3.12.16; matplotlib 3.10.8, openpyxl 3.1.5, pandas 2.2.3, Streamlit 1.68.0.
Komenda końcowego zestawu testów:

```bash
python -m unittest -v test_courier test_acceptance test_regression test_app
```

Wynik końcowy: **43/43 zaliczone, 0 nieudanych, 0 błędów, 0 pominiętych; 14,045 s**.
Pełny log: `wyniki_testow.txt`. W trybie AppTest Streamlit emituje niegroźne ostrzeżenia
o braku ScriptRunContext w głównym wątku; wszystkie testy zakończyły się poprawnie.

| Zestaw | Testy | Zaliczone | Cel |
|---|---:|---:|---|
| test_courier | 14 | 14 | Import, model, poprawność małych instancji |
| test_acceptance | 17 | 17 | KA-01–KA-16 (KA-09 w dwóch testach) |
| test_regression | 7 | 7 | Niezależna walidacja i blokowanie zapisu złych planów |
| test_app | 5 | 5 | Wyniki, edycja tabeli, walidacja, zmiana parametrów i opcji solvera |
| Razem | 43 | 43 | 100% wykonanych testów |

Dodatkowo uruchomiono serwer Streamlit lokalnie w trybie headless. Endpoint zdrowia aplikacji
zwrócił odpowiedź `ok`. Testy interfejsu przeprowadzono narzędziem AppTest, nie ręcznie
w przeglądarce zespołu.

## 2. Wynik kryteriów akceptacji

| ID | Sprawdzany warunek | Wynik |
|---|---|---|
| KA-01 | Wczytanie poprawnych danych i parametrów | Zaliczone |
| KA-02 | (0,0) → (3,4) = 5 km | Zaliczone |
| KA-03 | 5 paczek, pojemność 2: 3 kursy, 35 min, 82 zł zysku | Zaliczone |
| KA-04 | Odrzucenie dostawy niemieszczącej się w czasie | Zaliczone |
| KA-05 | 3 paczki w (3,4): 26 min i 25,20 zł | Zaliczone |
| KA-06 | Unikalność paczek | Zaliczone |
| KA-07 | Raport i generowanie grafu skierowanego | Zaliczone |
| KA-08 | Mała instancja o znanym optimum = 7 zł | Zaliczone |
| KA-09 | Walidacja błędnych wejść i obsługa błędu CLI | Zaliczone |
| KA-10 | Pusty plan dla braku opłacalnych dostaw | Zaliczone |
| KA-11 | Proces bez zmian kodu | Zaliczone |
| KA-12 | Dodatkowe metryki i status optimum | Zaliczone |
| KA-13 | 100 paczek, wynik dopuszczalny w max 30 s | Zaliczone |
| KA-14 | Odrzucenie planów z naruszeniem ograniczeń | Zaliczone |
| KA-15 | Dokładność i formatowanie wyników | Zaliczone |
| KA-16 | Dwa algorytmy i porównanie rezultatów | Zaliczone |

W oddzielnym pomiarze KA-13 (generator z ziarnem 3, 100 paczek, domyślne parametry, seed solvera 1)
plan został wyznaczony w około **0,72 s** i przeszedł niezależną walidację. To pojedynczy pomiar
w tym środowisku, nie gwarancja szybkości dla wszystkich danych ani komputerów.

## 3. Przykład – 40 paczek

Dane: `dane_przykladowe.csv`. Parametry: b = 6,5 zł/l, c = 8 l/100 km, g = 8 h,
m = 10, v = 50 km/h, d = 5 min, seed = 0, 3 restarty, 30 000 iteracji na restart.
Polecenie odtwarzające wynik znajduje się w README.

| Metryka | Zachłanny | Wyżarzanie + lokalne przeszukiwanie |
|---|---:|---:|
| Zysk | 1 739,69 zł | 1 971,25 zł |
| Dystans | 260,93 km | 241,32 km |
| Czas pracy (hh:mm, zaokrąglony) | 7:53 | 7:55 |
| Kursy | 4 | 4 |

Wynik lepszej metody: 37 paczek doręczonych z 40, 4 kursy (10, 10, 10, 7 paczek),
łączny czas 474,59 min przy limicie 480 min, 2 096,74 zł premii, 125,49 zł kosztu paliwa,
1 971,25 zł zysku. Poprawa zysku względem metody zachłannej wynosi 231,56 zł, czyli 13,31%.
Wynik przybliżony – nie udowodniono globalnego optimum.
Wszystkie trzy pliki wynikowe (TXT, JSON, PNG) pochodzą z jednego uruchomienia.

## 4. Poprawione usterki

- Walidator odtwarza dystans z danych źródłowych, a więc wykrywa zaniżone czasy, koszty, błędne powroty i premie.
- Weryfikowany jest pełny podział ID na dostarczone/niedostarczone, nie tylko liczba rekordów.
- CLI i GUI nie publikują planu po negatywnej walidacji.
- Raport TXT przechowuje porównanie algorytmów; JSON zawiera metryki powrotu, jazdy i doręczeń.
- GUI identyfikuje zmianę pliku na podstawie zawartości oraz sygnalizuje zmianę ustawień optymalizacji.
- Graf zachowuje współrzędne wspólnego adresu i rozdziela etykiety wizyt poszczególnych kursów.

## 5. Zastrzeżenia i czynności przed oddaniem

Testy nie są dowodem poprawności dla wszystkich możliwych danych. Dla zbiorów większych niż 8 paczek
solwer nie gwarantuje optimum. Parametry czasu obliczeń są orientacyjnym budżetem heurystyki,
nie twardym limitem na wszystkie dodatkowe etapy (w tym przegląd dokładny). Wymagania proponowane
w SRS nadal wymagają zatwierdzenia przez prowadzącego. Nie przeprowadzono manualnego testu
na komputerze prezentacyjnym, więc należy tam powtórzyć uruchomienie i testy. Należy też wpisać
nazwiska członków zespołu w SRS 1.0.
