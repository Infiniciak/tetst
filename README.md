## IT Report Service - Lab 4

### Autorzy i ciągłość projektu z LAB1–LAB3

- Autorzy i indywidualny wkład każdej osoby w parze:
Bartosz Winczowski: konfiguracja gateway/main.py, weryfikacja współpracy z REPORT-SERVICE, NOTIFICATION-SERVICE i Eureka Server oraz napisanie i uruchomienie testów integracyjnych test_gateway_integration.py.
- **Temat projektu oraz zachowane komponenty z LAB1–LAB3** (pierwsza usługa z bazą SQLite i cache Redis, druga usługa, Eureka Server):
    - **API Gateway (`gateway/main.py`, port `8080`):** przyjmuje ruch zewnętrzny, kieruje zapytania do usług po nazwie w Eurece (z lokalnym fallbackiem), usuwa prefiks `/api` i dodaje nagłówek `X-Gateway: lab4`. Nie przechowuje stanu ani logiki domenowej.
    - **REPORT-SERVICE (`app/main.py`, port `8101`):** zarządza zgłoszeniami w SQLite, prowadzi `cache-aside` w Redis i waliduje dane w Pydantic. Dla `GET /reports/{id}/notifications` odpytuje `NOTIFICATION-SERVICE` przez Eurekę.
    - **NOTIFICATION-SERVICE (`notification_service/app/main.py`, port `8102`):** przechowuje powiadomienia i udostępnia je przez HTTP. Dla `GET /departments/{department_id}` odpytuje `REPORT-SERVICE` (`/reports`) przez Eurekę.
    - **Eureka Server (port `8761`):** przechowuje rejestr aktywnych instancji (UP) i odpowiada za Service Discovery dla bramki oraz usług.
    - **Redis (port `6379`):** przechowuje wpisy cache-aside dla REPORT-SERVICE.

- **Dodane i zmodyfikowane pliki w repozytorium:**
    - **gateway/main.py**
    - **tests/test_gateway_integration.py**
    - **compose.yaml**

Bramka działa w `gateway/main.py` (FastAPI + `httpx`), nie w Spring Cloud Gateway (`application.yml`). Zapisy `lb://...` i `StripPrefix` w tabeli to odpowiedniki pojęciowe.

### API udostępniane przez bramkę i podział odpowiedzialności

| Metoda i ścieżka klienta (`:8080`) | Identyfikator trasy (`id`) | Usługa docelowa w Eurece (`uri`) | Ścieżka wewnętrzna po `StripPrefix` | Właściciel danych i uzasadnienie udostępnienia |
|---|---|---|---|---|
| `GET`, `POST` `/api/reports` oraz `GET`, `POST`, `PUT`, `PATCH`, `DELETE` `/api/reports/{path}` | `reports` | `lb://REPORT-SERVICE` | /reports, /reports/{path} | REPORT-SERVICE (zarządzanie zgłoszeniami, bazą danych i  cache). Udostępnione dla końcowego klienta. |
| `GET`, `POST` `/api/notifications` oraz `GET`, `POST`, `PUT`, `PATCH`, `DELETE` `/api/notifications/{path}` | `notifications` | `lb://NOTIFICATION-SERVICE` | /notifications, /notifications/{path} | NOTIFICATION-SERVICE (Obsługa zdarzeń i powiadomień). Udostępnione dla końcowego klienta przez bramkę. |

- **Endpointy pozostawione wyłącznie wewnątrz usług (nieudostępnione w bramce) wraz z uzasadnieniem:**
  - Techniczne endpointy `/health`, `/docs` oraz `/openapi.json` poszczególnych usług nie posiadają tras w bramce, aby nie ujawniać wewnętrznej struktury technicznej. Interaktywna dokumentacja dostępna jest bezpośrednio na portach usług (`8101`, `8102`).

- **Podział odpowiedzialności pomiędzy API Gateway, Eureka Server oraz dwie usługi domenowe** (właściciele danych, cache i reguły biznesowej):
  - **API Gateway:** przyjmowanie żądań klienta, odnajdywanie usług w Eurece (z fallbackiem), zdejmowanie prefiksu `/api` i dodawanie nagłówka `X-Gateway: lab4`. Brak bazy danych i logiki domenowej.
  - **Eureka Server:** przechowywanie rejestru aktywnych instancji (`UP`) i obsługa Service Discovery.
  - **Mikrousługi:** właściciele baz danych, cache (`Redis`) oraz reguł biznesowych i walidacji.
  - **BFF (Backend for Frontend):** bramka szyta pod konkretny typ klienta (np. mobile vs web), która składa i przycina dane pod ekran. `gateway/main.py` nie jest BFF, bo oddaje odpowiedzi usług `1:1`.

