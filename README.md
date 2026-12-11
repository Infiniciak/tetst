## IT Report Service - Lab 6

### Autorzy i kompletność systemu z LAB1–LAB6

- Autorzy i indywidualny wkład każdej osoby w parze (wskazanie co najmniej dwóch różnych mikrousług zaimplementowanych przez każdą osobę w projekcie semestralnym):
Bartosz Winczowski — zaprojektowanie, implementacja, integracja i konteneryzacja systemu mikrousług (report-service, notification-service, api-gateway, eureka-server) z infrastrukturą (redis, rabbitmq), wolumenem trwałym (report_data) oraz testami jednostkowymi i integracyjnymi (pytest).
- Zestaw skonteneryzowanych komponentów własnego projektu:
- **`report-service` (`docker/Dockerfile.report`, port `8101`):** przechowuje i modyfikuje dane zgłoszeń IT w bazie SQLite oraz wpisy w pamięci cache Redis; odpowiada za operacje na encjach raportowych i publikuje zdarzenia `report.*` do RabbitMQ (stanu nie aktualizuje z kolejki).
- **`notification-service` (`docker/Dockerfile.notification`, port `8102`):** odbiera i przetwarza zdarzenia z `RabbitMQ`, udostępnia powiadomienia, rejestruje się w `Eureka Server` i współpracuje z `report-service`.
- **`eureka` (`./eureka-server/Dockerfile`, port `8761`):** utrzymuje rejestr aktywnych instancji usług na porcie `8761` i posiada weryfikację stanu (`healthcheck`).
- **`redis` (`redis:7-alpine`, port `6379`):** działa jako pamięć podręczna na porcie `6379` z kontrolą gotowości przez `redis-cli ping`.
- **`rabbitmq` (`rabbitmq:3.13-management-alpine`, port `5672` / `15672`):** zapewnia asynchroniczną wymianę zdarzeń na porcie `5672` wraz z panelem zarządzania na porcie `15672` oraz kontrolą gotowości (`rabbitmq-diagnostics -q ping`).
- **`api-gateway` (`docker/Dockerfile.gateway`, port `8080`):** nasłuchuje na porcie `8080` i kieruje ruch do usług odkrytych w rejestrze z użyciem `GATEWAY_EUREKA_URL`.

### Dodane pliki `Dockerfile`, `.dockerignore` oraz `compose.yaml`

- **`compose.yaml`:** plik orkiestracji w Docker Compose, który definiuje usługi (`eureka`, `redis`, `rabbitmq`, `report-service`, `notification-service`, `api-gateway`), ich porty (`ports` i `expose`), zmienne środowiskowe, `healthcheck`, zależności startowe (`depends_on` z warunkami `service_healthy` oraz `service_started`) oraz wolumeny `report_data` i `notification_data` zamontowane w `/data` dla bazy SQLite (`/data/app.db`, `/data/notifications.db`).
- **`docker/Dockerfile.report`:** buduje obraz `report-service` na bazie obrazu Pythona, instaluje zależności z `requirements.txt`, kopiuje kod aplikacji, tworzy katalog `/data` z uprawnieniami dla nieuprzywilejowanego użytkownika `appuser` i uruchamia serwer `uvicorn` na porcie `8101`.
- **`docker/Dockerfile.notification`:** buduje obraz `notification-service` na bazie obrazu Pythona, instaluje zależności z `requirements.txt`, kopiuje kod aplikacji, tworzy katalog `/data` z uprawnieniami dla `appuser` i uruchamia serwer `uvicorn` na porcie `8102`.
- **`docker/Dockerfile.gateway`:** buduje obraz bramy `api-gateway` nasłuchującej na porcie `8080` i integrującej ruch z Eureka Server.
- **`./eureka-server/Dockerfile`:** buduje obraz serwera rejestracji usług `lab6-eureka` udostępniającego panel i API na porcie `8761`.
- **`.dockerignore`:** ogranicza kontekst przesyłany do Dockera podczas budowania obrazów, wykluczając katalogi wirtualnych środowisk, pliki tymczasowe i cache, katalog `.git/` oraz lokalne artefakty czy pliki baz danych, co przyspiesza budowanie i zapobiega przenoszeniu zbędnych plików do obrazów.

### Architektura kontenerowa, sieć i wolumeny

