from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
import os
import threading

from typing import Any

from pydantic import ValidationError

from fastapi import FastAPI
from py_eureka_client.eureka_client import EurekaClient

from notification_service.app.api.routes import notifications
from app.messaging import (
    BrokerUnavailableError,
    EventHandlingError,
    InMemoryEventBroker,
    PermanentEventError,
    RabbitEventBroker,
)
from app.repositories.notification_repository import InMemoryNotificationRepository
from app.services.notification_service import NotificationService
from app.repositories.notification_repository_sql import SqliteNotificationRepository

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


def _consumer_loop(
    broker: RabbitEventBroker | InMemoryEventBroker,
    service: NotificationService,
    queue_name: str,
    routing_key: str,
    poll_interval: float,
    stop_event: threading.Event,
) -> None:
    def _handle_event(raw_event: dict[str, Any]) -> None:
        try:
            service.handle_broker_event(raw_event)
        except (ValueError, ValidationError) as exc:
            logger.warning(
                "Odrzucono niepoprawne zdarzenie w kolejce '%s': %s",
                queue_name,
                exc,
            )
            raise PermanentEventError(str(exc)) from exc

    bound = False
    while not stop_event.is_set():
        try:
            if not bound:
                broker.bind_queue(queue_name, routing_key)
                bound = True
            broker.consume_available(queue_name, _handle_event)
        except BrokerUnavailableError:
            bound = False
            logger.warning(
                "Broker zdarzeń niedostępny w pętli konsumenta kolejki '%s'.",
                queue_name,
            )
        except EventHandlingError:
            logger.warning(
                "Błąd obsługi zdarzenia w kolejce '%s' (wiadomość zwrócona do kolejki).",
                queue_name,
                exc_info=True,
            )
        except Exception:
            logger.exception("Nieoczekiwany błąd konsumenta zdarzeń.")

        stop_event.wait(poll_interval)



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

    event_broker = getattr(app.state, "event_broker", None)
    if event_broker is None:
        event_broker = _build_event_broker()
    app.state.event_broker = event_broker

    queue_name = os.getenv("NOTIFICATIONS_QUEUE", "notifications.service.q")
    routing_key = os.getenv("REPORT_EVENTS_ROUTING_KEY", "report.*")
    poll_interval = float(os.getenv("CONSUMER_POLL_INTERVAL", "1.0"))
    enable_background = (
        os.getenv("ENABLE_BACKGROUND_CONSUMER", "true").lower() == "true"
    )

    stop_event = threading.Event()
    worker: threading.Thread | None = None

    if enable_background:
        worker = threading.Thread(
            target=_consumer_loop,
            args=(
                event_broker,
                service,
                queue_name,
                routing_key,
                poll_interval,
                stop_event,
            ),
            name="notifications-rabbitmq-consumer",
            daemon=True,
        )
        worker.start()

    eureka_started = False
    try:
        await eureka_client.start()
        eureka_started = True
        yield
    finally:
        stop_event.set()
        if worker is not None:
            worker.join(timeout=3.0)

        close_fn = getattr(repository, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                logger.warning("Błąd podczas zamykania repozytorium powiadomień.", exc_info=True)

        if eureka_started:
            try:
                await eureka_client.stop()
            except Exception:
                pass


def create_app(
    eureka_client=None,
    event_broker=None,
) -> FastAPI:
    app = FastAPI(title="Notification Service", lifespan=lifespan)
    app.state.eureka_client = eureka_client
    app.state.event_broker = event_broker

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "UP", "service": "Notification Service"}

    app.include_router(notifications.router)
    return app


app = create_app()
