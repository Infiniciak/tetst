# IT Report Service — System mikrousługowy (LAB1–LAB6)

### Autorzy i podział odpowiedzialności

Projekt realizowany w trybie indywidualnym:

- **Autor 1 (`jhon doe`):**
  - **Mikrousługa 1 (`REPORT-SERVICE`):** zarządzanie zgłoszeniami, walidacja danych wejściowych (`Pydantic`), trwały zapis w bazie SQLite (`SQLAlchemy`), obsługa pamięci podręcznej Redis (`cache-aside`, `TTL`, `X-Cache`) oraz publikacja zdarzeń domenowych (`report.*`).
  - **Mikrousługa 2 (`NOTIFICATION-SERVICE`):** odbiór i przetwarzanie zdarzeń z RabbitMQ (`report.*`), udostępnianie powiadomień oraz obsługa konsumpcji zdarzeń (m.in. `/notifications`, `/notifications/consume`, przez bramkę pod `/api/notifications`), rejestracja w rejestrze Eureka oraz współpraca z `REPORT-SERVICE` z obsługą limitów czasu i błędów zależności (`404`, `502`, `503`).
  - **Infrastruktura, bramkę i testy:** konfiguracja rejestru Eureka (`:8761`), bramki `api-gateway` (`:8080`, trasy `lb://`, `StripPrefix=1`, `X-Gateway`), brokera RabbitMQ (`:5672` / `:15672`), plików `Dockerfile`, `.dockerignore` i `compose.yaml` z wolumenami, a także testy jednostkowe (`pytest` z atrapami) i testy integracyjne przez bramkę.

### Opis domeny biznesowej i granice kontekstów 

- **Problem biznesowy rozwiązywany przez system:** system wspiera rejestrację i obsługę zgłoszeń w powiązaniu z obsługą powiadomień o zmianach ich stanu, z zachowaniem niezależności danych, szybkiego odczytu wspieranego pamięcią podręczną Redis oraz odporności na awarie komponentów.
- **Pojęcia domenowe**
  - **Zgłoszenie / Report (`Report`):** główny obiekt domenowy zarządzany przez `REPORT-SERVICE`, reprezentujący pojedyncze zgłoszenie przypisane do departamentu.
  - **Powiadomienie / Notification (`Notification`):** obiekt domenowy obsługiwany przez `NOTIFICATION-SERVICE`, reprezentujący powiadomienie utworzone w reakcji na zdarzenie domenowe (`NotificationEventIn`).
  - **Zdarzenie domenowe (`ReportCreated`):** komunikat publikowany asynchronicznie przez `RabbitMQ` z unikalnym identyfikatorem `event_id` w celu poinformowania konsumentów (`NOTIFICATION-SERVICE`) o zdarzeniu i synchronizacji stanu.
  - **Pamięć podręczna (`Cache-aside`):** warstwa przyspieszająca odczyt w Redis (`redis:6379`) z określonym czasem życia (`TTL`), nagłówkiem diagnostycznym `X-Cache` (`HIT` / `MISS` / `BYPASS`) oraz unieważnianiem wpisów przy zmianie danych.


### Diagram architektury
| Mikrousługa | Odpowiedzialność domenowa | Właściciel danych i baza | Pamięć podręczna / zdarzenia | Główne reguły biznesowe |
|---|---|---|---|---|
| `REPORT-SERVICE` | Tworzenie, walidacja i odczyt zgłoszeń oraz publikacja zdarzeń po zapisie. | Własna baza SQLite (`/data/app.db` na wolumenie `report_data`) | Redis (`report:{id}`, `TTL`), publikacja zdarzenia `ReportCreated` przez `RabbitMQ` | Walidacja schematu wejściowego (`422`), blokada duplikatów / naruszeń reguł (`409`), błąd braku zgłoszenia (`404`). |
| `NOTIFICATION-SERVICE` | Odbiór zdarzeń zgłoszeń z kolejki, tworzenie i udostępnianie powiadomień. | Własny stan powiadomień usługi (brak dostępu do bazy `REPORT-SERVICE`) | Konsumpcja zdarzeń `report.*` z RabbitMQ (`auto_ack=False`, `basic_ack` / `basic_nack`) | Walidacja schematu zdarzenia (`NotificationEventIn`), obsługa błędów obsługi zdarzeń (`EventHandlingError`) i niedostępności brokera (`503`). |

