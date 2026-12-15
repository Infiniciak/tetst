# Report Serivce - LAB5

System oparty o architekturę mikrousługową, który obsługuje zgłoszenia IT (`REPORT-SERVICE`) i powiadomienia (`NOTIFICATION-SERVICE`), zintegrowany z bazą danych **SQLite** i pamięcią cache **Redis** (LAB2), rejestrem usług **Eureka Server** (LAB3), bramką **API Gateway** (LAB4) oraz brokerem **RabbitMQ** (LAB5).

## Wymagania wstępne

- Python 3.12 lub nowszy,
- serwer RabbitMQ 3.13 z wtyczką Management (uruchamiany przez `docker compose` z pliku `compose.yaml` albo jako usługa lokalna),
- działający serwer Eureka z pakietu `lab3-support` (`:8761`) oraz opcjonalnie bramka API Gateway z `lab4-support` (`:8080`),
- wolne porty `5672` (AMQP), `15672` (panel RabbitMQ Management), `8761`, `8101`, `8102` (oraz `8080` dla bramki).

## Uruchomienie brokera RabbitMQ

Z katalogu `lab5` należy uruchomić kontener RabbitMQ:

```powershell
docker compose up -d rabbitmq
```

- **Panel RabbitMQ Management (`http://127.0.0`):** domyślny login i hasło to `guest` / `guest`.
- **Port AMQP 0-9-1 (`5672`):** służy do komunikacji między mikroserwisami a brokerem.

## Instalacja zależności i uruchomienie testów jednostkowych

W katalogu `lab5` należy utworzyć środowisko wirtualne, zainstalować zależności i uruchomić testy:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Testy w `tests/` oraz `notification_service/tests/` weryfikują m.in.:
- publikację i konsumpcję zdarzeń oraz dopasowywanie wzorców tematycznych (`*`, `#`),
- trwałość danych w repozytoriach SQLite (w tym deduplikację po `event_id` i oznaczanie jako przeczytane),
- obsługę błędów trwałych (`PermanentEventError`, `requeue=False`) i przejściowych (`EventHandlingError`, `requeue=True`),
- awarie brokera (`BrokerUnavailableError`),
- kontrolę dostępu ról i działów.

## Uwierzytelnianie i autoryzacja (JWT / X-API-Key oraz role)

Moduł `security.py` buduje obiekt `Principal(subject, role, department_id, auth_type)` na podstawie nagłówka `Authorization: Bearer <jwt>` albo `X-API-Key` (porównanie klucza przez `hmac.compare_digest` względem `API_KEY` lub `API_KEYS_JSON`):

- **Role (`Role`):** `reporter`, `tech`, `admin`.
- **Zakres działu (`department_id`):** użytkownicy `reporter` oraz `tech` są przypisani do konkretnego `department_id`, natomiast rola `admin` ma dostęp przekrojowy (`department_id = None`).
- **Zależności i strażnicy dostępu:** `get_principal` / `require_api_key`, `require_roles(*allowed)`, `assert_department_access` oraz `resolve_department_filter` (rzucający `ForbiddenError` przy braku dostępu do działu).
- **Endpointy publiczne (`GET /health`):** pozostają publiczne na potrzeby monitoringu i healthchecków.

Przykładowe zmienne środowiskowe w sesji terminala lub pliku .env:

```powershell
$env:API_KEY = 'dev-worker-tech-1'
$env:API_KEY_ROLE = 'tech'
$env:API_KEY_DEPARTMENT_ID = '1'
```


## Uruchomienie usług demonstracyjnych

Przed uruchomieniem usług należy upewnić się, że działają serwer Eureka (`:8761`) oraz broker RabbitMQ (`:5672`).

- **Terminal 1 – `REPORT-SERVICE` (`app/main.py`, port `8101`):**

```powershell
$env:EUREKA_SERVER_URL = 'http://127.0.0.1:8761'
$env:RABBITMQ_URL = 'amqp://guest:guest@127.0.0.1:5672/%2F'
$env:RABBITMQ_EXCHANGE = 'pawoom.events'
$env:SERVICE_NAME = 'REPORT-SERVICE'
$env:SERVICE_PORT = '8101'
$env:DATABASE_URL = 'sqlite:///./app.db'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8101
```

- **Terminal 2 – `NOTIFICATION-SERVICE` (`notification_service/app/main.py`, port `8102`):**

```powershell
$env:EUREKA_SERVER_URL = 'http://127.0.0.1:8761'
$env:RABBITMQ_URL = 'amqp://guest:guest@127.0.0.1:5672/%2F'
$env:RABBITMQ_EXCHANGE = 'pawoom.events'
$env:NOTIFICATIONS_QUEUE = 'notifications.service.q'
$env:REPORT_EVENTS_ROUTING_KEY = 'report.*'
$env:SERVICE_NAME = 'NOTIFICATION-SERVICE'
$env:SERVICE_PORT = '8102'
$env:DATABASE_URL = 'sqlite:///./notifications.db'
.\.venv\Scripts\python.exe -m uvicorn notification_service.app.main:app --port 8102
```