| Usługa w `compose.yaml` | Obraz / `Dockerfile` | Port wewnętrzny (`expose`) | Port opublikowany na hoście (`ports`) | Zmienne środowiskowe i zależności (`depends_on` / `volumes`) |
|---|---|---|---|---|
| `eureka` | `./eureka-server` | `8761` | `127.0.0.1:8761:8761` | `healthcheck` |
| `redis` | `redis:7-alpine` | `6379` | Brak (sieć wewnętrzna) | `healthcheck` (`redis-cli ping`) |
| `rabbitmq` | `rabbitmq:3.13-management-alpine` | `5672` | `127.0.0.1:15672:15672` | `RABBITMQ_DEFAULT_USER`, `RABBITMQ_DEFAULT_PASS`, `healthcheck` (`rabbitmq-diagnostics -q ping`) |
| `report-service` | `docker/Dockerfile.report` | `8101` | Brak (sieć wewnętrzna) | Wolumen `report_data` (baza SQLite), adresy `redis`, `eureka`, `rabbitmq`, `depends_on` (`service_healthy`) |
| `notification-service` | `docker/Dockerfile.notification` | `8102` | Brak (sieć wewnętrzna) | Wolumen `notification_data` (baza SQLite), Adresy `eureka`, `rabbitmq`, `report-service`, `depends_on` (`service_healthy`) |
| `api-gateway` | `docker/Dockerfile.gateway` | `8080` | `127.0.0.1:8080:8080` | `SERVER_ADDRESS=0.0.0.0`, `GATEWAY_EUREKA_URL=http://eureka:8761/eureka/` |

#### Nasłuchiwanie na `0.0.0.0` oraz ukrycie portów wewnętrznych (`expose` zamiast `ports`)

- **Dlaczego `0.0.0.0`:** adres `0.0.0.0` oznacza nasłuchiwanie na wszystkich interfejsach sieciowych kontenera. Gdyby aplikacja wewnątrz kontenera nasłuchiwała na `127.0.0.1`, przyjmowałaby połączenia wyłącznie z wnętrza tego samego kontenera — inne kontenery w sieci Docker nie mogłyby się z nią połączyć.
- **Porty ukryte przed bezpośrednim dostępem z hosta (`expose`):**
  - `8101` (`report-service`) — dostępny tylko wewnątrz sieci Docker (dla `api-gateway`, `notification-service` oraz lokalnego `healthcheck`).
  - `8102` (`notification-service`) — dostępny wyłącznie wewnątrz sieci Docker Compose dla innych usług i bramki.
  - `6379` (`redis`) — dostępny wyłącznie dla kontenerów w sieci Docker Compose.
  - `5672` (`rabbitmq`) — służy do komunikacji między usługami w sieci wewnętrznej, podczas gdy na hoście opublikowano jedynie port panelu zarządzania `15672` (obok `8761` dla `eureka` i `8080` dla `api-gateway`).
- **Korzyść z takiego rozdziału:** wewnętrzne mikrousługi oraz infrastruktura danych nie są wystawiane bezpośrednio na portach hosta, co ogranicza powierzchnię ataku i zmniejsza ryzyko konfliktów portów na maszynie lokalnej.

#### Trwałość bazy SQLite poza cyklem życia kontenera (nazwany wolumen Docker)

- W `compose.yaml` zdefiniowano nazwany wolumen `report_data` (oraz `notification_data`) i zamontowano go w `report-service` pod ścieżką `/data`, wskazując bazę przez `DATABASE_URL=sqlite:////data/app.db`.
- W `docker/Dockerfile.report` katalog `/data` jest tworzony i przekazywany na własność nieuprzywilejowanemu użytkownikowi `appuser`, co zapobiega błędom braku uprawnień do zapisu pliku bazy SQLite.
- Plik `/data/app.db` istnieje niezależnie od samego kontenera — dane utrzymują się przy zatrzymaniu, przebudowaniu lub odtworzeniu kontenera (`docker compose down` i `docker compose up -d`), a usuwane są dopiero po jawnym usunięciu wolumenów (`docker compose down -v`).

#### Diagram pełnej architektury skonteneryzowanego systemu (LAB1–LAB6)

```text
Host (127.0.0.1)
  ├── :8080  ──> api-gateway
  ├── :8761  ──> eureka
  └── :15672 ──> rabbitmq

Sieć Docker Compose:
  api-gateway ──> eureka (odkrywanie usług)
  api-gateway ──> report-service (:8101), notification-service (:8102)
  report-service ──> rabbitmq (:5672, zdarzenia report.*)
  notification-service <── rabbitmq (:5672, konsumcja zdarzeń)
  report-service ──> redis (:6379), wolumen report_data (/data/app.db)
  notification-service ──> wolumen notification_data (/data/notifications.db)
```

### Uwierzytelnianie, role i granice odpowiedzialności