```text

+--------------------------------------+          +--------------------------------------+
|  OBSZAR 1: REPORT-SERVICE            |          |  OBSZAR 2: NOTIFICATION-SERVICE      |
|                                      |          |                                      |
|  Obiekty: Report (zgłoszenie/raport) |          |  Obiekty: NotificationRecord,        |
|  Reguły: walidacja (422),            |          |           NotificationEventIn        |
|          konflikt (409), brak (404)  |          |  Reguły: walidacja zdarzeń,          |
|  Własne dane:                        |          |          ack/nack, błędy brokera (503) |
|  - baza SQLite (wolumen report_data) |          |  Własne dane:                        |
|  - cache Redis (TTL, X-Cache)        |          |  - stan powiadomień w usłudze        |
+--------------------------------------+          +--------------------------------------+
   ▲                                                       |
   |  (HTTP REST przez nazwę w Eurece:                     |
   |   NOTIFICATION-SERVICE -> REPORT-SERVICE)             |
   +-------------------------------------------------------+
   |                                                       ▲
   |  (zdarzenia z event_id przez RabbitMQ:                |
   |   REPORT-SERVICE -> NOTIFICATION-SERVICE)             |
   +-------------------------------------------------------+
```


### Specyfikacja kontraktów API i zdarzeń

* **Tabela tras w `API Gateway` (`:8080`):**

| Metoda i ścieżka zewnętrzna | Identyfikator trasy (`id`) | URI docelowe (`Eureka`) | Ścieżka wewnętrzna po `StripPrefix=1` | Właściciel danych i uzasadnienie |
|---|---|---|---|---|
| `GET /api/reports`, `POST /api/reports`, `GET /api/reports/{id}`, `DELETE /api/reports/{id}` | `reports` | `lb://REPORT-SERVICE` | `/reports`, `/reports/{id}` | `REPORT-SERVICE` — zarządzanie zgłoszeniami, walidacja, baza SQLite oraz cache Redis. |
| `GET /api/notifications`, `POST /api/notifications/consume` | `notifications` | `lb://NOTIFICATION-SERVICE` | `/notifications`, `/notifications/consume` | `NOTIFICATION-SERVICE` — odczyt powiadomień oraz ręczne/automatyczne wywołanie konsumpcji zdarzeń. |

* **Endpointy REST:** `/health`, `/docs` oraz `/openapi.json` nie mają tras w bramce, aby nie ujawniać wewnętrznej struktury na zewnątrz.
* **Specyfikacja endpointów, przykłady JSON i kody odpowiedzi:**
  * `POST /api/reports` (bramka jako `POST /api/reports`, wewnętrznie `POST /reports`):
    * Żądanie (`Content-Type: application/json`):
      ```json
      {
        "reported_by": "user-1",
        "department_id": 1,
        "report_type": "incident",
        "description": "Awaria drukarki"
      }
      ```
    * Odpowiedź (`201 Created`, nagłówek `X-Gateway: lab4`):
      ```json
      {
        "id": 1,
        "reported_by": "user-1",
        "department_id": 1,
        "report_type": "incident",
        "description": "Awaria drukarki",
        "status": "unsolved"
      }
      ```
    * Błędy: `422 Unprocessable Entity` przy błędnym schemacie lub braku wymaganych pól, `409 Conflict` przy naruszeniu reguły biznesowej (duplikat / niedozwolony stan).
  * `GET /api/reports/{id}` (bramka jako `GET /api/reports/{id}`, wewnętrznie `GET /reports/{id}`):
    * Odpowiedź (`200 OK`, nagłówki `X-Gateway: lab4` oraz `X-Cache: HIT | MISS | BYPASS`): zwraca obiekt zgłoszenia w formacie JSON.
    * Błędy: `404 Not Found` (z nagłówkiem `X-Gateway: lab4`), gdy zgłoszenie o podanym `id` nie istnieje.
  * `GET /api/notifications` oraz `POST /api/notifications/consume` (bramka kieruje do `NOTIFICATION-SERVICE`):
    * Odpowiedź (`200 OK`, nagłówek `X-Gateway: lab4`): zwraca listę zarejestrowanych powiadomień utworzonych na podstawie zdarzeń.
    * Błędy: `503 Service Unavailable` oznacza niedostępność usługi lub brokera.

