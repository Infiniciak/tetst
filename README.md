# IT Report Service — LAB1

Rozwiązanie dla laboratorium nr 1. Wykonany serwis jest odpowiedzialny za zgłoszenia IT (`Report Service`), który będzie wspołpracował z usługą powiadomień (`Notification Service`)

## Uruchomienie i testy

Wymagania: Python 3.12 lub nowszy, PowerShell. Otwórz terminal w katalogu z tym README i `requirements.txt`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8101
```

W drugim terminalu: `Invoke-RestMethod http://localhost:8101/health`. Dokumentacja: [Swagger UI](http://localhost:8101/docs). Zatrzymanie serwera: `Ctrl+C`. Nie trzeba aktywować środowiska. 

## 1. Problem i granice

Usługa jest odpowiedzialna za obsługiwanie zgłoszeń różnych awarii i problemów w firmie z zakresu IT. Osoba zgłaszająca tworzy dane zgłoszenie, które zostanie przypisane do odpowiedniego działu, gdzie zostanie określone odpowiednim opisem i typem. Personel firmy zarządza zgłoszeniem i statusem.

| Planowana usługa | Odpowiedzialność | Własne dane | Operacje | Potrzebne informacje od innej usługi |
|---|---|---|---|---|
| Report Service | Przechowywanie zgłoszeń, tworzenie nowych zgłoszeń, zmianę statusów oraz udostępnianie informacji o zgłoszeniach. | Zgłoszenia | GET, POST, DELETE | ID od departamentu |
| Notification Service | Obsługa i rejestrowanie powiadomień związanych ze zgłoszeniami IT | Powiadomienia | GET, POST, DELETE | Brak |

Dla wywołania HTTP:
- **Nadawca:** Report Service
- **Odbiorca:** zewnętrzna usługa działów
- **Metoda:** GET
- **Ścieżka:** `/departments/{department_id}`
- **Żądanie:** bez body
- **Odpowiedź:** 200 OK
- **Wydarzenie przy niedostępności:** Zwrócenie błędu 503 przy przerwaniu operacji lub 422 przy braku weryfikacji danego działu

## 2. Model i reguła biznesowa

Model danych dla Report:
- **id** (int automatycznie generowany, wymagany)
- **department_id** (int wymagany, powiązanie z działem departamentu)
- **reported_by** (string wymagany, imię i nazwisko osoby zgłaszającej)
- **report_type** (string wymagany, określa typ zgłoszenia)
- **description** (string wymagany, opisanie problemu)
- **status** (string domyślnie jako unsolved, możliwe stany: `unsolved`, `solved`, `during`)

Reguła biznesowa:
- **Podstawa:** Nowo utworzone zgłoszenie otrzymuje status `unsolved`, ponieważ nie zostało jeszcze rozwiązane.
- **Dozwolona operacja:** Stworzenie zgłoszenia z unikalnym opisem, co skutkuje wystąpieniem kodu `201 CREATED`.
- **Niedozwolona operacja:** Próba utworzenia zgłoszenia z opisem istniejącym już w systemie.
- **Kod błędu:** `409 CONFLICT`.

## 3. Kontrakt API

| Metoda | Ścieżka | Znaczenie | Sukces | Błędy |
|---|---|---|---|---|
| GET | `/health` | Status i nazwa usługi | 200 | ... |
| GET | `/reports` | Lista zgłoszeń | 200 | ... |
| GET | `/reports/{id}` | Szczegóły zgłoszenia | 200 | 404 |
| DELETE | `/reports/{id}` | Usunięcie zgłoszenia | 204 | 404 |
| POST | `/reports` | Utworzenie zgłoszenia | 201 | 409, 422 |
| PATCH | `/reports/{id}/status` | Zmiana statusu zgłoszenia | 200 | 404, 422 |

Przykłady żądań i odpowiedzi:
**201 Success dla `/reports`:**
```json
{
  "id": 1,
  "department_id": 3,
  "reported_by": "John Doe",
  "report_type": "Software",
  "description": "Brak systemu",
  "status": "unsolved"
}
```

**404 Not found**:
```json
{"detail": "Brak zgłoszenia o podanym ID."}
```

**409 Conflict**:
```json
{"detail": "Zgłoszenie z takim opisem już istnieje."}
```

**422 Unprocessable Entity**:
```json
{"detail": [{"loc": ["body", "department_id"], "msg": "Input should be greater than 0"}]}
```

## 4. Testy i stan danych