### Uwierzytelnianie, role i granice odpowiedzialności

- **Uwierzytelnianie:** `JWT` (`Authorization: Bearer ...`) dla użytkowników oraz `X-API-Key` dla integracji; obie ścieżki mapowane są do jednego obiektu `Principal` bez ufania nagłówkom ról przesyłanym przez klienta.
- **Role i izolacja działów:** `reporter` tworzy zgłoszenia w swoim dziale, `tech` przejmuje i zamyka zgłoszenia swojego działu, natomiast `admin` widzi wszystkie działy, cofa `during -> unsolved` oraz usuwa rekordy.
- **`report-service`:** pilnuje deduplikacji aktywnych zgłoszeń po `(department_id, report_type, canonical_text)`, przypisania `assigned_to` przy przejściu w `during`, blokady przejęcia cudzego `during` (`409`), stanu końcowego `solved` (`409`) oraz obsługi komentarzy (`report_comments`).
- **`notification-service`:** nie powiela `ALLOWED_TRANSITIONS` z `report-service`; waliduje kopertę zdarzenia (`event_id`, `occurred_at`, `previous_status`), wylicza `priority` (`high` / `normal` / `low`), deduplikuje po `event_id` i zapisuje `acknowledged_by` / `acknowledged_at` przy pierwszym odczycie.

### Instrukcja zbudowania, uruchomienia i zatrzymania systemu

```powershell
# Start całego stosu
docker compose up --build -d

# Status i logi
docker compose ps
docker compose logs -f api-gateway report-service notification-service

# Testy jednostkowe 
.\.venv\Scripts\python.exe -m pytest --ignore=tests/test_containerized_system.py --ignore=tests/test_gateway_integration.py -q

# Testy integracyjne
.\.venv\Scripts\python.exe -m pytest tests/test_gateway_integration.py tests/test_containerized_system.py -v -s

# Zatrzymanie z zachowaniem danych / z wyczyszczeniem wolumenów
docker compose down
docker compose down -v
```

### Wyniki weryfikacji i eksperymentów kontenerowych

| Scenariusz weryfikacyjny | Wykonane działanie | Oczekiwany rezultat | Rzeczywisty wynik i obserwacja | Wniosek techniczny |
| :--- | :--- | :--- | :--- | :--- |
| **Start całego środowiska z `compose.yaml`** | `docker compose up --build -d`, `docker compose ps`, panel Eureki | Kontenery zdrowe, usługi `UP` pod nazwami kontenerowymi | `eureka`, `redis`, `rabbitmq`, `report-service`, `notification-service` i `api-gateway` wstały i zarejestrowały się | `depends_on` z `service_healthy` porządkuje start, ale gotowość aplikacji trwa dłużej niż start procesu |
| **Izolacja sieciowa portów** | Próba połączenia z hosta na `127.0.0.1:8101`, `8102`, `6379`, `5672` | Odrzucenie z hosta, ruch klientów tylko przez `:8080` | Porty z `expose` niedostępne z hosta; ruch między kontenerami działa po DNS | Mniejsza powierzchnia ekspozycji i brak kolizji portów na hoście |
| **Pełny przepływ synchroniczny i cache (LAB1–LAB4)** | Zapis i odczyt przez bramkę (`X-Gateway: lab4`, `X-Cache: MISS/HIT`, wywołanie usługa–usługa z LAB3) | Poprawne odpowiedzi HTTP i działanie cache w kontenerze Redis | Żądania przechodzą przez `api-gateway` (`X-Gateway: lab4`), wywołania między usługami działają po nazwach DNS w sieci Compose, a kolejne odczyty zwracają `X-Cache: MISS` przy pierwszym zapytaniu i `X-Cache: HIT` przy kolejnych z Redis (`redis:6379`) | Komunikacja po nazwach usług w sieci Compose oraz wpięcie kontenerowego Redisa skracają czas powtarzanych odczytów bez wystawiania Redisa na hosta |
| **Pełny przepływ asynchroniczny** | Publikacja zdarzenia przez bramkę i odbieranie zdarzenia przez `notification-service` z RabbitMQ | Zdarzenie przetworzone z ręcznym potwierdzeniem (`basic_ack`), powiadomienie widoczne w `/api/notifications` | Zdarzenie opublikowane przez `report-service` trafia do RabbitMQ i jest odbierane przez `notification-service` (`auto_ack=False`, `basic_ack`), a rekord powiadomienia pojawia się w odpowiedzi `GET /api/notifications` | Asynchroniczna wymiana zdarzeń przez RabbitMQ rozsprzęga `report-service` i `notification-service`, a walidacja schematu wejściowego chroni konsumenta przed błędnymi danymi |
| **Trwałość SQLite po odtworzeniu kontenera** | Utworzenie zgłoszenia, `docker compose up -d --force-recreate report-service`, odczyt przez bramkę | Rekord nadal dostępny po podmianie kontenera | Zgłoszenie zostało w `/data/app.db` na wolumenie `report_data` | Nazwany wolumen oddziela dane od kontenera; czyści je dopiero `docker compose down -v` |
| **Czas gotowości zależności** | Start stosu od zera i obserwacja logów `api-gateway` oraz usług | Brak trwałych błędów po dojściu zależności do `healthy` | Pierwsze wywołania przed odświeżeniem rejestru Eureki potrafią chwilowo zwrócić `503` | `service_healthy` nie usuwa opóźnienia rejestracji i cache w Eurece |
| **Restart pojedynczego kontenera usługi** | `docker compose restart <usluga>` i obserwacja logów oraz powrotu komunikacji przez bramkę | Kontener uruchamia się ponownie, odnawia rejestrację i przywraca obsługę tras | Po `docker compose restart` wybranej usługi kontener wraca do stanu zdrowego, logi potwierdzają ponowne połączenie z `eureka`, `redis` i `rabbitmq`, a wywołania przez `api-gateway` wznawiają działanie | Usługi są odporne na restart pojedynczej instancji dzięki automatycznej rejestracji w Eurece, ponownym połączeniom do brokera/cache i trwałemu wolumenowi |