* **Pamięć podręczna Redis (`cache-aside`):**
  * **Klucz i `TTL`:** wpisy w Redis przechowują zserializowany JSON zgłoszenia pod kluczem opartym o identyfikator zasobu (np. `report:{id}`) z określonym czasem wygaśnięcia `TTL`.
  * **Nagłówek `X-Cache`:**
    * `MISS` — brak klucza w Redis; usługa pobiera rekord z bazy SQLite, zapisuje w Redis z `TTL` i zwraca dane.
    * `HIT` — rekord znaleziony w Redis; odpowiedź wraca bez odpytywania bazy SQLite.
    * `BYPASS` — błąd połączenia z Redis; usługa omija cache i czyta bezpośrednio z SQLite bez przerywania żądania.
  * **Unieważnianie:** przy modyfikacji/usunięciu zgłoszenia (oraz po konsumpcji powiązanego zdarzenia z RabbitMQ) wpis w Redis jest usuwany (`DEL`), aby kolejne odczyty pobrały aktualny stan.

- **Specyfikacja zdarzeń RabbitMQ:**
  - **Parametry routingu:** wymiennik (`pawoom.events`), klucz routingu (`report.*` / `report.created`) oraz kolejka (`notifications.service.q`) z potwierdzaniem przetwarzania (`auto_ack=False`, `basic_ack` przy sukcesie, `basic_nack(..., requeue=True)` przy błędzie).
  - **Przykładowy ładunek JSON zdarzenia (`ReportCreated`):**
    ```json
    {
      "event_id": "550e8400-e29b-41d4-a716-446655440000",
      "event_type": "report.created",
      "occurred_at": "2026-12-01T02:54:00Z",
      "payload": {
        "id": 1,
        "report_id": 1,
        "department_id": 1,
        "report_type": "incident",
        "description": "Awaria drukarki"
      }
    }
    ```

### Instrukcja uruchomienia i weryfikacji:
- **Wymagania wstępne:** zainstalowany Docker oraz Docker Compose na hoście, Python `3.12+` w lokalnym środowisku wirtualnym (`.venv`) do uruchamiania testów automatycznych (`pytest`).
- **Procedura uruchomienia systemu w Docker Compose:**
  1. Czyszczenie poprzednich kontenerów i wolumenów testowych:
     ```powershell
     docker compose down -v
     ```
  2. Zbudowanie obrazów i uruchomienie całego systemu jednym poleceniem:
     ```powershell
     docker compose up --build -d
     ```
  3. Weryfikacja, osiągnięcia stanu `Up` / `(healthy)` dla usług:
     ```powershell
     docker compose ps
     ```

- **Przykładowe zapytania `curl.exe` weryfikujące działanie przez bramkę:**

```powershell
# Utworzenie zasobu
curl.exe -i -X POST "http://127.0.0.1:8080/api/reports" -H "Content-Type: application/json" -d "{\"reported_by\":\"user-1\",\"department_id\":1,\"report_type\":\"incident\",\"description\":\"Awaria drukarki\"}"
```

```powershell
# Odczyt z cache-aside w Redis (pierwsze wywołanie: MISS, drugie wywołanie: HIT)
curl.exe -i "http://127.0.0.1:8080/api/reports/1"
curl.exe -i "http://127.0.0.1:8080/api/reports/1"
```

```powershell
# Pobranie powiadomień (i ewentualne wymuszenie konsumpcji zdarzeń)
curl.exe -i -X POST "http://127.0.0.1:8080/api/notifications/consume"
curl.exe -i "http://127.0.0.1:8080/api/notifications"
```

