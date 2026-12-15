from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import sys
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from tests.conftest import make_auth_headers


def _load_notification_modules():
    service_root = str(Path(__file__).resolve().parents[1])
    service_main = Path(service_root) / "app" / "main.py"
    service_messaging = Path(service_root) / "app" / "messaging.py"

    added_to_path = service_root not in sys.path
    if added_to_path:
        sys.path.insert(0, service_root)
    try:
        msg_spec = importlib.util.spec_from_file_location(
            "app.messaging", service_messaging
        )
        if msg_spec is None or msg_spec.loader is None:
            raise ImportError(f"Nie udało się załadować modułu z {service_messaging}")
        msg_module = importlib.util.module_from_spec(msg_spec)
        sys.modules["app.messaging"] = msg_module
        msg_spec.loader.exec_module(msg_module)

        main_spec = importlib.util.spec_from_file_location(
            "notification_service_main", service_main
        )
        if main_spec is None or main_spec.loader is None:
            raise ImportError(f"Nie udało się załadować modułu z {service_main}")
        main_module = importlib.util.module_from_spec(main_spec)
        main_spec.loader.exec_module(main_module)

        return main_module.create_app, msg_module.InMemoryEventBroker
    finally:
        if added_to_path and service_root in sys.path:
            sys.path.remove(service_root)


create_app, InMemoryEventBroker = _load_notification_modules()


@pytest.fixture
def client_and_broker(monkeypatch):
    monkeypatch.setenv("ENABLE_BACKGROUND_CONSUMER", "false")
    monkeypatch.setenv("NOTIFICATIONS_QUEUE", "notifications.test.q")
    monkeypatch.setenv("REPORT_EVENTS_ROUTING_KEY", "report.*")

    broker = InMemoryEventBroker()
    mock_eureka = AsyncMock()
    app = create_app(eureka_client=mock_eureka, event_broker=broker)
    with TestClient(app, headers=make_auth_headers(sub="marek")) as client:
        yield client, broker


def test_health(client_and_broker):
    client, _ = client_and_broker
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] in ("UP", "ok")


def test_consume_from_broker_and_deduplicate_by_event_id(client_and_broker):
    client, broker = client_and_broker
    broker.bind_queue("notifications.test.q", "report.*")

    evt_id = str(uuid4())
    event = {
        "event_id": evt_id,
        "event_type": "report.created",
        "report_id": 15,
        "department_id": 2,
        "previous_status": None,
        "status": "unsolved",
        "message": "Nowe zgłoszenie #15",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    }
    broker.publish("report.created", event)
    broker.publish("report.created", event)

    consume_resp = client.post("/notifications/consume")
    assert consume_resp.status_code == 200
    assert consume_resp.json()["processed"] == 2

    items = client.get("/notifications").json()
    assert len(items) == 1
    assert items[0]["event_id"] == evt_id
    assert items[0]["priority"] == "high"
    assert items[0]["is_read"] is False


def test_filter_and_mark_notification_as_read(client_and_broker):
    client, _ = client_and_broker
    now = datetime.now(timezone.utc).isoformat()

    n1 = client.post(
        "/notifications",
        json={
            "event_id": str(uuid4()),
            "event_type": "report.created",
            "report_id": 1,
            "department_id": 10,
            "previous_status": None,
            "status": "unsolved",
            "message": "Zgłoszenie działu 10",
            "occurred_at": now,
        },
    ).json()

    client.post(
        "/notifications",
        json={
            "event_id": str(uuid4()),
            "event_type": "report.status_changed",
            "report_id": 2,
            "department_id": 20,
            "previous_status": "unsolved",
            "status": "during",
            "message": "Zgłoszenie działu 20",
            "occurred_at": now,
        },
    )

    dept10 = client.get("/notifications", params={"department_id": 10}).json()
    assert len(dept10) == 1
    assert dept10[0]["id"] == n1["id"]

    read_resp = client.patch(f"/notifications/{n1['id']}/read")
    assert read_resp.status_code == 200
    assert read_resp.json()["is_read"] is True
    assert read_resp.json()["acknowledged_by"] == "marek"

    unread = client.get("/notifications", params={"unread_only": True}).json()
    assert len(unread) == 1
    assert unread[0]["department_id"] == 20


def test_mark_missing_notification_returns_404(client_and_broker):
    client, _ = client_and_broker
    resp = client.patch("/notifications/9999/read")
    assert resp.status_code == 404


def test_consume_returns_503_when_broker_down(client_and_broker):
    client, broker = client_and_broker
    broker.down = True

    resp = client.post("/notifications/consume")
    assert resp.status_code == 503


def test_consume_returns_422_on_invalid_event_payload(client_and_broker):
    client, broker = client_and_broker
    broker.bind_queue("notifications.test.q", "report.*")
    broker.publish("report.created", {"event_type": "unknown.type"})

    resp = client.post("/notifications/consume")
    assert resp.status_code == 422
