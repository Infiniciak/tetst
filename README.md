## IT Report Service - Lab 3

### Usługi i granice odpowiedzialności

| Usługa | Odpowiedzialność | Właściciel danych | Nazwa w Eurece | Port |
|---|---|---|---|---:|
| REPORT-SERVICE | Zarządzanie raportami/zgłoszeniami, walidacja Pydantic, zapis i odczyt danych oraz obsługa cache Redis. | REPORT-SERVICE (baza danych + cache) | REPORT-SERVICE | 8101 |
| NOTIFICATION-SERVICE | Przyjmowanie, przechowywanie i udostępnianie powiadomień o zdarzeniach dotyczących zgłoszeń oraz komunikacja z usługami przez odnajdywanie po nazwie w Eurece. | NOTIFICATION-SERVICE (rejestr/pamięć powiadomień) | NOTIFICATION-SERVICE | 8102 |

### Konfiguracja i uruchomienie

- **Python:** `3.14`
- **Zależności:**
  - `fastapi>=0.115,<1.0` — framework webowy i obsługa cyklu życia usług (`REPORT-SERVICE`, `NOTIFICATION-SERVICE`).
  - `pydantic>=2.9,<3.0` — walidacja schematów danych wejściowych i wyjściowych.
  - `starlette>=0.40,<0.48` — warstwa ASGI / obsługa żądań i odpowiedzi HTTP pod spodem FastAPI.
  - `uvicorn[standard]>=0.30,<1.0` — serwer uruchamiający aplikacje FastAPI.
  - `httpx>=0.27,<1.0` — klient HTTP używany do wywołań między usługami z kontrolą czasu oczekiwania oraz w testach integracyjnych.
  - `SQLAlchemy>=2.0,<2.1` — obsługa trwałej bazy danych (ORM i sesje).
  - `redis>=5,<7` — obsługa pamięci podręcznej (`cache`) i jej unieważniania.
  - `pytest>=8,<10` — uruchamianie testów jednostkowych i integracyjnych.
  - `py-eureka-client==0.13.3` — klient rejestracji i odnajdywania usług w Eureka Server.
- **Adres Eureka Server:** `http://127.0.0.1:8761`
- **Konfiguracja każdej instancji:**
  - `REPORT-SERVICE`: `EUREKA_SERVER_URL=http://127.0.0.1:8761`, `SERVICE_NAME=REPORT-SERVICE`, `SERVICE_PORT=8101`
  - `NOTIFICATION-SERVICE`: `EUREKA_SERVER_URL=http://127.0.0.1:8761`, `SERVICE_NAME=NOTIFICATION-SERVICE`, `SERVICE_PORT=8102`
- **Komendy uruchomienia i testów:**
  - **`REPORT-SERVICE`:**
    ```powershell
    $env:EUREKA_SERVER_URL = "http://127.0.0.1:8761"
    $env:SERVICE_NAME = "REPORT-SERVICE"
    $env:SERVICE_PORT = "8101"
    $env:PYTHONPATH = "."
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8101
    ```
  - **`NOTIFICATION-SERVICE`:**
    ```powershell
    $env:EUREKA_SERVER_URL = "http://127.0.0.1:8761"
    $env:SERVICE_NAME = "NOTIFICATION-SERVICE"
    $env:SERVICE_PORT = "8102"
    $env:PYTHONPATH = "."
    .\.venv\Scripts\python.exe -m uvicorn notification_service.app.main:app --port 8102
    ```
  - **Uruchomienie testów automatycznych:**
    ```powershell
    $env:PYTHONPATH = "."
    .\.venv\Scripts\python.exe -m pytest -q
    ```
- **Wybrany lokalny sposób uruchomienia rejestru:** Maven / Java (`eureka-server\pom.xml` w katalogu `lab3`) — uruchamianie lokalnego serwera Eureka na porcie `8761` z użyciem Mavena / Javy (bez `docker compose` w `lab3`).
- **Połączenie cyklu życia klienta Eureki z zasobami LAB2:** Klient `py-eureka-client` inicjalizuje rejestrację i odświeżanie wpisu podczas startu aplikacji FastAPI, po zainicjowaniu połączeń i zasobów z LAB2, a przy zamykaniu aplikacji zatrzymuje klienta/wyrejestrowuje instancję i zamyka połączenia z zasobami w sposób uporządkowany bez utraty danych w bazie.

### Kontrakt komunikacji między usługami

