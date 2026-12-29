# Dokumentacja wykorzystania sztucznej inteligencji

**Projekt:** System optymalizacji zysków kuriera z dostawy paczek  
**Narzędzie:** ChatGPT (wspomaganie analizy, wytwarzania i weryfikacji).  
**Data końcowego przeglądu:** 20.12.2026.

## 1. Zakres wsparcia

AI wykorzystano do przygotowania specyfikacji na podstawie zdjęcia zadania, rozpisania wymagań, modelu matematycznego, diagramów UML i kryteriów akceptacji. Następnie AI przeanalizowało dostarczone pliki implementacji, uruchomiło testy, wykryło niedostatecznie niezależne sprawdzanie parametrów trasy oraz wprowadziło poprawki w kopii projektu. AI uzupełniło testy regresji, odświeżyło przykładowe wyniki i przygotowało instrukcję uruchomienia i raport z testów.

Narzędzie AI nie jest wymagane do działania gotowej aplikacji: program nie wysyła zapytań do modelu językowego. Algorytm to klasyczna heurystyka optymalizacyjna (wyżarzanie, przeszukiwanie lokalne, dodatkowo przegląd dokładny dla małych zbiorów).

## 2. Przykładowe polecenia z tej rozmowy

| Polecenie (cytat użytkownika) | Wynik |
|---|---|
| „Przygotuj kompletną formalną specyfikację wymagań systemu optymalizacji zysków kuriera w pliku Word DOCX na podstawie przesłanego zdjęcia i opracowanej specyfikacji. Uwzględnij wymagania funkcjonalne i niefunkcjonalne, model matematyczny, diagramy UML, kryteria akceptacji oraz wykorzystanie AI. Oddziel wymagania źródłowe od proponowanych rozszerzeń.” | Specyfikacja SRS 1.0. |
| „czy tu jest wszystko czy cos jeszcze jest potrzebne?” | Przegląd kodu, zgodności ze specyfikacją, wyniki 31 testów zaliczonych i 3 pominiętych; wykrycie problemu walidacji. |
| „dobra to zmodyfikuj mi co trzeba lub dodaj co trzeba” | Poprawa walidacji oraz eksportu, weryfikacja GUI, testy regresji, raport końcowy, aktualny graf i ZIP. |

Historia wcześniejszego wygenerowania przesłanych plików nie jest tu udokumentowana, dlatego nie przypisuje się jej fikcyjnych promptów. Jeżeli zespół posiada inne rozmowy z AI, powinien uzupełnić tę sekcję rzeczywistymi poleceniami.

## 3. Weryfikacja

- Porównano model z wymaganiami zadania, w tym obowiązkowym powrotem i czasem każdego doręczenia.
- Wykonano testy jednostkowe, akceptacyjne, regresyjne i interfejsu Streamlit.
- Sprawdzono wartości wzorcowe dla małych instancji, m.in. 3 paczki w (3,4): 26 min i 25,20 zł.
- Na podstawie oryginalnych współrzędnych ponownie obliczono metryki każdego planu, bez zaufania do wartości solvera.
- Zapisano przykładowy plan i wyniki porównania metod; rozwiązanie dla 40 paczek oznaczono jako przybliżone.

## 4. Obowiązki zespołu przed oddaniem

Zespół powinien przeczytać i zrozumieć kod, samodzielnie uruchomić aplikację na komputerze prezentacyjnym, zatwierdzić przyjęte założenia i wpisać autorów w specyfikacji. Raport nie poświadcza wykonania tych czynności przez członków zespołu. AI ułatwia wytwarzanie, ale za poprawność oddawanej pracy odpowiada zespół.