- **Terminal 3 – publikacja i konsumpcja zdarzeń:**

Po zarejestrowaniu obu usług w Eurece można nadać zgłoszenie (podając nagłówek `X-API-Key` lub `Authorization: Bearer ...`):

```powershell
curl.exe -i -X POST 'http://127.0.0.1:8101/reports' `
  -H "Content-Type: application/json" `
  -H "X-API-Key: dev-worker-tech-1" `
  -d "{\"reported_by\":\"Jan Kowalski\",\"department_id\":1,\"report_type\":\"Bug\",\"description\":\"Awaria sieci\"}"
```

`REPORT-SERVICE` waliduje dane, sprawdza duplikaty aktywnych zgłoszeń po znormalizowanym opisie, dziale, typie i statusie, zapisuje zgłoszenie w SQLite (`ReportRepositorySql`), aktualizuje cache oraz publikuje zdarzenie `report.created` do RabbitMQ (`exchange: pawoom.events`, `routing_key: report.created`).

Następnie można wymusić ręczny odczyt z kolejki (`POST /notifications/consume` wymaga roli `admin`) oraz przejrzeć powiadomienia lub zgłoszenia dla działu:

```powershell
curl.exe -i -X POST http://127.0.0.1:8102/notifications/consume -H "X-API-Key: <klucz-admina>"
curl.exe -i http://127.0.0.1:8102/notifications -H "X-API-Key: dev-worker-tech-1"
curl.exe -i http://127.0.0.1:8102/departments/1 -H "X-API-Key: dev-worker-tech-1"
```

## Zatrzymanie środowiska

Procesy Uvicorna należy zatrzymać skrótem `Ctrl+C`. Kontener RabbitMQ można zatrzymać poleceniem:

```powershell
docker compose down
```

## Diagram łączący LAB2-LAB5

- **API Gateway (`gateway/main.py`, port `8080`):** przyjmuje ruch zewnętrzny, kieruje zapytania do usług po nazwie w Eurece (z lokalnym fallbackiem), usuwa prefiks `/api` i dodaje nagłówek `X-Gateway: lab4`.
- **REPORT-SERVICE (`app/main.py`, port `8101`):** zarządza zgłoszeniami w SQLite, prowadzi `cache-aside` w Redis, waliduje dane w Pydantic oraz publikuje zdarzenia domenowe (`report.created`, `report.status_changed`, `report.deleted`) do RabbitMQ.
- **NOTIFICATION-SERVICE (`notification_service/app/main.py`, port `8102`):** konsumuje zdarzenia z kolejki RabbitMQ w tle oraz przez `POST /notifications/consume`, przechowuje powiadomienia w SQLite i udostępnia je przez HTTP.
- **Eureka Server (port `8761`):** przechowuje rejestr aktywnych instancji (`UP`) i odpowiada za Service Discovery dla bramki oraz usług.
- **Redis (port `6379`):** przechowuje wpisy `cache-aside` dla usług.
- **RabbitMQ (port `5672` / `15672`):** pośredniczy w asynchronicznej komunikacji zdarzeniowej między `REPORT-SERVICE` a `NOTIFICATION-SERVICE`.

```text
Klient (Bearer JWT lub X-API-Key)
  │
  ▼
:8080 [API Gateway] ──────> [Eureka :8761]
  │
  ├──> [REPORT-SERVICE :8101] ──> SQLite + Redis
  │      │
  │      │ publish (report.created / report.status_changed / report.deleted)
  │      ▼
  │    [RabbitMQ :5672]
  │      pawoom.events (topic)
  │      notifications.service.q
  │      │
  │      │ basic_get / basic_ack / basic_nack
  │      ▼
  └──> [NOTIFICATION-SERVICE :8102] ──> SQLite + Redis