- **Usługa wywołująca:** `REPORT-SERVICE`
- **Nazwa logiczna odnajdywanej usługi:** `NOTIFICATION-SERVICE`
- **Metoda i ścieżka HTTP:** `GET /reports/{id}/notifications`
- **Wywołanie wewnętrzne:** `do_service(app_name="NOTIFICATION-SERVICE", service_path="/notifications", return_type="json", timeout=3)`
- **Dane wejściowe i odpowiedź:**
  - **Wejście:** identyfikator zgłoszenia `id` w ścieżce.
  - **Odpowiedź:** `200 OK` (JSON z `report_id` i powiązanymi powiadomieniami) lub `404 Not Found` (brak zgłoszenia o podanym `id` w `REPORT-SERVICE`).
- **Sposób obsługi błędów zależności:** Przy niedostępności `NOTIFICATION-SERVICE`, błędzie połączenia lub przekroczeniu czasu `REPORT-SERVICE` łapie wyjątek i zwraca `503 Service Unavailable`, zachowując `200 OK` na własnym `/health`.
- **Timeout wywołania:** `timeout=3` (`3 s`) ogranicza czekanie na partnera, żeby wolna zależność nie blokowała wątku/workerów usługi wywołującej.
- **Diagram rejestracji i żądania biznesowego:**

  ```text
  1. Rejestracja i odświeżanie (heartbeat / pobieranie rejestru):
     REPORT-SERVICE (:8101)       ──[register / heartbeat]──> Eureka Server (:8761)
     NOTIFICATION-SERVICE (:8102) ──[register / fetch]──────> Eureka Server (:8761)

  2. Żądanie biznesowe:
     Klient ──[GET /reports/{id}/notifications]──> REPORT-SERVICE (:8101) <──> SQLite / Redis
                                                    │
                                                    ├─> szuka NOTIFICATION-SERVICE w lokalnej kopii rejestru
                                                    └─> GET /notifications ──> NOTIFICATION-SERVICE (:8102)
  ```

### Wyniki weryfikacji

| Scenariusz | Stan początkowy i żądanie | Oczekiwany wynik | Wynik rzeczywisty | Przywrócenie stanu |
|---|---|---|---|---|
| Rejestracja | Uruchomienie rejestru i obu usług | Obie instancje `UP` | W panelu Eureki (`127.0.0.1:8761`) widoczne są `REPORT-SERVICE` oraz `NOTIFICATION-SERVICE` ze statusem `UP` | Środowisko aktywne, brak zmian wymagających cofania |
| Odnajdywanie | Wywołanie przepływu dla znanego zasobu | `200` z danymi zależnej usługi | Odpowiedź `200 OK` zawierająca dane z `NOTIFICATION-SERVICE` oraz powiązane dane pobrane z `REPORT-SERVICE`. | Brak zmian wymagających przywracania. |
| Brak zasobu | Wywołanie nieistniejącego ID | `404` | Odpowiedź `404 Not Found` zwracana przy odpytaniu o nieistniejący identyfikator zasobu. | Brak zmian wymagających przywracania. |
| Awaria zależności | Zatrzymanie usługi wywoływanej, ponowienie żądania | `503`; health wywołującej nadal `200` | Zatrzymanie `NOTIFICATION-SERVICE`, `REPORT-SERVICE` zwraca `503` (i `/health` na `REPORT-SERVICE` zostaje `200`). | Ponowne uruchomienie `NOTIFICATION-SERVICE` |
| Ponowne uruchomienie usługi wywoływanej | Restart zatrzymanej usługi, odświeżenie rejestru klienta | Ponownie `200` z danymi | Po ponownym uruchomieniu `REPORT-SERVICE` i odświeżeniu wpisów w rejestrze żądanie ponownie zwraca `200 OK` z danymi. | Restart `REPORT-SERVICE` bez restartowania `NOTIFICATION-SERVICE`. |
| Testy automatyczne | `pytest` bez Eureka Server | Testy z atrapą (`MemoryRedis`, `AsyncMock`), w tym `404` i `503` | Zestaw testów w `pytest` przechodzi bez uruchomionego Eureka Server (`24 passed`) | Brak modyfikacji trwałej bazy lub cache. |