- **Uzasadnienie limitów `connect-timeout` i `response-timeout` względem limitu wywołania usługa–usługa z LAB3:**
  - Limity w bramce (`connect-timeout: 1000ms`, `GATEWAY_TIMEOUT_SECONDS: 5s`) są dłuższe niż limit wywołania usługa–usługa (`timeout=3s` w `REPORT-SERVICE` przy wywołaniu `NOTIFICATION-SERVICE` oraz przy odpytywaniu zależności w komunikacji usługa–usługa), co pozwala usłudze zależnej obsłużyć błąd i zwrócić kontrolowany status `503` zanim bramka przerwie połączenie.

- **Diagram przepływu żądania przez bramkę, odnajdywania w Eurece, komunikacji między usługami oraz dostępu do SQLite i Redis:**
    ```text
  Klient HTTP -> API Gateway (:8080)
                   ├─[Eureka / :8101]─> REPORT-SERVICE (:8101) <──> SQLite / Redis
                   │                      └─[Eureka, /notifications]─> NOTIFICATION-SERVICE (:8102)
                   └─[Eureka / :8102]─> NOTIFICATION-SERVICE (:8102)
                                          └─[HTTP / Eureka, /reports]─> REPORT-SERVICE (:8101)
     ```

### Uruchomienie, weryfikacja i zatrzymanie środowiska

- **Wersje narzędzi (Python, JDK, Apache Maven, użyte biblioteki):**
  - **Python:** `3.12`
  - **JDK:** `21`
  - **Apache Maven**
  - **FastAPI**
  - **Uvicorn**
- **Zestaw wymaganych procesów, ich katalogi robocze, porty oraz zmienne środowiskowe:**
  - **Redis** (`localhost:6379`), `/lab4`, `compose.yaml`
  - **Eureka Server** (`localhost:8761`), `/lab4/eureka-server`, `compose.yaml`
  - **REPORT-SERVICE** (`localhost:8101`), `/lab4/app`, `EUREKA_SERVER_URL`, `SERVICE_NAME`, `SERVICE_PORT`, `PYTHONPATH`
  - **NOTIFICATION-SERVICE** (`localhost:8102`), `/lab4/notification_service`, `EUREKA_SERVER_URL`, `SERVICE_NAME`, `SERVICE_PORT`, `PYTHONPATH`
  - **API Gateway** (`localhost:8080`), `/lab4/gateway`, `EUREKA_SERVER_URL`, `SERVICE_NAME`, `SERVICE_PORT`, `PYTHONPATH`
- **Polecenia uruchomienia procesów we właściwej kolejności:**
  1. **Eureka i Redis:**
     ```powershell
     docker compose up --build -d
     ```
  2. **`REPORT-SERVICE`:**
     ```powershell
     $env:EUREKA_SERVER_URL = 'http://127.0.0.1:8761'
     $env:SERVICE_NAME = 'REPORT-SERVICE'
     $env:SERVICE_PORT = '8101'$env:PYTHONPATH = "."
     .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8101
     ```
  3. **`NOTIFICATION-SERVICE`:**
     ```powershell
     $env:EUREKA_SERVER_URL = 'http://127.0.0.1:8761'
     $env:SERVICE_NAME = 'NOTIFICATION-SERVICE'
     $env:SERVICE_PORT = '8102'$env:PYTHONPATH = "."
     .\.venv\Scripts\python.exe -m uvicorn notification_service.app.main:app --port 8102
     ```
  4. **`API Gateway`:**
     ```powershell
     $env:EUREKA_SERVER_URL = 'http://127.0.0.1:8761'
     $env:SERVICE_NAME = "API-GATEWAY"
     $env:SERVICE_PORT = "8080"
     $env:PYTHONPATH = "."
     .\.venv\Scripts\python.exe -m uvicorn gateway.main:app --port 8080
     ```

- **Sposób przygotowania danych testowych bez kasowania bazy danych projektu:** Testy nie czyszczą głównej bazy projektu: testy jednostkowe i komponentowe używają tymczasowego SQLite (`tmp_path`) oraz atrap (`MemoryRedis`, `AsyncMock`), a testy przez bramkę tworzą własne rekordy przez `POST /api/reports` i odczytują je po zwróconym `id`.
- **Polecenie uruchomienia dotychczasowych testów jednostkowych (LAB1–LAB3):**
  ```powershell
  $env:PYTHONPATH = "."
  .\.venv\Scripts\python.exe -m pytest --ignore=tests/test_gateway_integration.py -q
  ```

