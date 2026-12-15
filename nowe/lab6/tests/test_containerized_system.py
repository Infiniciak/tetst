import os
import time
import uuid

import httpx
import pytest

from tests.conftest import make_auth_headers

API_PREFIX = os.getenv("API_PREFIX", "/api")


def path(route: str) -> str:
    prefix = API_PREFIX.rstrip("/")
    return f"{prefix}{route}" if prefix else route


@pytest.fixture
def client():
    base_url = os.getenv("GATEWAY_URL", "http://127.0.0.1:8080")
    with httpx.Client(
        base_url=base_url,
        headers=make_auth_headers(sub="e2e-admin"),
        timeout=10.0,
        trust_env=False,
    ) as http:
        yield http


def test_gateway_health_in_container(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json().get("status") in ("ok", "UP", "healthy")


def test_report_create_and_read_flow(client):
    unique_tag = uuid.uuid4().hex[:6].upper()
    payload = {
        "reported_by": f"user-{unique_tag}",
        "department_id": 1,
        "report_type": "incident",
        "description": f"Test zgłoszenia w kontenerze {unique_tag}",
    }

    create_resp = client.post(path("/reports"), json=payload)
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["reported_by"] == "e2e-admin"
    assert created["department_id"] == 1
    assert created["report_type"] == "incident"
    assert created["description"] == payload["description"]

    report_id = created["id"]
    list_resp = client.get(path("/reports"))
    assert list_resp.status_code == 200
    assert any(item["id"] == report_id for item in list_resp.json())

    get_resp = client.get(path(f"/reports/{report_id}"))
    assert get_resp.status_code == 200
    assert get_resp.json()["description"] == payload["description"]

    delete_resp = client.delete(path(f"/reports/{report_id}"))
    assert delete_resp.status_code == 204

    missing_resp = client.get(path(f"/reports/{report_id}"))
    assert missing_resp.status_code == 404


def test_asynchronous_rabbitmq_flow_to_notification_service(client):
    before_resp = client.get(path("/notifications"))
    if before_resp.status_code == 503:
        pytest.skip("NOTIFICATION-SERVICE jest chwilowo niedostępny przez bramkę (503)")
    assert before_resp.status_code == 200

    unique_tag = uuid.uuid4().hex[:6].upper()
    description = f"Test zdarzenia asynchronicznego {unique_tag}"
    create_resp = client.post(
        path("/reports"),
        json={
            "reported_by": f"operator-{unique_tag}",
            "department_id": 1,
            "report_type": "alert",
            "description": description,
        },
    )
    assert create_resp.status_code == 201
    report_id = create_resp.json()["id"]

    try:
        client.post(path("/notifications/consume"))

        matched = False
        for _ in range(5):
            list_resp = client.get(path("/notifications"))
            assert list_resp.status_code == 200
            if any(
                n.get("report_id") == report_id
                and n.get("event_type") == "report.created"
                and description in n.get("message", "")
                for n in list_resp.json()
            ):
                matched = True
                break
            time.sleep(0.5)

        assert matched
    finally:
        client.delete(path(f"/reports/{report_id}"))


def test_business_rule_forbidden_report_type_conflict(client):
    conflict_resp = client.post(
        path("/reports"),
        json={
            "reported_by": "tester",
            "department_id": 1,
            "report_type": "forbidden",
            "description": "Powinno zwrócić konflikt 409",
        },
    )
    assert conflict_resp.status_code == 409