| Scenariusz | Stan początkowy i dokładne żądanie | Oczekiwany status, treść i stan | Wynik rzeczywisty | Reset danych |
|---|---|---|---|---|
| Health | Brak | 200, {"status": "ok", "service": "IT Report Service"} | Zgodny | Automatyczny |
| Lista i szczegóły | Pusta baza, POST /reports i GET /reports/1 | 200, dane stworzonego zgłoszenia | Zgodny | Automatyczny |
| Zapis → odczyt | Pusta baza, POST /reports | 201, zwrócenie danych z obiektu 1 | Zgodny | Automatyczny |
| Brak zasobu | Pusta baza, GET /reports/999 | 404, informacja o braku obiektu | Zgodny | Automatyczny |
| Usunięcie zasobu | Baza z pierwszym zgłoszeniem, DELETE /reports/1 | 204, brak treści, zasób usunięty | Zgodny | Automatyczny |
| Błędne dane | Pusta baza, POST ze złymi typami | 422, błąd walidacji biblioteki Pydantic | Zgodny | Automatyczny |
| Konflikt | Baza z 1 zgłoszeniem, POST zawierający ten sam opis | 409, brak zmiany w bazie | Zgodny | Automatyczny |
| Reguła biznesowa: dozwolona i niedozwolona operacja | Baza z pierwszym wpisem, próba duplikacji opisu | 409, brak zmiany w bazie | Zgodny | Automatyczny |
| Restart | Aplikacja Uvicorn z dodanym wpisem | Zwrócenie pustej listy po restarcie | Zgodny | Automatyczny |

Wyniki automatycznych testów (`$env:PYTHONPATH = "."; .\.venv\Scripts\python.exe -m pytest -v`):
**`16 passed`** (`tests/test_report_service.py`: 6, `tests/test_reports.py`: 10) na Python `3.14` i `pytest 9.2.0`.

Ponowne uruchomienie: 
Po uruchomieniu serwera (`uvicorn app.main:app`), dodaniu zgłoszenia i wykonaniu żądania `GET`, widoczne są nowe dane. Jest to możliwe, ponieważ aplikacja przechowuje dane w pamięci RAM jako `app.state`. Po ponownym uruchomieniu proces zostaje zrestartowany, a pamięć ulega wyczyszczeniu, dlatego lista wraca do stanu początkowego `[]`.

## 5. Porównanie architektur

```text
Monolit:
[ Klient ] ──(HTTP)──► [ Jedna Aplikacja (Wszystko w 1 procesie) ] ──► [ Wspólna Baza ]

Modularny monolit:
[ Klient ] ──(HTTP)──► [ Aplikacja: (Moduł Zgłoszeń | Moduł Działów) ] ──► [ Wspólna Baza ]

Mikrousługi:
[ Klient ] ──(HTTP)──► [ Report Service (Port 8101) ] ──► [ Baza Zgłoszeń ]
            └──(HTTP)──► [ Notification Service (Port 8102) ] ──► [ Baza Powiadomień ]
```

1. **Dlaczego twoja usługa może być mikrousługą i czym różni się od klasy/modułu?**
Ponieważ zawiera niezależny model danych i może działać na różnych portach. Różnice polegają na tym, że komunikacja z nią odbywa się przez sieć, a nie przez wywołanie metody w kodzie.
2. **Jak wyglądałby system jako monolit?**
Funkcje znajdowałyby się w obrębie jednej aplikacji uzywającej tej samej bazy danych i wdrażanej jako jedna paczka.
3. **Co zmieni podział na usługi, w tym koszty sieci i wpływ awarii zależności?**
Usługi pozwolą na niezależność jeśli chodzi o wdrożenie i skalowalność, w zamian za to koszty sieci zostaną podwyższone wskutek różnych zmian np. opóźnienia czy obsługa sieciowych błędów. Dodatkowo awaria jednej usługi wpływa na procesy w innych usługach.
4. **Którą architekturę wybrałbyś dla obecnej skali problemu i dlaczego?**
Dla obecnej skali problemu najlepszą opcją jest modularny monolit, ponieważ sieć nie jest obciążona, a kod zachowuje odpowiednie granice.

## 6. Dokumentacja wykorzystana podczas pracy

| Odnośnik do fragmentu | Rozwiązywany problem | Co zastosowano w kodzie | Jak sprawdzono działanie |
|---|---|---|---|
| https://fastapi.tiangolo.com/tutorial/body/ | Walidacja danych wejściowych JSON od strony klienta | Modele od biblioteki Pydantic | Wykonanie automatycznych testów wysyłających poprawne i błędne dane |
| https://fastapi.tiangolo.com/tutorial/handling-errors/ | Zwracanie nietypowych kodów błędu | HTTPException z dopasowanymi statusami | Testy na kod 404 i 409 z treścią JSON |


## 7. Ograniczenia, autorzy i AI

Opisz dane w pamięci, ich reset przy restarcie i brak wspólnego stanu między instancjami. Wskaż inne ograniczenia własnej implementacji.
- **Ograniczenia:** 
  * Przechowywanie danych wyłącznie w pamięci RAM (brak trwałej bazy danych).
  * Utrata danych po restarcie procesu aplikacji.
  * Brak wspólnego stanu między osobnymi instancjami usługi.
  * Brak mechanizmów uwierzytelniania i autoryzacji.

- **Autorzy i wkład każdej osoby:** 
  * Bartosz Winczowski – tworzenie architektury, implementacja kodu, testowanie oraz przygotowanie dokumentacji.

- **AI:** Użycie Gemini przy projektowaniu struktury `create_app()`, stworzeniu rozwiązań w pytest oraz weryfikacji błędów. Test i analiza kodu została sprawdzona lokalnie.