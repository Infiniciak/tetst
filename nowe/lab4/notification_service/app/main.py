from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI
from py_eureka_client.eureka_client import EurekaClient

from notification_service.app.api.routes import notifications

from app.repositories.notification_repository import InMemoryNotificationRepository
from app.repositories.notification_repository_sql import SqliteNotificationRepository
from app.services.notification_service import NotificationService

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    repository = getattr(app.state, "notification_repository", None)
    if repository is None:
        database_url = os.getenv("DATABASE_URL", "").strip()
        if database_url:
            repository = SqliteNotificationRepository(database_url=database_url)
        else:
            repository = InMemoryNotificationRepository()
    app.state.notification_repository = repository

    service = NotificationService(repository=repository)
    app.state.notification_service = service

    eureka_client = getattr(app.state, "eureka_client", None)
    if eureka_client is None:
        eureka_client = EurekaClient(
            eureka_server=os.getenv("EUREKA_SERVER_URL", "http://127.0.0.1:8761"),
            eureka_context="/eureka",
            app_name=os.getenv("SERVICE_NAME", "NOTIFICATION-SERVICE"),
            instance_ip=os.getenv("INSTANCE_IP", "127.0.0.1"),
            instance_host=os.getenv("INSTANCE_HOST", "localhost"),
            instance_port=int(os.getenv("SERVICE_PORT", "8102")),
            strict_service_error_policy=False,
        )
    app.state.eureka_client = eureka_client

    eureka_started = False
    try:
        await eureka_client.start()
        eureka_started = True
        yield
    finally:
        close_fn = getattr(repository, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                logger.warning(
                    "Błąd podczas zamykania repozytorium powiadomień.",
                    exc_info=True,
                )

        if eureka_started:
            try:
                await eureka_client.stop()
            except Exception:
                pass


def create_app(eureka_client=None) -> FastAPI:
    app = FastAPI(title="Notification Service", lifespan=lifespan)
    app.state.eureka_client = eureka_client

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "UP", "service": "Notification Service"}

    app.include_router(notifications.router)
    return app


app = create_app()