```

## Kontrakt zdarzenia domenowego

| Element kontraktu | Decyzja w projekcie |
| :--- | :--- |
| **Producent** | `REPORT-SERVICE` (`:8101`), publikacja zdarzeń przy operacjach na zgłoszeniach (`report.created`, `report.status_changed`, `report.deleted`) |
| **Konsument** | `NOTIFICATION-SERVICE` (`:8102`), wątek w tle (`_consumer_loop`) oraz endpoint `POST /notifications/consume` (rola `admin`) |
| **Typ zdarzenia (`event_type`)** | `report.created` (priorytet `high`), `report.status_changed` (priorytet `normal`), `report.deleted` (priorytet `low`) |
| **Wymiennik (`exchange`)** | `pawoom.events` (`topic`, `durable=True`) |
| **Klucz routingu (`routing_key`)** | `report.created`, `report.status_changed`, `report.deleted` (subskrypcja wzorcem `report.*`) |
| **Kolejka (`queue_name`)** | `notifications.service.q` (`durable=True`) |
| **Właściwości wiadomości** | `content_type="application/json"`, `delivery_mode=2` (`Persistent`), `message_id=event_id` |
| **Skutek w konsumencie** | Walidacja `NotificationEventIn` (ze strefą czasową `occurred_at` i spójnością `previous_status`), deduplikacja po `event_id` oraz trwały zapis `NotificationRecord` w SQLite (`SqliteNotificationRepository`) |

Przykładowy JSON:
```json
{
  "event_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "occurred_at": "2026-12-05T11:39:00+00:00",
  "event_type": "report.status_changed",
  "report_id": 3,
  "department_id": 1,
  "previous_status": "unsolved",
  "status": "during",
  "message": "[report.status_changed] Zgłoszenie #3 (dział 1): Awaria sieci"
}
```

## Decyzje Projektu
- **Komunikacja synchroniczna vs asynchroniczna i Saga:** Publikacja zdarzeń przez RabbitMQ odciąża `REPORT-SERVICE` z bezpośredniego wywoływania `NOTIFICATION-SERVICE` po HTTP, a zapytania wymagające natychmiastowej odpowiedzi korzystają z Eureki (z przekazywaniem nagłówków `Authorization` i `X-API-Key`).
- **Kolejność walidacji i zapisu:** W `REPORT-SERVICE` zdarzenie jest emitowane dopiero po walidacji, sprawdzeniu duplikatów/przejść statusów oraz zapisie w repozytorium (a przy zmianie lub usunięciu zgłoszenia wpis w Redis jest usuwany). Błąd `BrokerUnavailableError` przy publikacji jest logowany jako ostrzeżenie bez przerywania odpowiedzi HTTP po zapisie.
- **Spójność ostateczna i unieważnianie Redis:** Repozytoria opierają się na interfejsach `Protocol` (`interfaces.py`), co oddziela logikę serwisową od konkretnej implementacji (`InMemoryReportRepository` vs `ReportRepositorySql` oraz `InMemoryNotificationRepository` vs `SqliteNotificationRepository`).
- **Idempotentność (at-least-once) i prawo Postela:** RabbitEventBroker.consume_available używa auto_ack=False, potwierdza wiadomość przez basic_ack dopiero po udanym handler(event), przy PermanentEventError (lub błędnym JSON-ie / strukturze) wywołuje basic_nack(..., requeue=False), a przy innych błędach basic_nack(..., requeue=True) i zgłasza EventHandlingError. Deduplikacja po unikalnym event_id w SqliteNotificationRepository zapobiega tworzeniu duplikatów przy ponownym dostarczeniu.


## Wyniki eksperymentów

| Eksperyment | Działanie | Wynik |
| :--- | :--- | :--- |
| **Buforowanie przy wyłączonym konsumencie** | Zatrzymano konsumenta `NOTIFICATION-SERVICE`, opublikowano zdarzenie `report.*`, a następnie uruchomiono `POST /notifications/consume` lub wznowiono pętlę w tle. | Wiadomość pozostaje w trwałej kolejce `notifications.service.q` i jest odbierana oraz potwierdzana (`basic_ack`) po ponownym połączeniu konsumenta. |
| **Błąd walidacji / obsługi zdarzenia** | Przesłano niepoprawny JSON lub komunikat niezgodny ze schematem `NotificationEventIn` (`ValidationError` / `ValueError -> PermanentEventError`). | Wiadomość jest odrzucana bez ponownego kolejkowania (`basic_nack` z `requeue=False`) i nie trafia do bazy powiadomień. |
| **Duplikat `event_id` (`at-least-once`)** | Ponowne dostarczenie zdarzenia o tym samym `event_id`. | Repozytorium zwraca istniejący rekord powiadomienia bez tworzenia duplikatu w bazie. |
| **Błąd po stronie `REPORT-SERVICE` (np. `422` / `409`)** | Wysłanie błędnych lub zablokowanych danych przed publikacją zdarzenia. | Żądanie kończy się błędem walidacji/konfliktu bez publikacji zdarzenia do brokera. |
| **Brak lub błędny token/klucz albo brak roli/działu** | Wywołanie chronionego endpointu bez poświadczeń, ze złym kluczem/JWT lub z rolą/działem bez uprawnień. | Żądanie jest odrzucane przez `security.py` kodem `401 Unauthorized` albo `403 Forbidden`, podczas gdy `GET /health` pozostaje dostępny. |
| **Awaria brokera** | Zatrzymanie RabbitMQ (`docker compose stop rabbitmq`) lub ustawienie `down=True` w `InMemoryEventBroker` i wywołanie `POST /notifications/consume` lub publikacji. | Zgłoszenie `BrokerUnavailableError` (zwracany jako `503 Service Unavailable`), a po przywróceniu brokera działanie wznawia się automatycznie. |

Ograniczenia: 
- **Transactional Outbox:** Zapis do SQLite i publikacja do RabbitMQ nie są jeszcze spięte jednym atomowym wzorcem Transactional Outbox.
- **Domyślne sekrety i zarządzanie kluczami:** W `security.py` znajdują się awaryjne wartości domyślne dla środowiska deweloperskiego (`dev-only-change-me-32-bytes-minimum` oraz domyślne klucze `dev-*` przy pustym `API_KEYS_JSON`), które w środowiskach produkcyjnych należy nadpisać bezpiecznymi sekretami w zmiennych środowiskowych / sekretnym magazynie.