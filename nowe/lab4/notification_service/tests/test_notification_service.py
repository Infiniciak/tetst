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

    added_to_path = service_root not in sys.path
    if added_to_path:
        sys.path.insert(0, service_root)
    try:
        main_spec = importlib.util.spec_from_file_location(
            "notification_service_main", service_main
        )
        if main_spec is None or main_spec.loader is None:
            raise ImportError(f"Nie udało się załadować modułu z {service_main}")
        main_module = importlib.util.module_from_spec(main_spec)
        main_spec.loader.exec_module(main_module)

        return main_module.create_app
    finally:
        if added_to_path and service_root in sys.path:
            sys.path.remove(service_root)


create_app = _load_notification_modules()


@pytest.fixture
def client():
    mock_eureka = AsyncMock()
    app = create_app(eureka_client=mock_eureka)
    with TestClient(app, headers=make_auth_headers(sub="marek")) as http_client:
        yield http_client


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] in ("UP", "ok")


def test_filter_and_mark_notification_as_read(client):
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


def test_mark_missing_notification_returns_404(client):
    resp = client.patch("/notifications/9999/read")
    assert resp.status_code == 404
