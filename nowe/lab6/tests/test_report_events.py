from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.main import create_app
from app.messaging import InMemoryEventBroker
from tests.conftest import make_auth_headers
from tests.test_storage import MemoryRedis


def test_report_lifecycle_publishes_events_to_broker(tmp_path):
    broker = InMemoryEventBroker()
    broker.bind_queue("notifications.q", "report.*")

    test_db = f"sqlite:///{(tmp_path / 'events.db').as_posix()}"
    app = create_app(
        database_url=test_db,
        redis_client=MemoryRedis(),
        eureka_client=AsyncMock(),
        event_broker=broker,
    )

    with TestClient(app, headers=make_auth_headers(sub="Marek")) as client:
        create_resp = client.post(
            "/reports",
            json={
                "department_id": 3,
                "reported_by": "Marek",
                "report_type": "Network",
                "description": "Brak internetu w sali 12",
            },
        )
        assert create_resp.status_code == 201
        report_id = create_resp.json()["id"]

        patch_resp = client.patch(
            f"/reports/{report_id}/status",
            json={"status": "during"},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["status"] == "during"
        assert patch_resp.json()["assigned_to"] == "Marek"

        del_resp = client.delete(f"/reports/{report_id}")
        assert del_resp.status_code == 204

    routing_keys = [rk for rk, _ in broker.published]
    assert routing_keys == [
        "report.created",
        "report.status_changed",
        "report.deleted",
    ]
    assert len(broker.queues["notifications.q"]) == 3
    assert all("event_id" in evt for _, evt in broker.published)


def test_report_creation_succeeds_even_when_broker_is_down(tmp_path):
    broker = InMemoryEventBroker(down=True)

    test_db = f"sqlite:///{(tmp_path / 'outage.db').as_posix()}"
    app = create_app(
        database_url=test_db,
        redis_client=MemoryRedis(),
        eureka_client=AsyncMock(),
        event_broker=broker,
    )

    with TestClient(app, headers=make_auth_headers(sub="Kasia")) as client:
        resp = client.post(
            "/reports",
            json={
                "department_id": 1,
                "reported_by": "Kasia",
                "report_type": "Software",
                "description": "Błąd logowania do systemu",
            },
        )
        assert resp.status_code == 201
