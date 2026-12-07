import os
import time
import uuid

import httpx
import pytest

API_PREFIX = os.getenv("API_PREFIX", "/api")


def path(route: str) -> str:
    prefix = API_PREFIX.rstrip("/")
    return f"{prefix}{route}" if prefix else route


@pytest.fixture
def client():
    base_url = os.getenv("GATEWAY_URL", "http://127.0.0.1:8080")
    print(f"\nŁączenie z bramką API Gateway pod adresem: {base_url}")
    with httpx.Client(base_url=base_url, timeout=10.0, trust_env=False) as http:
        yield http


def test_gateway_health_in_container(client):
    print("Sprawdzanie statusu zdrowia bramki API Gateway (/health)...")
    response = client.get("/health")
    assert response.status_code == 200, (
        f"Oczekiwano statusu 200 dla /health, otrzymano {response.status_code}: {response.text}"
    )
    payload = response.json()
    print(f"Odpowiedź /health: {payload}")
    assert payload.get("status") in ("ok", "UP", "healthy"), (
        f"Niepoprawny status zdrowia bramki: {payload.get('status')}"
    )


def test_report_create_and_read_flow(client):
    unique_tag = uuid.uuid4().hex[:6].upper()
    payload = {
        "reported_by": f"user-{unique_tag}",
        "department_id": 1,
        "report_type": "incident",
        "description": f"Test zgłoszenia w kontenerze {unique_tag}",
    }

    print(f"Tworzenie zgłoszenia dla tagu {unique_tag}...")
    create_resp = client.post(path("/reports"), json=payload)
    assert create_resp.status_code == 201, (
        f"Nie udało się utworzyć zgłoszenia (status {create_resp.status_code}): {create_resp.text}"
    )
    created = create_resp.json()
    assert created["reported_by"] == payload["reported_by"], (
        f"Niezgodne pole reported_by: {created.get('reported_by')} != {payload['reported_by']}"
    )
    assert created["department_id"] == 1, (
        f"Niezgodne pole department_id: {created.get('department_id')} != 1"
    )
    assert created["report_type"] == "incident", (
        f"Niezgodne pole report_type: {created.get('report_type')} != 'incident'"
    )
    assert created["description"] == payload["description"], (
        f"Niezgodne pole description: {created.get('description')} != {payload['description']}"
    )
    assert "id" in created, f"Brak pola 'id' w odpowiedzi: {created}"

    report_id = created["id"]
    print(f"Utworzono zgłoszenie o ID={report_id}. Pobieranie listy zgłoszeń...")

    list_resp = client.get(path("/reports"))
    assert list_resp.status_code == 200, (
        f"Błąd pobierania listy zgłoszeń (status {list_resp.status_code}): {list_resp.text}"
    )
    assert any(item["id"] == report_id for item in list_resp.json()), (
        f"Zgłoszenie o ID={report_id} nie pojawiło się na liście zgłoszeń"
    )

    print(f"Pobieranie szczegółów zgłoszenia ID={report_id}...")
    get_resp = client.get(path(f"/reports/{report_id}"))
    assert get_resp.status_code == 200, (
        f"Błąd pobierania zgłoszenia ID={report_id} (status {get_resp.status_code}): {get_resp.text}"
    )
    assert get_resp.json()["description"] == payload["description"], (
        "Opis pobranego zgłoszenia różni się od wysłanego"
    )

    print(f"Usuwanie testowego zgłoszenia ID={report_id}...")
    delete_resp = client.delete(path(f"/reports/{report_id}"))
    assert delete_resp.status_code == 204, (
        f"Błąd usuwania zgłoszenia ID={report_id} (status {delete_resp.status_code}): {delete_resp.text}"
    )

    print(f"Weryfikacja, że zgłoszenie ID={report_id} zostało usunięte (oczekiwano 404)...")
    missing_resp = client.get(path(f"/reports/{report_id}"))
    assert missing_resp.status_code == 404, (
        f"Oczekiwano statusu 404 po usunięciu zgłoszenia ID={report_id}, otrzymano {missing_resp.status_code}"
    )


def test_asynchronous_rabbitmq_flow_to_notification_service(client):
    print("Sprawdzanie dostępności NOTIFICATION-SERVICE przed testem asynchronicznym...")
    before_resp = client.get(path("/notifications"))
    if before_resp.status_code == 503:
        pytest.skip("NOTIFICATION-SERVICE jest chwilowo niedostępny przez bramkę (503)")
    assert before_resp.status_code == 200, (
        f"Nie udało się pobrać listy powiadomień (status {before_resp.status_code}): {before_resp.text}"
    )

    unique_tag = uuid.uuid4().hex[:6].upper()
    description = f"Test zdarzenia asynchronicznego {unique_tag}"
    print(f"Wysyłanie zgłoszenia wyzwalającego zdarzenie report.created ({description})...")
    create_resp = client.post(
        path("/reports"),
        json={
            "reported_by": f"operator-{unique_tag}",
            "department_id": 1,
            "report_type": "alert",
            "description": description,
        },
    )
    assert create_resp.status_code == 201, (
        f"Nie udało się utworzyć zgłoszenia testowego (status {create_resp.status_code}): {create_resp.text}"
    )
    report_id = create_resp.json()["id"]
    print(f"Utworzono zgłoszenie ID={report_id}. Konsumpcja zdarzeń z kolejki...")

    try:
        consume_resp = client.post(path("/notifications/consume"))
        print(f"Odpowiedź ręcznej konsumpcji (/notifications/consume): {consume_resp.status_code}")

        matched = False
        for attempt in range(1, 6):
            print(f"Sprawdzanie listy powiadomień (próba {attempt}/5)...")
            list_resp = client.get(path("/notifications"))
            assert list_resp.status_code == 200, (
                f"Błąd pobierania powiadomień (status {list_resp.status_code}): {list_resp.text}"
            )
            notifications = list_resp.json()
            if any(
                n.get("report_id") == report_id
                and n.get("event_type") == "report.created"
                and description in n.get("message", "")
                for n in notifications
            ):
                matched = True
                print(f"Znaleziono powiadomienie dla zgłoszenia ID={report_id}.")
                break
            time.sleep(0.5)

        assert matched, f"Nie znaleziono powiadomienia dla zgłoszenia report_id={report_id}"
    finally:
        print(f"Sprzątanie: usuwanie zgłoszenia testowego ID={report_id}...")
        client.delete(path(f"/reports/{report_id}"))


def test_business_rule_forbidden_report_type_conflict(client):
    print("Testowanie reguły biznesowej dla zablokowanego typu zgłoszenia 'forbidden'...")
    conflict_resp = client.post(
        path("/reports"),
        json={
            "reported_by": "tester",
            "department_id": 1,
            "report_type": "forbidden",
            "description": "Powinno zwrócić konflikt 409",
        },
    )
    assert conflict_resp.status_code == 409, (
        f"Oczekiwano statusu 409 dla report_type='forbidden', otrzymano {conflict_resp.status_code}: {conflict_resp.text}"
    )
    print("Reguła biznesowa potwierdzona: zwrócono status 409 Conflict.")