- **Polecenie uruchomienia testów integracyjnych przechodzących przez bramkę (LAB4):**
Wymaga aktywnego środowiska — uruchomionych kontenerów z compose.yaml (przy wolnym porcie 6379) oraz działających procesów usług i bramki na portach :8080, :8101 i :8102.
```powershell
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe -m pytest tests/test_gateway_integration.py -q
```

- **Polecenia poprawnego zatrzymania procesów:**
 - **Uvicorn:** skrót Ctrl + C
 - **Eureka, Redis:** docker compose down

### Wyniki weryfikacji i eksperymentów awarii

| Scenariusz | Żądanie i stan procesów | Oczekiwany wynik | Rzeczywisty status, treść i nagłówki (`X-Gateway`, `X-Cache`) | Wniosek techniczny |
|---|---|---|---|---|
| Odczyt z pierwszej usługi przez bramkę (`MISS` -> `HIT`) | `GET /api/reports/1` (dwukrotnie) | `200 OK`, nagłówki bramki i cache | `200 OK`, `X-Gateway: lab4`, `X-Cache: MISS` (1. wywołanie) / `HIT` (2. wywołanie). | Bramka zachowuje nagłówki diagnostyczne warstwy cache |
| Zapis nowego zgłoszenia i pierwszy odczyt | `POST /api/reports` -> `GET /api/reports/{id}` | `201 Created`, potem `200 OK` | `201 Created` / `200 OK`, `X-Gateway: lab4`, pierwszy `GET` daje `X-Cache: MISS` | Nowy rekord trafia do SQLite, a pierwszy odczyt po `id` wypełnia Redis |
| Unieważnienie cache przy usunięciu | `GET /api/reports/{id}` (`HIT`) -> `DELETE /api/reports/{id}` -> `GET` | Stary wpis znika z Redis | Kolejny `GET` zwraca `404`, `X-Gateway: lab4` | Mutacja usuwa klucz z cache zamiast zwracać nieaktualne dane |
| Błąd walidacji (`422`) | `POST /api/reports` z `department_id: 0` | `422 Unprocessable Entity` | `422`, `X-Gateway: lab4`, `{"detail": [...]}` | Bramka przekazuje błędy walidacji Pydantic bez zmiany treści |
| Konflikt reguły biznesowej (`409`) | Powtórzony `POST /api/reports` dla aktywnego zgłoszenia | `409 Conflict` | `409`, `X-Gateway: lab4`, `{"detail": "..."}` | Reguła duplikatu działa identycznie przez bramkę i bezpośrednio |
| Odczyt z drugiej usługi przez bramkę | `GET /api/notifications` | `200 OK`, lista powiadomień | `200 OK`, `X-Gateway: lab4`, lista JSON | Trasa `/api/notifications` trafia do `NOTIFICATION-SERVICE` po zdjęciu `/api` |
| Brak zasobu (`404` / `422` z usługi) vs brak trasy (`404` z bramki) | `GET /api/reports/UNKNOWN` vs `GET /not-a-route` | Różne źródła i nagłówki | Z usługi: `404` lub `422`, `X-Gateway: lab4`; z bramki: `404`, brak `X-Gateway` | `X-Gateway: lab4` odróżnia odpowiedź usługi od braku trasy w bramce |
| Błędna transformacja ścieżki (podwójny prefiks) | Przekazanie `/api/reports/...` bez zdjęcia `/api` (symulacja błędu `StripPrefix`) | `404 Not Found` z usługi | `404`, `X-Gateway: lab4` | Nagłówek `X-Gateway: lab4` odróżnia błąd mapowania ścieżki od braku trasy w bramce (`404` bez nagłówka) |
| Zatrzymana druga usługa | `GET /api/notifications` przy zgaszonym `NOTIFICATION-SERVICE` | `503 Service Unavailable` | `503`, `X-Gateway: lab4`, komunikat błędu połączenia | Wyłączenie usługi blokuje jej trasy; `/api/reports` działa dalej |
| Zatrzymana zależność w wywołaniu usługa–usługa | `GET /api/reports/{id}/notifications` przy zgaszonym `NOTIFICATION-SERVICE` | `503 Service Unavailable` | `503`, `X-Gateway: lab4`, `{"detail": "..."}` | Błąd partnera jest łapany i zamieniany na `503` przed limitem `GATEWAY_TIMEOUT_SECONDS` |
| Ponowne uruchomienie zatrzymanej usługi i odświeżenie rejestru | Ponowny start usługi i powtórzenie żądania | Powrót `200 OK` bez restartu bramki | `200 OK` po ok. `10–30 s` na odświeżenie rejestru Eureki | Bramka wykrywa powrót instancji dzięki okresowemu odświeżaniu lokalnej kopii rejestru |
| Zatrzymany proces `API Gateway` | Żądanie na port `8080` | Odmowa połączenia | `Connection refused` (`ERR_CONNECTION_REFUSED`) na porcie `8080` | Bramka jest pojedynczym punktem wejścia; jej zatrzymanie blokuje ruch zewnętrzny mimo działania samych usług (`8101`, `8102`) |

