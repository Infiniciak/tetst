from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
from typing import Literal

from fastapi import FastAPI, status
from pydantic import BaseModel, ConfigDict, Field
from py_eureka_client.eureka_client import EurekaClient

EventType = Literal["report.created", "report.status_changed", "report.deleted"]
ReportStatus = Literal["unsolved", "during", "solved"]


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


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    eureka_client = EurekaClient(
        eureka_server=os.getenv("EUREKA_SERVER_URL", "http://127.0.0.1:8761"),
        eureka_context="/eureka",
        app_name=os.getenv("SERVICE_NAME", "NOTIFICATION-SERVICE"),
        instance_ip=os.getenv("INSTANCE_IP", "127.0.0.1"),
        instance_host=os.getenv("INSTANCE_HOST", "localhost"),
        instance_port=int(os.getenv("SERVICE_PORT", "8102")),
        strict_service_error_policy=False,
    )
    started = False
    try:
        await eureka_client.start()
        started = True
        yield
    finally:
        if started:
            try:
                await eureka_client.stop()
            except Exception:
                pass


app = FastAPI(title="Notification Service", lifespan=lifespan)

_notifications: list[NotificationRecord] = []
_next_id = 1


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "UP", "service": "Notification Service"}


@app.post(
    "/notifications",
    response_model=NotificationRecord,
    status_code=status.HTTP_201_CREATED,
)
def receive_notification(payload: NotificationEventIn) -> NotificationRecord:
    global _next_id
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


@app.get("/notifications", response_model=list[NotificationRecord])
def list_notifications() -> list[NotificationRecord]:
    return list(_notifications)