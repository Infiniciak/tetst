from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import os
import threading
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from py_eureka_client.eureka_client import EurekaClient

from app.messaging import (
    BrokerUnavailableError,
    EventHandlingError,
    InMemoryEventBroker,
    RabbitEventBroker,
)

logger = logging.getLogger(__name__)

EventType = Literal["report.created", "report.status_changed", "report.deleted"]
ReportStatus = Literal["unsolved", "during", "solved"]

EVENT_TYPE_MAP: dict[str, EventType] = {
    "report.created": "report.created",
    "reportcreated": "report.created",
    "report_created": "report.created",
    "report.status_changed": "report.status_changed",
    "reportstatuschanged": "report.status_changed",
    "report_status_changed": "report.status_changed",
    "report.deleted": "report.deleted",
    "reportdeleted": "report.deleted",
    "report_deleted": "report.deleted",
}

VALID_STATUSES: set[str] = {"unsolved", "during", "solved"}


class NotificationEventIn(BaseModel):
    event_type: EventType
    report_id: int = Field(gt=0)
    department_id: int = Field(gt=0)
    status: ReportStatus
    message: str = Field(min_length=1, max_length=1000)


class NotificationRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    received_at: datetime
    event_type: EventType
    report_id: int
    department_id: int
    status: ReportStatus
    message: str


_notifications: list[NotificationRecord] = []
_next_id = 1
_state_lock = threading.Lock()


def _normalize_event(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}

    payload = raw.get("payload") if isinstance(raw.get("payload"), dict) else {}

    raw_event_type = raw.get("event_type") or payload.get("event_type") or ""
    normalized_type = EVENT_TYPE_MAP.get(
        str(raw_event_type).strip().lower(), raw_event_type
    )

    report_id = (
        raw.get("report_id")
        if raw.get("report_id") is not None
        else payload.get("report_id", payload.get("id", raw.get("id")))
    )
    department_id = (
        raw.get("department_id")
        if raw.get("department_id") is not None
        else payload.get("department_id", 1)
    )

    raw_status = raw.get("status") or payload.get("status") or "unsolved"
    normalized_status = (
        str(raw_status).strip().lower()
        if str(raw_status).strip().lower() in VALID_STATUSES
        else "unsolved"
    )

    message = (
        raw.get("message")
        or payload.get("message")
        or payload.get("description")
        or payload.get("title")
        or f"Zdarzenie {normalized_type} dla zgłoszenia #{report_id}"
    )

    return {
        "event_type": normalized_type,
        "report_id": report_id,
        "department_id": department_id,
        "status": normalized_status,
        "message": str(message)[:1000],
    }


def _build_event_broker() -> RabbitEventBroker | InMemoryEventBroker:
    mode = os.getenv("EVENT_BROKER", "rabbitmq").lower()
    if mode == "memory":
        down = os.getenv("EVENT_BROKER_DOWN", "false").lower() == "true"
        return InMemoryEventBroker(down=down)
    return RabbitEventBroker(
        amqp_url=os.getenv("RABBITMQ_URL", "amqp://guest:guest@127.0.0.1:5672/%2F"),
        exchange_name=os.getenv("RABBITMQ_EXCHANGE", "pawoom.events"),
    )


def _store_notification(payload: NotificationEventIn) -> NotificationRecord:
    global _next_id
    with _state_lock:
        record = NotificationRecord(
            id=_next_id,
            received_at=datetime.now(timezone.utc),
            event_type=payload.event_type,
            report_id=payload.report_id,
            department_id=payload.department_id,
            status=payload.status,
            message=payload.message,
        )
        _notifications.append(record)
        _next_id += 1
        return record


def _handle_broker_event(event: dict[str, Any]) -> None:
    normalized = _normalize_event(event)
    parsed = NotificationEventIn.model_validate(normalized)
    _store_notification(parsed)


def _consume_once(
    broker: RabbitEventBroker | InMemoryEventBroker, queue_name: str
) -> int:
    return broker.consume_available(queue_name, _handle_broker_event)


def _consumer_loop(
    broker: RabbitEventBroker | InMemoryEventBroker,
    queue_name: str,
    routing_key: str,
    poll_interval: float,
    stop_event: threading.Event,
) -> None:
    bound = False
    while not stop_event.is_set():
        try:
            if not bound:
                broker.bind_queue(queue_name, routing_key)
                bound = True
            _consume_once(broker, queue_name)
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
            args=(event_broker, queue_name, routing_key, poll_interval, stop_event),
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
        if eureka_started:
            try:
                await eureka_client.stop()
            except Exception:
                pass


app = FastAPI(title="Notification Service", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "UP", "service": "Notification Service"}


@app.post(
    "/notifications",
    response_model=NotificationRecord,
    status_code=status.HTTP_201_CREATED,
)
def receive_notification(payload: NotificationEventIn) -> NotificationRecord:
    return _store_notification(payload)


@app.post("/notifications/consume")
def consume_notifications_now(request: Request) -> dict[str, Any]:
    broker = getattr(request.app.state, "event_broker", None)
    if broker is None:
        raise HTTPException(status_code=503, detail="Brak skonfigurowanego brokera.")
    queue_name = os.getenv("NOTIFICATIONS_QUEUE", "notifications.service.q")
    routing_key = os.getenv("REPORT_EVENTS_ROUTING_KEY", "report.*")
    try:
        broker.bind_queue(queue_name, routing_key)
        processed = _consume_once(broker, queue_name)
    except BrokerUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail=f"Broker niedostępny: {exc}"
        ) from exc
    except EventHandlingError as exc:
        raise HTTPException(
            status_code=422, detail=f"Błąd przetwarzania zdarzenia: {exc}"
        ) from exc
    return {"processed": processed, "queue": queue_name}


@app.get("/notifications", response_model=list[NotificationRecord])
def list_notifications() -> list[NotificationRecord]:
    with _state_lock:
        return list(_notifications)


@app.get("/departments/{department_id}")
async def get_department_reports(
    department_id: int, request: Request
) -> dict[str, Any]:
    eureka_client = getattr(request.app.state, "eureka_client", None)
    if eureka_client is None:
        raise HTTPException(status_code=503, detail="Brak klienta Eureka.")

    try:
        reports = await eureka_client.do_service(
            app_name="REPORT-SERVICE",
            service_path="/reports",
            return_type="json",
            timeout=3,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Nie udało się połączyć z REPORT-SERVICE: {exc}",
        ) from exc

    dept_reports = [
        r for r in reports if isinstance(r, dict) and r.get("department_id") == department_id
    ]
    if not dept_reports:
        raise HTTPException(
            status_code=404,
            detail=f"Brak zgłoszeń dla działu o id {department_id}.",
        )

    return {
        "department_id": department_id,
        "reports": dept_reports,
    }