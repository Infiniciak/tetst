## Etap LAB6 — konteneryzacja systemu mikrousługowego (Docker / Docker Compose)

### Autorzy i kompletność systemu z LAB1–LAB6

- Autorzy i indywidualny wkład każdej osoby w parze (wskazanie co najmniej dwóch różnych mikrousług zaimplementowanych przez każdą osobę w projekcie semestralnym):
Bartosz Winczowski — zaprojektowanie, implementacja, integracja i konteneryzacja systemu mikrousług (report-service, notification-service, api-gateway, eureka-server) z infrastrukturą (redis, rabbitmq), wolumenem trwałym (report_data) oraz testami jednostkowymi i integracyjnymi (pytest).
- Zestaw skonteneryzowanych komponentów własnego projektu:
Usługa 1 — `report-service`: przechowuje i modyfikuje dane zgłoszeń IT w SQLite oraz wpisów w pamięci cache Redis
        -  odpowiada za operacje na encjach raportowych i aktualizację stanu po zdarzeniach z RabbitMQ.

Usługa 2 — `notification-service` — odbiera i przetwarza zdarzenia z RabbitMQ, udostępnia powiadomienia , rejestruje się w Eureka Server i współpracuje z `REPORT-SERVICE`.

`eureka` — utrzymuje rejestr aktywnych instancji usług na porcie `8761` i posiada weryfikację stanu (`healthcheck`).
`redis` — działa jako pamięć podręczna na porcie `6379` z kontrolą gotowości przez `redis-cli ping`.
`rabbitmq` - zapewnia asynchroniczną wymianę zdarzeń na porcie `5672` wraz z panelem zarządzania z portem `15672` oraz `healthcheck` (`rabbitmq-diagnostics -q ping`).
`api-gateway` — nasłuchuje na porcie `8080` i kieruje ruch do usług odkrytych w rejestrze z użyciem `GATEWAY_EUREKA_URL`
- Dodane pliki `Dockerfile`, `.dockerignore` oraz `compose.yaml`:
compose.yaml — plik orkiestracji w Docker Compose, który definiuje usługi (`eureka`, `redis`, `rabbitmq`, `report-service`, `notification-service`, `api-gateway`), ich porty (`ports` i `expose`), zmienne środowiskowe, `healthcheck`, zależności startowe (`depends_on` z warunkami `service_healthy` oraz `service_started`) oraz wolumen `report_data` zamontowany w `/data` dla bazy SQLite (`/data/app.db`).

Pliki Dockerfile:

docker/Dockerfile.report — buduje obraz `report-service` na bazie obrazu Pythona, instaluje zależności z `requirements.txt`, kopiuje kod aplikacji, tworzy katalog `/data` z uprawnieniami dla nieuprzywilejowanego użytkownika `appuser` i uruchamia serwer `uvicorn` na porcie `8101`.

docker/Dockerfile.notification — buduje obraz `notification-service` na bazie obrazu Pythona, instaluje zależności z `requirements.txt`, kopiuje kod aplikacji, tworzy katalog `/data` z uprawnieniami dla `appuser` i uruchamia serwer `uvicorn` na porcie `8102`.

docker/Dockerfile.gateway — buduje obraz bramy `api-gateway` nasłuchującej na porcie `8080` i integrującej ruch z Eureka Server.

./eureka-server/Dockerfile — buduje obraz serwera rejestracji usług `lab6-eureka` udostępniającego panel i API na porcie `8761`.

.dockerignore — ogranicza kontekst przesyłany do Dockera podczas budowania obrazów, wykluczając katalogi wirtualnych środowisk, pliki tymczasowe i cache, katalog `.git/` oraz lokalne artefakty czy pliki baz danych, co przyspiesza budowanie i zapobiega przenoszeniu zbędnych plików do obrazów.

### Architektura kontenerowa, sieć i wolumeny

