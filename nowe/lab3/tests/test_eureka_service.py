from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.main import create_app
from tests.test_storage import MemoryRedis


def test_report_notification_integration_success(tmp_path) -> None:
    mock_eureka = AsyncMock()
    mock_eureka.do_service.return_value = [
        {
            "id": 1,
            "event_type": "report.created",
            "report_id": 1,
            "department_id": 1,
            "status": "unsolved",
            "message": "[report.created] Zgłoszenie #1 (dział 1): Awaria monitora",
        }
    ]

    test_db = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    app = create_app(
        database_url=test_db,
        redis_client=MemoryRedis(),
        eureka_client=mock_eureka,
    )

    with TestClient(app) as client:
        created = client.post(
            "/reports",
            json={
                "department_id": 1,
                "reported_by": "Alicja",
                "report_type": "Hardware",
                "description": "Awaria monitora",
            },
        )
        assert created.status_code == 201
        report_id = created.json()["id"]

        response = client.get(f"/reports/{report_id}/notifications")

    assert response.status_code == 200
    data = response.json()
    assert data["report_id"] == report_id
    assert len(data["notifications"]) == 1
    assert data["notifications"][0]["event_type"] == "report.created"

    mock_eureka.do_service.assert_awaited_once_with(
        app_name="NOTIFICATION-SERVICE",
        service_path="/notifications",
        return_type="json",
        timeout=3,
    )


def test_report_notification_integration_failure(tmp_path) -> None:
    mock_eureka = AsyncMock()
    mock_eureka.do_service.side_effect = Exception("Service unavailable")

    test_db = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    app = create_app(
        database_url=test_db,
        redis_client=MemoryRedis(),
        eureka_client=mock_eureka,
    )

    with TestClient(app) as client:
        created = client.post(
            "/reports",
            json={
                "department_id": 1,
                "reported_by": "Alicja",
                "report_type": "Hardware",
                "description": "Brak połączenia z siecią",
            },
        )
        assert created.status_code == 201
        report_id = created.json()["id"]

        response = client.get(f"/reports/{report_id}/notifications")

    assert response.status_code == 503
    assert "Nie udało się połączyć z NOTIFICATION-SERVICE" in response.json()["detail"]


def test_report_notifications_missing_report_returns_404(tmp_path) -> None:
    mock_eureka = AsyncMock()
    test_db = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    app = create_app(
        database_url=test_db,
        redis_client=MemoryRedis(),
        eureka_client=mock_eureka,
    )

    with TestClient(app) as client:
        response = client.get("/reports/9999/notifications")

    assert response.status_code == 404
    mock_eureka.do_service.assert_not_awaited()


def test_health_stays_200_when_notification_service_fails(tmp_path) -> None:
    mock_eureka = AsyncMock()
    mock_eureka.do_service.side_effect = Exception("Service unavailable")

    test_db = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    app = create_app(
        database_url=test_db,
        redis_client=MemoryRedis(),
        eureka_client=mock_eureka,
    )

    with TestClient(app) as client:
        created = client.post(
            "/reports",
            json={
                "department_id": 1,
                "reported_by": "Alicja",
                "report_type": "Hardware",
                "description": "Brak połączenia z siecią",
            },
        )
        assert created.status_code == 201
        report_id = created.json()["id"]

        notif_resp = client.get(f"/reports/{report_id}/notifications")
        health_resp = client.get("/health")

    assert notif_resp.status_code == 503
    assert health_resp.status_code == 200