### Wykorzystana dokumentacja techniczna (EK_03) i użycie AI

| Źródło oficjalnej dokumentacji i wersja | Rozwiązywany problem | Zastosowana dyrektywa w `Dockerfile` / `compose.yaml` | Sposób weryfikacji działania |
|---|---|---|---|
| Docker Docs — Compose Specification / Control startup order (depends_on & healthcheck) | Wyścig usług przy starcie i próby łączenia z niegotowym brokerem, cache lub rejestrem usług. | `healthcheck` (`redis-cli ping`, `rabbitmq-diagnostics -q ping`) oraz `depends_on` z warunkiem `service_healthy` w `compose.yaml`. | `docker compose up --build -d`, podgląd statusów `healthy` w `docker compose ps` oraz sprawdzenie logów (`docker compose logs`). |
| Docker Docs — Dockerfile reference (USER, RUN, volumes) | Brak uprawnień zapisu do bazy SQLite (`/data/app.db`) przy uruchamianiu procesu na użytkowniku nieuprzywilejowanym (`appuser`) oraz utrata danych po odtworzeniu kontenera. | `RUN mkdir -p /data && chown -R appuser:appuser /app /data` oraz `USER appuser` w `Dockerfile` + wolumen `report_data:/data w compose.yaml`. | Zapis rekordu przez bramkę, wykonanie `docker compose down` i ponowne `docker compose up -d`, następnie odczyt danych oraz testy `pytest`. |

#### Zakres wykorzystania narzędzi AI oraz sposób samodzielnej weryfikacji konfiguracji

- **Zakres wykorzystania AI:** AI wspierało redagowanie i porządkowanie treści sprawozdania na podstawie przygotowanej konfiguracji projektu `LAB6`.
- **Samodzielna weryfikacja konfiguracji:** wszystkie zmiany zostały sprawdzone na środowisku lokalnym — zweryfikowano pliki `compose.yaml`, `Dockerfile` oraz `.dockerignore`, usunięto konflikt portu `8080` z kontenerem `adminer`, poprawiono uprawnienia katalogu `/data` dla `appuser`, sprawdzono statusy kontenerów (`docker compose ps`), logi (`docker compose logs`), panel Eureki (`127.0.0.1:8761`), trwałość bazy SQLite po `docker compose down` / `up -d` oraz uruchomiono testy `pytest`.

---

### Podsumowanie architektury projektu semestralnego (LAB1–LAB6)

#### Rozliczenie wymaganych mikrousług i komponentów

- **`report-service`:**
  - *Obiekty domenowe:* `Report` (zgłoszenie, status przetwarzania, metadane, powiązanie z działem oraz komentarze).
  - *Właściciel danych:* `report-service` (baza SQLite `/data/app.db` na wolumenie `report_data` oraz pamięć cache odczytów w `redis`).
- **`notification-service`:**
  - *Obiekty domenowe:* powiadomienia oraz schematy zdarzeń wejściowych (`NotificationEventIn` / rekordy powiadomień).
  - *Właściciel danych:* `notification-service` (baza SQLite `/data/notifications.db` na wolumenie `notification_data`).