| Usługa w `compose.yaml` | Obraz / `Dockerfile` | Port wewnętrzny (`expose`) | Port opublikowany na hoście (`ports`) | Zmienne środowiskowe i zależności (`depends_on` / `volumes`) |
|---|---|---|---|---|
| `eureka` | `./eureka-server` | `8761` | `127.0.0.1:8761:8761` | `healthcheck` |
| `redis` | `redis:7-alpine` | `6379` | Brak (sieć wewnętrzna) | `healthcheck` (`redis-cli ping`) |
| `rabbitmq` | `rabbitmq:3.13-management-alpine` | `5672` | `127.0.0.1:15672:15672` | `RABBITMQ_DEFAULT_USER`, `RABBITMQ_DEFAULT_PASS`, `healthcheck` (`rabbitmq-diagnostics -q ping`) |
| `report-service` | `docker/Dockerfile.report` | `8101` | Brak (sieć wewnętrzna) | Wolumen `report_data` (baza SQLite), adresy `redis`, `eureka`, `rabbitmq`, `depends_on` (`service_healthy`) |
| `notification-service` | `docker/Dockerfile.notification` | `8102` | Brak (sieć wewnętrzna) | Adresy `eureka`, `rabbitmq`, `report-service`, `depends_on` (`service_healthy`) |
| `api-gateway` | `docker/Dockerfile.gateway` | `8080` | `127.0.0.1:8080:8080` | `SERVER_ADDRESS=0.0.0.0`, `GATEWAY_EUREKA_URL=http://eureka:8761/eureka/` |

- Wyjaśnienie różnicy między adresem `127.0.0.1` na hoście a nazwami DNS usług w sieci Docker Compose (`eureka`, `redis`, `rabbitmq`, nazwy usług w `INSTANCE_HOST`):
- 127.0.0.1 na hoście: odnosi się do lokalnej pętli zwrotnej komputera hosta, na którym uruchamia się polecenia `docker compose` i testy `pytest`. Przez `127.0.0.1` można się łączyć tylko z portami opublikowanymi przez Docker na hoście w sekcji `ports`. Wpisanie `127.0.0.1` wewnątrz kontenera wskazuje właśnie na ten sam kontener, a nie na inne usługi.
- nazwy usług (`eureka`, `redis`, `rabbitmq`, `report-service`, `notification-service`, `INSTANCE_HOST`): wewnątrz sieci utworzonej przez Docker Compose wbudowany DNS rozwiązuje nazwy usług na adresy IP odpowiednich kontenerów, dzięki czemu komunikacja między usługami nie zależy od twardo wpisanych adresów IP.
- Dlaczego procesy wewnątrz kontenerów muszą nasłuchiwać na `0.0.0.0`, a które porty zostały ukryte przed bezpośrednim dostępem z hosta (`expose` zamiast `ports`)?
Adres `0.0.0.0` oznacza nasłuchiwanie na wszystkich interfejsach sieciowych kontenera. Gdyby aplikacja wewnątrz kontenera nasłuchiwała na `127.0.0.1`, przyjmowałaby połączenia tylko z wnętrza tego samego kontenera — inne kontenery w sieci nie mogłyby się połączyć. 

Porty ukryte przed dostępem z hosta (`expose`):

`8101` (`report-service`) — dostępny tylko wewnątrz sieci Docker (dla `api-gateway`, `notification-service` oraz lokalnego `healthcheck`).

`8102` (`notification-service`) — dostępny wyłącznie wewnątrz sieci Docker Compose dla innych usług i bramki.

`6379` (`redis`) — dostępny wyłącznie dla kontenerów w sieci Docker Compose.

`5672` (`rabbitmq`) — służy do komunikacji między usługami w sieci wewnętrznej, gdy na hoście opublikowano jedynie port panelu zarządzania `15672` (obok `8761` dla `eureka` i `8080` dla `api-gateway`).

Korzyść z takiego rozdziału: wewnętrzne mikrousługi oraz infrastruktura danych nie są wystawiane bezpośrednio na portach, co ogranicza powierzchnię ataku i zmniejsza ryzyko konfliktów portów na maszynie hosta.
- Sposób zapewnienia trwałości bazy SQLite z LAB2 poza cyklem życia kontenera (nazwany wolumen Docker):
W `compose.yaml` zdefiniowano nazwany wolumen `report_data` i zamontowano go w `report-service` pod ścieżką `/data`, wskazując bazę przez `DATABASE_URL=sqlite:////data/app.db`.

W `docker/Dockerfile.report` katalog `/data` jest tworzony i przekazywany na własność nieuprzywilejowanemu użytkownikowi `appuser`, co rozwiązuje błąd braku uprawnień do zapisu pliku bazy SQLite.

Plik `/data/app.db` istnieje niezależnie od samego kontenera, dane utrzymują się przy zatrzymaniu, przebudowaniu lub odtworzeniu kontenera (`docker compose down` i `docker compose up -d`), a usuwane są dopiero po poleceniu `docker compose down -v`.
- Diagram pełnej architektury skonteneryzowanego systemu (LAB1–LAB6):

