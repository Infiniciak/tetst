from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI
import httpx
from py_eureka_client.eureka_client import EurekaClient

from app.api.routes import health, reports
from app.cache import JsonCache, make_redis
from app.database import Base, make_database
from app.repositories.report_repository_sql import ReportRepositorySql
from app.schemas.report import Report
from app.services.report_service import ReportService

logger = logging.getLogger(__name__)


def _send_notification(event_type: str, report: Report) -> None:
    url = os.getenv(
        "NOTIFICATION_SERVICE_URL",
        "http://127.0.0.1:8102/notifications",
    )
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
            response = client.post(url, json=payload)
            response.raise_for_status()
    except httpx.HTTPError:
        logger.warning(
            "Nie udało się wysłać powiadomienia %s dla zgłoszenia id=%s.",
            event_type,
            report.id,
            exc_info=True,
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    db_url = (
        getattr(app.state, "database_url", None)
        or os.getenv("DATABASE_URL", "sqlite:///./app.db")
    )
    engine, sessions = make_database(db_url)
    Base.metadata.create_all(engine)

    redis_client = getattr(app.state, "redis_client", None)
    client = None

    eureka_client = getattr(app.state, "eureka_client", None)
    if eureka_client is None:
        eureka_client = EurekaClient(
            eureka_server=os.getenv("EUREKA_SERVER_URL", "http://127.0.0.1:8761"),
            eureka_context="/eureka",
            app_name=os.getenv("SERVICE_NAME", "REPORT-SERVICE"),
            instance_ip=os.getenv("INSTANCE_IP", "127.0.0.1"),
            instance_host=os.getenv("INSTANCE_HOST", "localhost"),
            instance_port=int(os.getenv("SERVICE_PORT", "8101")),
            strict_service_error_policy=False,
        )

    eureka_started = False
    try:
        client = (
            redis_client
            if redis_client is not None
            else make_redis(os.getenv("REDIS_URL", "redis://localhost:6379/0"))
        )

        repo = ReportRepositorySql(sessions)
        cache = JsonCache(
            client,
            prefix=os.getenv("CACHE_PREFIX", "lab3:report-service"),
            ttl=int(os.getenv("CACHE_TTL_SECONDS", "60")),
            resource_name="report",
        )

        app.state.engine = engine
        app.state.redis = client
        app.state.eureka_client = eureka_client
        app.state.report_repository = repo
        app.state.cache = cache
        app.state.notification_hook = _send_notification
        app.state.service = ReportService(
            repository=repo,
            cache=cache,
            notify=_send_notification,
        )

        await eureka_client.start()
        eureka_started = True
        yield
    finally:
        if eureka_started:
            try:
                await eureka_client.stop()
            except Exception:
                pass
        try:
            if client is not None:
                client.close()
        finally:
            engine.dispose()


def create_app(
    database_url: str | None = None,
    redis_client=None,
    eureka_client=None,
) -> FastAPI:
    app = FastAPI(
        title="IT Report Service",
        description="A small IT reporting service with persistent SQLite storage, Redis cache-aside, and Eureka discovery.",
        lifespan=lifespan,
    )
    app.state.database_url = database_url
    app.state.redis_client = redis_client
    app.state.eureka_client = eureka_client

    app.include_router(health.router)
    app.include_router(reports.router)
    return app


app = create_app()