- **Wykonanie testów automatycznych (pytest):**

```powershell
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe -m pytest -q
```

- **Przykładowe logi i potwierdzenia działania:**

Wynik docker compose ps: wszystkie kontenery (eureka, api-gateway, mikrousługi domenowe, redis, rabbitmq) widoczne jako Up (oraz healthy tam, gdzie zdefiniowano healthcheck), bez pętli restartów.

Wynik pytest -q: wszystkie testy jednostkowe z atrapami oraz testy integracyjne wywołujące system przez bramkę :8080 kończą się statusem passed.

Panele diagnostyczne oraz zrzuty ekranu potwierdzające działanie w katalogu docs/img/:

Zatrzymanie środowiska:

```powershell
# Zatrzymanie kontenerów z zachowaniem wolumenów danych
docker compose down
```

```powershell
# Zatrzymanie kontenerów i usunięcie wolumenów
docker compose down -v
```

### Wyniki weryfikacji i eksperymentów awarii (LAB1–LAB6)

| Scenariusz / eksperyment | Warunki testu i działanie | Oczekiwany rezultat | Wynik rzeczywisty i wniosek |
|---|---|---|---|
| Trwałość bazy na wolumenie | Utworzenie zasobu, `docker compose down`, `docker compose up -d`, ponowny odczyt `GET` | Dane zachowane na wolumenie po ponownym uruchomieniu kontenerów | Dane w bazie SQLite pozostają zachowane po odtworzeniu kontenerów; dopiero `docker compose down -v` czyści wolumen. |
| Cache `MISS` -> `HIT` i awaria Redis | Pierwsze `GET /api/reports/{id}`, drugie `GET /api/reports/{id}`, a następnie zatrzymanie `redis` i kolejny `GET` | Pierwszy odczyt `MISS`, drugi `HIT`, a po awarii Redis `BYPASS` i poprawna odpowiedź `200 OK` | `X-Cache` zmienia się zgodnie z cyklem `MISS` -> `HIT`, a po zatrzymaniu Redis usługa działa dalej w trybie `BYPASS` bez przerywania odczytu. |
| Awaria brokera / brak dostępności `NOTIFICATION-SERVICE` | Zatrzymanie `rabbitmq` lub wywołanie `/api/notifications/consume` przy niedostępnym brokerze | Kontrolowany błąd `503 Service Unavailable` | Usługa zwraca `503 Service Unavailable`, zachowuje własną dostępność (`200` na `/health`) i wraca do działania po uruchomieniu brokera. |
| Brak trasy (`404` w bramce) vs brak zasobu (`404` w usłudze) | Wywołanie nieistniejącej ścieżki na `:8080` oraz `GET /api/reports/999999` | Oba przypadki zwracają `404`, ale nagłówek `X-Gateway: lab4` pojawia się tylko przy odpowiedzi z usługi | Brak trasy kończy się w bramce (`404` bez nagłówka usługi), natomiast brak rekordu zwraca `404` z usługi przez bramkę (`X-Gateway: lab4`). |
| Buforowanie w RabbitMQ i duplikat `event_id` | Publikacja zdarzenia przy wyłączonym konsumencie, włączenie konsumenta, ponowne wysłanie tego samego `event_id` | Wiadomość oczekuje w kolejce i jest przetwarzana tylko raz mimo duplikatu | Wiadomość pozostaje bezpiecznie w kolejce, po włączeniu konsumenta jest potwierdzana (`basic_ack`), a duplikat `event_id` jest pomijany bez dublowania stanu. |
| Izolacja portów (`expose`) | Próba połączenia bezpośrednio z hosta na wewnętrzny port mikrousługi lub Redis | Brak dostępu z zewnątrz z pominięciem bramki (`127.0.0.1:8080`) | Porty usług i Redis są widoczne tylko w sieci wewnętrznej Docker Compose (`expose`), a ruch zewnętrzny przechodzi przez `api-gateway`. |

