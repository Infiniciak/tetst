from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI
import httpx

from app.api.routes import health, reports
from app.repositories.report_repository import InMemoryReportRepository
from app.schemas.report import Report

logger = logging.getLogger(__name__)

NOTIFICATION_SERVICE_URL = os.getenv(
    "NOTIFICATION_SERVICE_URL",
    "http://notification-service:8102/notifications",
)


def _send_notification(event_type: str, report: Report) -> None:
    payload = {
        "event_type": event_type,
        "report_id": report.id,
        "department_id": report.department_id,
        "status": report.status,
        "message": (
            f"[{event_type}] Zgłoszenie #{report.id} "
            f"(dział {report.department_id}): {report.description}"
        ),
    }
    try:
        with httpx.Client(timeout=3.0) as client:
            response = client.post(NOTIFICATION_SERVICE_URL, json=payload)
            response.raise_for_status()
    except httpx.HTTPError:
        logger.warning(
            "Nie udało się wysłać powiadomienia %s dla report_id=%s",
            event_type,
            report.id,
            exc_info=True,
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.report_repository = InMemoryReportRepository()
    app.state.notification_hook = _send_notification
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="IT Report Service",
        description="IT reporting service with in-memory storage during process lifetime.",
        lifespan=lifespan,
    )
    app.include_router(health.router)
    app.include_router(reports.router)
    return app


app = create_app()