Należy wskazać co najmniej cztery własne testy LAB3 oraz wynik wcześniejszych testów LAB1 i LAB2. Dla odmiennego mapowania błędów należy podać uzasadnienie wynikające z kontraktu.
Własne testy:
1. `test_report_notification_integration_success` — tworzy zgłoszenie (`201`) i pobiera powiadomienia (`200`), sprawdzając wywołanie `do_service(app_name="NOTIFICATION-SERVICE", service_path="/notifications", return_type="json", timeout=3)`.
2. `test_report_notification_integration_failure` — przy wyjątku z `do_service(...)` zwraca `503 Service Unavailable` z komunikatem o błędzie połączenia z `NOTIFICATION-SERVICE`.
3. `test_report_notifications_missing_report_returns_404` — dla nieistniejącego `report_id` zwraca `404` lokalnie, bez wywołania `do_service(...)`.
4. `test_health_stays_200_when_notification_service_fails` — przy awarii `NOTIFICATION-SERVICE` (`503`) własny endpoint `/health` w `REPORT-SERVICE` nadal zwraca `200`.

Wynik wcześniejszych testów LAB1 i LAB2:
`.\.venv\Scripts\python.exe -m pytest -q` daje łącznie `24 passed` (w tym `tests/test_report_service.py`: 5, `tests/test_reports.py`: 8, `tests/test_storage.py`: 7 — walidacja Pydantic, CRUD w SQLite oraz `MISS`/`HIT` i unieważnianie w Redis przechodzą bez regresji).

Uzasadnienie mapowania błędów wynikające z kontraktu:
- `404 Not Found` — brak zgłoszenia w `REPORT-SERVICE`; żądanie kończy się lokalnie przed wywołaniem partnera.
- `503 Service Unavailable` — niedostępność `NOTIFICATION-SERVICE`, błąd połączenia lub przekroczenie `timeout=3`; `REPORT-SERVICE` nie wisi i zachowuje własne `/health` (`200`).


### Ograniczenia i dokumentacja

- zachowanie po niedostępności usługi lub rejestru:
jeśli `NOTIFICATION-SERVICE` jest zatrzymany, `REPORT-SERVICE` odpowiada `503`, ale sam działa dalej. Gdy chwilowo nie odpowiada sam `Eureka Server`, usługi korzystają ze swojej lokalnej kopii rejestru, dopóki nie wygaśnie dzierżawa lub nie trzeba będzie odnaleźć nowych instancji.
- obserwacja wpisu po zatrzymaniu usługi i wpływ lokalnej kopii rejestru:
po wyłączeniu usługi wpis w Eurece nie znika od razu, tylko utrzymuje się do czasu wygaśnięcia dzierżawy, a lokalna kopia rejestru u klientów odświeża się cyklicznie. W tym czasie stany w rejestrze i u klientów mogą chwilowo się różnić.
- dwa wykorzystane źródła dokumentacji i sprawdzone wersje:
Dokumentacja klienta `Eureka` (`0.13.3`) — rejestracja instancji, wysyłanie heartbeat i pobieranie rejestru po nazwie usługi.
Dokumentacja `FastAPI` (`>=0.115,<1.0`) oraz `httpx` (`>=0.27,<1.0`) — cykl życia aplikacji, wywołania HTTP z limitem czasu i mapowanie kodów błędów HTTP.
- problem rozwiązany na podstawie każdego źródła i sposób sprawdzenia:
na podstawie dokumentacji klienta `Eureka` uporządkowano start i zatrzymanie klienta w cyklu życia aplikacji i odnajdywanie NOTIFICATION-SERVICE po nazwie (sprawdzone w panelu `http://127.0.0.1:8761`) i podczas testów awarii/restartu, a na podstawie dokumentacji `FastAPI` i `httpx` ustawiono limit czasu wywołania i kody odpowiedzi błędów zależności (sprawdzone w `pytest` oraz żądaniami HTTP).
- sposób weryfikacji sugestii AI:
podpowiedzi AI dotyczące obsługi klienta rejestru, błędów zależności i testów z atrapami weryfikowano pod kątem zgodności z nazwami usług, portami oraz uruchamiano w pytest i lokalnym środowisku.

### Wkład autorów

- osoba 1 (Bartosz Winczowski): konfiguracja rejestracji i odnajdywania usług w `REPORT-SERVICE` i `NOTIFICATION-SERVICE`, obsługa komunikacji między usługami, limitów czasu i błędów zależności, przygotowanie testów LAB3 oraz weryfikacja testów LAB1–LAB2 i dokumentacji.