- **Zrzuty ekranu potwierdzające działanie (`docs/img/`):**
  1. **Stan usług w Docker Compose (`docker compose ps`):**
     ![Status uruchomionych kontenerów](docs/img/01_docker_compose_ps.png)
     *Potwierdza uruchomienie usług (`Up`) oraz status `(healthy)` dla komponentów z `healthcheck`.*

  2. **Inspekcja wolumenu `report_data` (`docker volume inspect`):**
     ![Inspekcja wolumenu report_data](docs/img/02_volume_inspect_report_data.png)
     *Potwierdza utworzenie nazwanego wolumenu przechowującego trwałe dane bazy SQLite.*

  3. **Inspekcja kontenera `api-gateway` (`docker inspect lab6-api-gateway`):**
     ![Inspekcja kontenera api-gateway](docs/img/03_inspect_api_gateway.png)
     *Potwierdza aktywny proces kontenera bramy (`State.Status: "running"`).*

  4. **Inspekcja kontenera `eureka` (`docker inspect lab6-eureka`):**
     ![Inspekcja kontenera eureka](docs/img/04_inspect_eureka.png)
     *Potwierdza uruchomienie serwera rejestracji usług oraz jego stan.*

  5. **Inspekcja kontenera `report-service` (`docker inspect lab6-report-service`):**
     ![Inspekcja kontenera report-service](docs/img/05_inspect_report_service.png)
     *Potwierdza uruchomienie aplikacji z argumentami `--host 0.0.0.0 --port 8101`, stan `running` oraz `Health.Status: "healthy"`.*

  6. **Inspekcja kontenera `notification-service` (`docker inspect lab6-notification-service`):**
     ![Inspekcja kontenera notification-service](docs/img/06_inspect_notification_service.png)
     *Potwierdza aktywny proces usługi powiadomień oraz konfigurację kontenera.*

  7. **Inspekcja kontenera `rabbitmq` (`docker inspect lab6-rabbitmq`):**
     ![Inspekcja kontenera rabbitmq](docs/img/07_inspect_rabbitmq.png)
     *Potwierdza uruchomienie brokera wiadomości oraz jego status gotowości.*

  8. **Inspekcja kontenera `redis` (`docker inspect lab6-redis`):**
     ![Inspekcja kontenera redis](docs/img/08_inspect_redis.png)
     *Potwierdza uruchomienie pamięci podręcznej Redis wykorzystywanej przez warstwę `cache-aside`.*

  9. **Widok zarejestrowanych usług w panelu Eureka:**
     ![Widok zarejestrowanych usług w panelu Eureka](docs/img/09_eureka_dashboard.png)
     *Potwierdza rejestrację instancji usług w rejestrze i ich widoczność dla bramki oraz komunikacji międzyusługowej.*

  10. **Konfiguracja / podgląd bramki:**
      ![Konfiguracja aplikacji Gateway](docs/img/10_gateway_application_java.png)
      *Potwierdza konfigurację trasowania i punktów końcowych bramki.*
     
  11. **Test nagłówków zapytania `curl` przez bramkę:**
      ![Test nagłówków zapytania curl przez Gateway](docs/img/11_curl_gateway_header.png)
      *Potwierdza przekazywanie żądań przez bramkę oraz obecność nagłówka `X-Gateway: lab4`.*

  12. **Wymiany (`Exchanges`) w panelu RabbitMQ:**
      ![Wymiany w panelu RabbitMQ](docs/img/12_rabbitmq_exchanges.png)
      *Potwierdza konfigurację wymiennika zdarzeń w brokerze RabbitMQ.*

  13. **Kolejki (`Queues`) w panelu RabbitMQ:**
      ![Kolejki w panelu RabbitMQ](docs/img/13_rabbitmq_queues.png)
      *Potwierdza istnienie i bindowanie kolejek obsługujących zdarzenia powiadomień.*

  14. **Logi usługi `notification-service` (`docker compose logs`):**
      ![Logi usługi notification-service](docs/img/14_logs_notification_service.png)
      *Potwierdza odbieranie i przetwarzanie zdarzeń z kolejki bez błędów krytycznych.*

  15. **Wyniki testów automatycznych (`pytest`):**
      ![Wyniki testów pytest](docs/img/15_pytest_results.png)
      *Potwierdza zaliczenie testów weryfikujących logikę, integrację oraz zachowanie systemu.*

  16. **Inspekcja danych raportu / bazy:**
      ![Inspekcja danych raportu](docs/img/16_inspect_report_data.png)
      *Potwierdza zapis i trwałość rekordów zgłoszeń po wykonaniu operacji na systemie.*

  17. **Diagram architektury systemu:**
  - ![Diagram architektury systemu](docs/img/diagram_01_architektura_systemu.png)

  18. **Diagram przepływu synchronicznego - Cache:**
  - ![Diagram przepływu synchronicznego - Cache](docs/img/diagram_02_przeplyw_synchroniczny_cache.png)

  19. **Diagram przepływu asynchronicznego - RabbitMQ:**
  - ![Diagram przepływu asynchronicznego - RabbitMQ](docs/img/diagram_03_przeplyw_asynchroniczny_rabbitmq.png)

  20. **Diagram granic domenowych DDD:**
  - ![Diagram granic domenowych DDD](docs/img/diagram_04_granice_domenowe_ddd.png)