Host (127.0.0.1)
  ├── :8080  ──> api-gateway
  ├── :8761  ──> eureka
  └── :15672 ──> rabbitmq 

Sieć Docker Compose:
  api-gateway ──> eureka (odkrywanie usług)
  api-gateway ──> report-service (:8101), notification-service (:8102)
  report-service ──> rabbbitmq (:5672, zdarzenia report.*)
  notification-service <── rabbitmq (:5672, konsumcja zdarzeń)
  report-service ──> redis (:6379), wolumen report_data (/data/app.db)

### Instrukcja zbudowania, uruchomienia i zatrzymania systemu

- Polecenie zbudowania i uruchomienia całego systemu jedną komendą (`docker compose up --build -d`):
- Polecenie sprawdzenia statusu i zdrowia kontenerów (`docker compose ps`, `docker compose logs -f api-gateway report-service notification-service`):
- Polecenia uruchomienia testów jednostkowych oraz testów integracyjnych systemu uruchomionego w kontenerach (`.\.venv\Scripts\python.exe -m pytest --ignore=tests/test_containerized_system.py -q`, `.\.venv\Scripts\python.exe -m pytest tests/test_containerized_system.py -v -s`):
- Polecenia zatrzymania systemu z zachowaniem danych (`docker compose down`) oraz z pełnym wyczyszczeniem wolumenów (`docker compose down -v`):

### Wyniki weryfikacji i eksperymentów kontenerowych

| Scenariusz weryfikacyjny | Wykonane działanie | Oczekiwany rezultat | Rzeczywisty wynik i obserwacja | Wniosek techniczny |
|---|---|---|---|---|
| Start całego środowiska z `compose.yaml` | `docker compose up --build -d` i sprawdzenie `docker compose ps` oraz panelu Eureki | Wszystkie kontenery działają, usługi mają status `UP` pod nazwami kontenerowymi | Kontenery eureka, redis, rabbitmq, report-service, notification-service i api-gateway uruchomiły się zgodnie z healthcheck i depends_on; w panelu Eureki zarejestrowano usługi pod nazwami sieciowymi; po usunięciu kolizji na 8080 bramka odpowiada na hoście `http://127.0.0.1:8080`. | Prawidłowa kolejność startu z warunkami service_healthy i brak konfliktu portów na hoście zapewniają gotowość zależności przed przyjęciem ruchu przez bramkę i testy. |
| Izolacja sieciowa usług za bramką | Próba wywołania usługi przez `:8080/api/...` oraz próba bezpośredniego połączenia z nieopublikowanym portem usługi z hosta | Dostęp przez bramkę działa (`200`), port wewnętrzny usługi jest niedostępny z hosta | Żądania kierowane przez 127.0.0.1:8080/api/... zwracają poprawne kody HTTP, natomiast bezpośrednie próby połączenia z hosta na 8101, 8102 czy 6379 są odrzucane. | Użycie expose zamiast ports dla usług wewnętrznych i danych izoluje je w sieci Docker Compose oraz ogranicza liczbę portów wystawionych na maszynie gospodarza. |
| Pełny przepływ synchroniczny i cache (LAB1–LAB4) | Zapis i odczyt przez bramkę (`X6-Gateway: lab4`, `X-Cache: MISS/HIT`, wywołanie usługa–usługa z LAB3) | Poprawne odpowiedzi HTTP i działanie cache w kontenerze Redis | Żądania przechodzą przez api-gateway (X-Gateway: lab4), wywołania między usługami działają po nazwach DNS w sieci Compose, a kolejne odczyty zwracają X-Cache: MISS przy pierwszym zapytaniu i X-Cache: HIT przy kolejnych z Redis (redis:6379). | Komunikacja po nazwach usług w sieci Compose oraz wpięcie kontenerowego Redisa skracają czas powtarzanych odczytów bez wystawiania Redisa na hosta. |
| Pełny przepływ asynchroniczny | Publikacja zdarzenia przez bramkę i odbieranie zdarzenia przez `notification-service` z RabbitMQ | Zdarzenie przetworzone z ręcznym potwierdzeniem (`basic_ack`), powiadomienie widoczne w `/api/notifications` | Zdarzenie opublikowane przez `report-service` trafia do RabbitMQ i jest odbierane przez `notification-service` (`auto_ack=False`, `basic_ack`), a rekord powiadomienia pojawia się w odpowiedzi `GET /api/notifications`. | Asynchroniczna wymiana zdarzeń przez RabbitMQ rozsprzęga `report-service` i `notification-service`, a walidacja schematu wejściowego chroni konsumenta przed błędnymi danymi. |
| Trwałość danych na wolumenie po odtworzeniu kontenera | Zapis danych, wykonanie `docker compose down` i ponowne `docker compose up -d`, odczyt danych przez bramkę | Rekord zapisany w SQLite na nazwanym wolumenie przetrwał usunięcie i odtworzenie kontenera | Po zapisie rekordu, wykonaniu `docker compose down` i ponownym `docker compose up -d`, zapytanie przez bramkę zwraca ten sam rekord z bazy /data/app.db na wolumenie report_data. | Nazwany wolumen Docker oraz poprawne uprawnienia katalogu /data dla appuser chronią bazę SQLite przed utratą danych przy odtwarzaniu kontenerów. |
| Restart pojedynczego kontenera usługi | `docker compose restart <usluga>` i obserwacja logów oraz powrotu komunikacji przez bramkę | Kontener uruchamia się ponownie, odnawia rejestrację i przywraca obsługę tras | Po `docker compose restart` wybranej usługi kontener wraca do stanu zdrowego, logi potwierdzają ponowne połączenie z eureka, redis i rabbitmq, a wywołania przez api-gateway wznawiają działanie. | Usługi są odporne na restart pojedynczej instancji dzięki automatycznej rejestracji w Eurece, ponownym połączeniom do brokera/cache i trwałemu wolumenowi. |

