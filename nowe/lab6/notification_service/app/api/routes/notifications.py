import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import ValidationError

try:
    from notification_service.app.core.security import (
        ForbiddenError,
        Principal,
        assert_department_access,
        get_principal,
        require_roles,
        resolve_department_filter,
    )
except ModuleNotFoundError:
    from app.core.security import (
        ForbiddenError,
        Principal,
        assert_department_access,
        get_principal,
        require_roles,
        resolve_department_filter,
    )

from app.messaging import (
    BrokerUnavailableError,
    EventHandlingError,
    PermanentEventError,
)
from app.schemas.notification import NotificationEventIn, NotificationRecord
from app.services.notification_service import (
    NotificationNotFoundError,
    NotificationService,
)

router = APIRouter(tags=["notifications"])


def get_notification_service(request: Request) -> NotificationService:
    return request.app.state.notification_service


@router.get("/notifications", response_model=list[NotificationRecord])
def list_notifications(
    department_id: int | None = Query(default=None, gt=0),
    report_id: int | None = Query(default=None, gt=0),
    unread_only: bool = Query(default=False),
    principal: Principal = Depends(get_principal),
    service: NotificationService = Depends(get_notification_service),
) -> list[NotificationRecord]:
    try:
        effective_dept = resolve_department_filter(principal, department_id)
    except ForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    return service.list_notifications(
        department_id=effective_dept,
        report_id=report_id,
        unread_only=unread_only,
    )


@router.post(
    "/notifications",
    response_model=NotificationRecord,
    status_code=status.HTTP_201_CREATED,
)
def receive_notification(
    payload: NotificationEventIn,
    principal: Principal = Depends(require_roles("tech", "admin")),
    service: NotificationService = Depends(get_notification_service),
) -> NotificationRecord:
    try:
        assert_department_access(principal, payload.department_id)
    except ForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return service.create_notification(payload)


@router.patch("/notifications/{notification_id}/read", response_model=NotificationRecord)
def mark_notification_read(
    notification_id: int,
    principal: Principal = Depends(get_principal),
    service: NotificationService = Depends(get_notification_service),
) -> NotificationRecord:
    visible = service.list_notifications(
        department_id=None if principal.role == "admin" else principal.department_id
    )
    if not any(item.id == notification_id for item in visible):
        raise HTTPException(
            status_code=404,
            detail=f"Powiadomienie o id {notification_id} nie zostało znalezione.",
        )

    try:
        return service.mark_as_read(notification_id, actor=principal.subject)
    except NotificationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/notifications/consume")
def consume_notifications_now(
    request: Request,
    _principal: Principal = Depends(require_roles("admin")),
    service: NotificationService = Depends(get_notification_service),
) -> dict[str, Any]:
    broker = getattr(request.app.state, "event_broker", None)
    if broker is None:
        raise HTTPException(status_code=503, detail="Brak skonfigurowanego brokera.")
    queue_name = os.getenv("NOTIFICATIONS_QUEUE", "notifications.service.q")
    routing_key = os.getenv("REPORT_EVENTS_ROUTING_KEY", "report.*")

    def _handle_event(raw_event: dict[str, Any]) -> None:
        try:
            service.handle_broker_event(raw_event)
        except (ValueError, ValidationError) as exc:
            raise PermanentEventError(str(exc)) from exc

    try:
        broker.bind_queue(queue_name, routing_key)
        processed = broker.consume_available(queue_name, _handle_event)
    except BrokerUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail=f"Broker niedostępny: {exc}"
        ) from exc
    except EventHandlingError as exc:
        raise HTTPException(
            status_code=422, detail=f"Błąd przetwarzania zdarzenia: {exc}"
        ) from exc
    return {"processed": processed, "queue": queue_name}


@router.get("/departments/{department_id}")
async def get_department_reports(
    department_id: int,
    request: Request,
    principal: Principal = Depends(get_principal),
) -> dict[str, Any]:
    try:
        assert_department_access(principal, department_id)
    except ForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    eureka_client = getattr(request.app.state, "eureka_client", None)
    if eureka_client is None:
        raise HTTPException(status_code=503, detail="Brak klienta Eureka.")

    forward_headers = {
        name: value
        for name in ("Authorization", "X-API-Key")
        if (value := request.headers.get(name))
    }

    try:
        reports = await eureka_client.do_service(
            app_name="REPORT-SERVICE",
            service_path="/reports",
            headers=forward_headers,
            return_type="json",
            timeout=3,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Nie udało się połączyć z REPORT-SERVICE: {exc}",
        ) from exc

    dept_reports = [
        r
        for r in reports
        if isinstance(r, dict) and r.get("department_id") == department_id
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