- **Wykaz co najmniej czterech własnych testów integracyjnych (nazwy funkcji testowych i sprawdzane asercje):**
  - `test_gateway_process_health`: `GET /health` -> status `200` i `{"status": "ok", "service": "API-GATEWAY"}`.
  - `test_report_route_and_header`: `GET /api/reports/1` z JWT -> `X-Gateway == "lab4"`, status w `{200, 404, 422, 503}` oraz klucz `"id"` przy `200`.
  - `test_notification_route_and_header`: `GET /api/notifications` z JWT -> `X-Gateway == "lab4"` i status w `{200, 404, 503}` (routing do `NOTIFICATION-SERVICE`, bez wywołania usługa–usługa).
  - `test_domain_404_or_422_is_forwarded`: `GET /api/reports/UNKNOWN_ID` z JWT -> `X-Gateway == "lab4"`, status w `{404, 422, 503}` i klucz `"detail"` w JSON.
  - `test_unknown_route_is_not_forwarded`: `GET /not-a-route` -> status `404` i brak nagłówka `X-Gateway`.

- **Zaobserwowane opóźnienia aktualizacji rejestru oraz ograniczenia zastosowanego rozwiązania:**
  - **Opóźnienia rejestru Eureki:** po starcie lub zatrzymaniu usługi zmiana widoczności trwa zwykle ok. `10–30 s`. W oknie przejściowym bramka może kierować ruch pod nieaktualny adres i zwracać `503` (a przy pustym wpisie w rejestrze używa `FALLBACK_URLS`).
  - **Brak Circuit Breaker i Retry:** pojedyncza awaria połączenia lub timeout (`GATEWAY_TIMEOUT_SECONDS`, domyślnie `5.0 s`) od razu kończy się odpowiedzią `503`.
  - **Jeden egzemplarz bramki i Eureki:** działa po jednej instancji bramki i Eureki, a `_resolve_service_base_url` czyta prywatny atrybut `_EurekaClient__applications` (przy zmianie w bibliotece ruch przechodzi na `FALLBACK_URLS`).
  - **Brak weryfikacji auth na samej bramce:** bramka nie sprawdza tokenów ani kluczy — przekazuje nagłówki dalej. Dostęp do `:8080` pozwala wysłać żądanie, ale bez ważnego JWT lub `X-API-Key` usługi odrzucają je kodem `401`.
  - **Brak TLS i otwarte porty usług:** bramka nie szyfruje ruchu, a `:8101` i `:8102` dalej odpowiadają bezpośrednio (wszystko działa wyłącznie na `127.0.0.1`).


### Wykorzystana dokumentacja techniczna (EK_03) i użycie AI

| Źródło oficjalnej dokumentacji i wersja | Rozwiązywany problem | Zastosowana konfiguracja lub rozwiązanie | Sposób weryfikacji działania |
|---|---|---|---|
| HTTPX — QuickStart & Client (`httpx>=0.27,<1.0`) | Przekazywanie żądań z bramki oraz wysyłanie zapytań w testach z limitem czasu i kontrolą nagłówków. | `httpx.AsyncClient(timeout=TIMEOUT_SECONDS, trust_env=False)` w `gateway/main.py` i `httpx.Client(base_url=GATEWAY_URL, timeout=10.0, trust_env=False)` w `tests/test_gateway_integration.py`. | `pytest tests/test_gateway_integration.py -q` — sprawdzenie `X-Gateway == "lab4"`, statusów `200`/`404`/`422`/`503` i `detail`. |
| `py-eureka-client==0.13.3` | Rejestracja bramki w Eurece (`:8761`) i odczyt aktywnej instancji `UP` po nazwie usługi. | `EurekaClient(eureka_server=..., eureka_context="/eureka", ...)` w `lifespan` oraz `_resolve_service_base_url` z `FALLBACK_URLS` i `503`. | Podgląd instancji pod `http://127.0.0.1:8761` oraz żądania przez `:8080` przy działającej i zatrzymanej usłudze. |

- **Zakres wykorzystania narzędzi AI oraz sposób samodzielnej weryfikacji wygenerowanych fragmentów:** Wykorzystanie AI do przerobienia struktury pliku `gateway/main.py`, szablonu testów integracyjnych oraz ustrukturyzowania dokumentacji. Kod został zweryfikowany przez wykonanie zestawu testów integracyjnych `pytest` i testów manualnych przez `curl`.