### Wykorzystana dokumentacja techniczna (EK_03) i użycie AI

| Źródło oficjalnej dokumentacji i wersja | Rozwiązywany problem | Zastosowana dyrektywa w `Dockerfile` / `compose.yaml` | Sposób weryfikacji działania |
|---|---|---|---|
| Docker Docs — Compose Specification / Control startup order (depends_on & healthcheck) | Wyścig usług przy starcie i próby łączenia z niegotowym brokerem, cache lub rejestrem usług. | `healthcheck` (`redis-cli ping`, `rabbitmq-diagnostics -q ping`) oraz `depends_on` z warunkiem `service_healthy` w `compose.yaml`. | `docker compose up --build -d`, podgląd statusów `healthy` w `docker compose ps` oraz sprawdzenie logów (`docker compose logs`). |
| Docker Docs — Dockerfile reference (USER, RUN, volumes) | Brak uprawnień zapisu do bazy SQLite (`/data/app.db`) przy uruchamianiu procesu na użytkowniku nieuprzywilejowanym (`appuser`) oraz utrata danych po odtworzeniu kontenera. | `RUN mkdir -p /data && chown -R appuser:appuser /app /data` oraz `USER appuser` w `Dockerfile` + wolumen `report_data:/data w compose.yaml`. | Zapis rekordu przez bramkę, wykonanie `docker compose down` i ponowne `docker compose up -d`, następnie odczyt danych oraz testy `pytest`. |

- Zakres wykorzystania narzędzi AI oraz sposób samodzielnej weryfikacji konfiguracji (albo „nie korzystano”):
* Zakres wykorzystania AI: AI wspierał redagowanie i porządkowanie treści sprawozdania na podstawie przygotowanej konfiguracji projektu `LAB6`.

Samodzielna weryfikacja konfiguracji: wszystkie zmiany zostały sprawdzone na środowisku lokalnym — zweryfikowano pliki `compose.yaml`, `Dockerfile` oraz `.dockerignore`, usunięto konflikt portu `8080` z kontenerem `adminer`, poprawiono uprawnienia katalogu `/data` dla `appuser`, sprawdzono statusy kontenerów (`docker compose ps`), logi (`docker compose logs`), panel Eureki (`127.0.0.1:8761`), trwałość bazy SQLite po `docker compose down` / `up -d` oraz uruchomiono testy `pytest`.

### Podsumowanie architektury projektu semestralnego (LAB1–LAB6)

- Rozliczenie wymaganych mikrousług na osobę (wskazanie co najmniej dwóch różnych mikrousług na każdą osobę wraz z ich obiektami domenowymi i właścicielami danych):
report-service:
- obiekty domenowe: Report (raport, status generowania/przetwarzania, metadane, powiązanie z działem)
- właściciel danych: report-service (baza SQLite /data/app.db na wolumenie report_data oraz cache odczytów w redis).

notification-service:
- obiekty domenowe: powiadomienia i schematy zdarzeń wejściowych (`NotificationEventIn` / rekordy powiadomień)
- właściciel danych: notification-service (stan powiadomień utrzymywany przez usługę).

