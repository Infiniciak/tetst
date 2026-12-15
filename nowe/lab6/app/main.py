from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import os
from uuid import uuid4

from fastapi import FastAPI
from py_eureka_client.eureka_client import EurekaClient

from app.schemas.report import Report, ReportStatus
from app.api.routes import health, reports
from app.cache import JsonCache, make_redis
from app.database import Base, make_database
from app.messaging import BrokerUnavailableError, InMemoryEventBroker, RabbitEventBroker
from app.repositories.report_repository_sql import ReportRepositorySql
from app.schemas.report import Report
from app.services.report_service import ReportService

logger = logging.getLogger(__name__)


def _build_event_broker() -> RabbitEventBroker | InMemoryEventBroker:
    mode = os.getenv("EVENT_BROKER", "rabbitmq").lower()
    if mode == "memory":
        down = os.getenv("EVENT_BROKER_DOWN", "false").lower() == "true"
        return InMemoryEventBroker(down=down)
    return RabbitEventBroker(
        amqp_url=os.getenv("RABBITMQ_URL", "amqp://guest:guest@127.0.0.1:5672/%2F"),
        exchange_name=os.getenv("RABBITMQ_EXCHANGE", "pawoom.events"),
    )



def _publish_report_event(
    broker: RabbitEventBroker | InMemoryEventBroker,
    event_type: str,
    report: Report,
    previous_status: ReportStatus | None = None,
) -> None:
    payload = {
        "event_id": str(uuid4()),
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "report_id": report.id,
        "department_id": report.department_id,
        "previous_status": previous_status,
        "status": report.status,
        "message": (
            f"[{event_type}] Zgłoszenie #{report.id} "
            f"(dział {report.department_id}): {report.description}"
        ),
    }
    try:
        broker.publish(routing_key=event_type, event=payload)
    except BrokerUnavailableError:
        logger.warning(
            "Broker zdarzeń niedostępny przy publikacji %s dla zgłoszenia id=%s.",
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

    event_broker = getattr(app.state, "event_broker", None)
    if event_broker is None:
        event_broker = _build_event_broker()

    def notify_hook(event_type: str, report: Report,previous_status: ReportStatus | None = None,) -> None:
        _publish_report_event(event_broker, event_type, report, previous_status=previous_status,)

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
        app.state.event_broker = event_broker
        app.state.eureka_client = eureka_client
        app.state.report_repository = repo
        app.state.cache = cache
        app.state.notification_hook = notify_hook
        app.state.service = ReportService(
            repository=repo,
            cache=cache,
            notify=notify_hook,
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
    event_broker=None,
) -> FastAPI:
    app = FastAPI(
        title="IT Report Service",
        description="A small IT reporting service with persistent SQLite storage, Redis cache-aside, Eureka discovery, and RabbitMQ events.",
        lifespan=lifespan,
    )
    app.state.database_url = database_url
    app.state.redis_client = redis_client
    app.state.eureka_client = eureka_client
    app.state.event_broker = event_broker

    app.include_router(health.router)
    app.include_router(reports.router)
    return app


app = create_app()
