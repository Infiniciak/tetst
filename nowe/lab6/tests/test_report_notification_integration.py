from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import make_auth_headers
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

    headers = make_auth_headers(sub="Alicja")
    test_db = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    app = create_app(
        database_url=test_db,
        redis_client=MemoryRedis(),
        eureka_client=mock_eureka,
    )

    with TestClient(app, headers=headers) as client:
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

    mock_eureka.do_service.assert_awaited_once()
    call_kwargs = mock_eureka.do_service.await_args.kwargs
    assert call_kwargs["app_name"] == "NOTIFICATION-SERVICE"
    assert call_kwargs["service_path"] == "/notifications"
    assert call_kwargs["headers"]["Authorization"] == headers["Authorization"]
    assert call_kwargs["return_type"] == "json"
    assert call_kwargs["timeout"] == 3


def test_report_notification_integration_failure(tmp_path) -> None:
    mock_eureka = AsyncMock()
    mock_eureka.do_service.side_effect = Exception("Service unavailable")

    test_db = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    app = create_app(
        database_url=test_db,
        redis_client=MemoryRedis(),
        eureka_client=mock_eureka,
    )

    with TestClient(app, headers=make_auth_headers(sub="Alicja")) as client:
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