api-gateway — punkt wejścia i routing ruchu HTTP (`:8080`), przekazywanie nagłówków kontekstowych (np. `X-Gateway`) oraz kierowanie zapytań do instancji odnalezionych w eureka; właściciel konfiguracji routingu: `api-gateway`.

`eureka`, `redis` oraz `rabbitmq` — komponenty infrastrukty obsługujące rejestr instancji usług (`:8761`), pamięć cache (`:6379`) oraz asynchroniczną wymianę zdarzeń i choreografię sagi (`:5672`, panel `:15672`).
- Sposób zapewnienia wysokiej spójności (*cohesion*) i luźnego sprzężenia (*coupling*) oraz uniknięcia antywzorca monolitu rozproszonego i nadmiernego współdzielenia modeli (*DRY*):
Wysoka spójność (cohesion): Usługi skupiają się na jednym obszarze domenowym i powiązanymi z nimi regułami (`report-service` na cyklu życia zgłoszeń, a `notification-service` na odbiorze zdarzeń i obsłudze powiadomień).

Luźne sprzężenie (coupling): komponenty komunikują się przez nazwy DNS w sieci Docker Compose, kontrakty HTTP oraz zdarzenia w rabbitmq bez stałych adresów IP i bez bezpośredniego dostępu do cudzej bazy danych lub pliku SQLite.

Unikanie antywzorca monolitu rozproszonego: usługi można budować, restartować i rozwijać niezależnie, a wieloetapowe procesy opierają się na zdarzeniach i niezależnych krokach zamiast wymuszać jednoczesne wdrażanie wszystkich usług.

Unikanie nadmiernego współdzielenia modeli: każda usługa utrzymuje własne modele domenowe i struktury danych, wymieniając uzgodnione kontrakty żądań/odpowiedzi lub zdarzeń. Wspólna biblioteka modeli łącząca wewnętrzne encje kilku usług zwiększa sprzężenie i utrudnia niezależne zmiany.


- Zestawienie komunikacji synchronicznej (API Gateway + Eureka) oraz asynchronicznej (RabbitMQ + Saga w wariancie choreografii):
Komunikacja synchroniczna (`API Gateway` + `Eureka`): klient wysyła żądanie do `api-gateway`, bramka sprawdza w `eureka` adres usługi i od razu przekazuje ruch dalej. Używamy tego, gdy potrzebujemy natychmiastowej odpowiedzi. Minusem jest to, że usługa docelowa musi działać dokładnie w momencie zapytania.

Komunikacja asynchroniczna (`RabbitMQ` + `Saga` — choreografia): producent (`report-service`) publikuje zdarzenie do `rabbitmq` i nie blokuje się na pełnym przetworzeniu dalszych kroków. W choreografii nie ma centralnego koordynatora — konsumenci (`notification-service`) reagują na zdarzenia i aktualizują swój stan, co wymaga dbania o idempotentność oraz poprawną obsługę potwierdzeń (`ack`/`nack`).
- Sposób ewolucji/wersjonowania kontraktu API, zastosowania wzorca *Strangler Fig* za bramką oraz proponowany przebieg potoku CI/CD i wdrożenia na `Kubernetes`:

Ewolucja i wersjonowanie API: nowe pola dodajemy jako opcjonalne, żeby nic nie zepsuć obecnym klientom. Jeśli zmiana psuje stary format, robimy nową ścieżkę na bramce, a starą wersję wyłączamy dopiero po czasie.

Wzorzec Strangler Fig za bramką: przepisujemy system po kawałku — nowe funkcje stawiamy obok i przez api-gateway kierujemy na nie wybrany ruch. Jak nowy fragment przejdzie testy, przełączamy na niego cały ruch, a stary kod usuwamy.

Potok CI/CD: w CI odpalamy testy, budujemy obrazy Dockera i puszczamy pytest na uruchomionych kontenerach. W CD wrzucamy gotowe obrazy do rejestru i aktualizujemy aplikację na serwerze (z automatycznym cofnięciem, jeśli coś nie wstanie).

Wdrożenie na Kubernetes: usługi z `compose.yaml` odwzorowujemy na zasoby `Deployment` (lub `StatefulSet` dla komponentów stanowych), nazwy w sieci na `Service`, a ruch zewnętrzny do bramki na `Ingress`. `healthcheck` zamieniamy na `livenessProbe` i `readinessProbe`, konfigurację i sekrety na `ConfigMap` / `Secret`, a wolumen `report_data` na `PersistentVolumeClaim` montowany pod `/data`.