- **`api-gateway`:** punkt wejścia i routing ruchu HTTP (`:8080`), przekazywanie nagłówków kontekstowych (np. `X-Gateway`) oraz kierowanie zapytań do instancji odnalezionych w `eureka` (*właściciel konfiguracji routingu:* `api-gateway`).
- **`eureka`, `redis` oraz `rabbitmq`:** komponenty infrastruktury obsługujące rejestr instancji usług (`:8761`), pamięć cache (`:6379`) oraz asynchroniczną wymianę zdarzeń i choreografię sagi (`:5672`, panel `:15672`).

#### Zapewnienie wysokiej spójności (*cohesion*) i luźnego sprzężenia (*coupling*)

- **Wysoka spójność (*cohesion*):** usługi skupiają się na jednym obszarze domenowym i powiązanych z nim regułach (`report-service` na cyklu życia zgłoszeń, a `notification-service` na odbiorze zdarzeń i obsłudze powiadomień).
- **Luźne sprzężenie (*coupling*):** komponenty komunikują się przez nazwy DNS w sieci Docker Compose, kontrakty HTTP oraz zdarzenia w `rabbitmq` bez stałych adresów IP i bez bezpośredniego dostępu do cudzej bazy danych lub pliku SQLite.
- **Unikanie antywzorca monolitu rozproszonego:** usługi można budować, restartować i rozwijać niezależnie, a wieloetapowe procesy opierają się na zdarzeniach i niezależnych krokach zamiast wymuszać jednoczesne wdrażanie wszystkich usług.
- **Unikanie nadmiernego współdzielenia modeli (*DRY*):** każda usługa utrzymuje własne modele domenowe i struktury danych, wymieniając uzgodnione kontrakty żądań/odpowiedzi lub zdarzeń. Wspólna biblioteka modeli łącząca wewnętrzne encje kilku usług zwiększa sprzężenie i utrudnia niezależne zmiany.

#### Komunikacja synchroniczna vs asynchroniczna

- **Komunikacja synchroniczna (`API Gateway` + `Eureka`):** klient wysyła żądanie do `api-gateway`, bramka sprawdza w `eureka` adres usługi i od razu przekazuje ruch dalej. Stosowana tam, gdzie wymagana jest natychmiastowa odpowiedź; jej ograniczeniem jest konieczność pełnej dostępności usługi docelowej w momencie zapytania.
- **Komunikacja asynchroniczna (`RabbitMQ` + `Saga` — choreografia):** producent (`report-service`) publikuje zdarzenie do `rabbitmq` i nie blokuje się na pełnym przetworzeniu dalszych kroków. W choreografii nie ma centralnego koordynatora — konsumenci (`notification-service`) reagują na zdarzenia i aktualizują swój stan, co wymaga dbania o idempotentność oraz poprawną obsługę potwierdzeń (`basic_ack` / `basic_nack`).

#### Ewolucja API, wzorzec *Strangler Fig*, CI/CD oraz migracja na `Kubernetes`

- **Ewolucja i wersjonowanie API:** nowe pola dodawane są jako opcjonalne, aby zachować kompatybilność wsteczną. W przypadku zmian łamiących kontrakt wystawiana jest nowa ścieżka na bramce, a stara wersja jest wygaszana stopniowo.
- **Wzorzec *Strangler Fig* za bramką:** system można migrować przyrostowo — nowe funkcjonalności wdrażane są obok istniejących, a `api-gateway` przekierowuje na nie wybrany ruch. Po przejściu testów na nową usługę kierowany jest cały ruch, a starszy kod jest usuwany.
- **Potok CI/CD:** w etapie *CI* uruchamiane są testy jednostkowe, budowane są obrazy Dockera oraz wykonywane testy integracyjne `pytest` na uruchomionych kontenerach. W etapie *CD* gotowe obrazy trafiają do rejestru i wdrażane są na środowisko docelowe (z automatycznym wycofaniem w przypadku błędu startu).
- **Wdrożenie na `Kubernetes`:** usługi z `compose.yaml` odwzorowywane są na zasoby `Deployment` (lub `StatefulSet` dla komponentów stanowych), nazwy w sieci na `Service`, a ruch zewnętrzny do bramki na `Ingress`. Kontrole `healthcheck` przekładają się na `livenessProbe` i `readinessProbe`, konfiguracja i sekrety na `ConfigMap` / `Secret`, natomiast wolumeny `report_data` i `notification_data` na `PersistentVolumeClaim` montowane pod `/data`.