---

### Wykorzystana dokumentacja techniczna (EK_03) oraz deklaracja AI

- **Wykorzystane źródła dokumentacji technicznej:**
  - **FastAPI (`>=0.115,<1.0`), Pydantic (`>=2.0`) oraz Uvicorn (`>=0.30,<1.0`):** budowa endpointów REST, walidacja danych wejściowych (`422`), obsługa błędów domenowych (`404`, `409`, `502`, `503`), cykl życia aplikacji (*lifespan*) oraz obsługa ruchu w bramce API.
  - **HTTPX (`>=0.27,<1.0`):** synchroniczne i asynchroniczne wywołania HTTP między usługami i bramką z kontrolą limitów czasu (`timeout`) oraz w testach integracyjnych.
  - **SQLAlchemy (`>=2.0,<2.1`):** definicja modeli relacyjnych, zarządzanie sesjami i transakcjami na bazie SQLite.
  - **Redis (`redis>=5,<7`):** implementacja wzorca *cache-aside*, czas wygasania wpisów (`TTL`), usuwanie kluczy (`DEL`) oraz odporność na brak połączenia (`BYPASS`).
  - **Netflix Eureka / `py-eureka-client` (`0.13.3`):** rejestracja instancji, cykliczne odświeżanie (*heartbeat*) oraz odnajdywanie usług po nazwie logicznej.
  - **RabbitMQ / `pika` (`>=1.3,<2.0`):** trwałe wymienniki i kolejki, publikacja oraz odbiór zdarzeń z `auto_ack=False`, jawne potwierdzanie (`basic_ack` / `basic_nack`) i idempotentność po `event_id`.
  - **PyJWT (`>=2.8,<3.0`):** obsługa tokenów JWT w uwierzytelnianiu żądań.
  - **pytest (`>=8,<10`):** uruchamianie testów jednostkowych, komponentowych oraz integracyjnych.
  - **Docker i Docker Compose:** budowanie obrazów (`Dockerfile`, `.dockerignore`), izolacja sieciowa (`expose` vs `ports`), `healthcheck` oraz trwałe wolumeny.

- **Podział prac:**
  - Projekt realizowany indywidualnie — pełny zakres implementacji mikrousług domenowych, integracji z infrastrukturą (Eureka, API Gateway, Redis, RabbitMQ), konfiguracji Docker Compose, testów jednostkowych i integracyjnych oraz dokumentacji wykonał **Autor 1 (`Bartosz Winczowski`, nr albumu: `131534`)**.

- **Informacja o weryfikacji sugestii AI:**
  - Narzędzia AI wykorzystywano pomocniczo do porządkowania treści dokumentacji, struktury diagramów oraz szablonów testów i konfiguracji. Każdy fragment był weryfikowany pod kątem zgodności z rzeczywistym kodem źródłowym, nazwami usług i portami w projekcie oraz testowany lokalnie w `pytest` i środowisku Docker Compose.