from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from sqlalchemy import select
from app.models_db import ReportCommentRow
from app.schemas.report import ReportComment, ReportCommentCreate

from app.api.dependencies import get_report_service
from app.core.security import (
    ForbiddenError,
    Principal,
    assert_department_access,
    get_principal,
    require_roles,
)
from app.schemas.report import Report, ReportCreate, ReportStatusUpdate
from app.services.report_service import (
    DuplicateReportError,
    InvalidStatusTransitionError,
    ReportNotFoundError,
    ReportService,
)

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("", response_model=list[Report])
def list_reports(
    principal: Principal = Depends(get_principal),
    service: ReportService = Depends(get_report_service),
) -> list[Report]:
    reports = service.get_all_reports()
    if principal.role == "admin":
        return reports
    return [r for r in reports if r.department_id == principal.department_id]


@router.get("/{report_id}", response_model=Report)
def get_report(
    report_id: int,
    principal: Principal = Depends(get_principal),
    service: ReportService = Depends(get_report_service),
) -> Report:
    try:
        report = service.get_report(report_id)
        assert_department_access(principal, report.department_id)
        return report
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("", response_model=Report, status_code=status.HTTP_201_CREATED)
def create_report(
    payload: ReportCreate,
    principal: Principal = Depends(require_roles("reporter", "tech", "admin")),
    service: ReportService = Depends(get_report_service),
) -> Report:
    if payload.report_type == "forbidden":
        raise HTTPException(
            status_code=409,
            detail="Typ zgłoszenia 'forbidden' jest niedozwolony.",
        )

    try:
        assert_department_access(principal, payload.department_id)
        safe_payload = payload.model_copy(update={"reported_by": principal.subject})
        return service.create_report(safe_payload)
    except ForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except DuplicateReportError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.patch("/{report_id}/status", response_model=Report)
def update_report_status(
    report_id: int,
    payload: ReportStatusUpdate,
    principal: Principal = Depends(require_roles("tech", "admin")),
    service: ReportService = Depends(get_report_service),
) -> Report:
    try:
        current = service.get_report(report_id)
        assert_department_access(principal, current.department_id)
        return service.update_status(
            report_id,
            payload.status,
            actor=principal.subject,
            is_admin=(principal.role == "admin"),
        )
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except InvalidStatusTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(
    report_id: int,
    _principal: Principal = Depends(require_roles("admin")),
    service: ReportService = Depends(get_report_service),
) -> Response:
    try:
        service.delete_report(report_id)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{report_id}/notifications")
async def get_report_notification_info(
    report_id: int,
    request: Request,
    principal: Principal = Depends(get_principal),
    service: ReportService = Depends(get_report_service),
) -> dict[str, Any]:
    try:
        report = service.get_report(report_id)
        assert_department_access(principal, report.department_id)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    eureka_client = getattr(request.app.state, "eureka_client", None)
    if eureka_client is None:
        raise HTTPException(
            status_code=503,
            detail="Nie udało się połączyć z NOTIFICATION-SERVICE: brak klienta Eureka.",
        )

    forward_headers = {
        name: value
        for name in ("Authorization", "X-API-Key")
        if (value := request.headers.get(name))
    }

    try:
        notifications_data = await eureka_client.do_service(
            app_name="NOTIFICATION-SERVICE",
            service_path="/notifications",
            headers=forward_headers,
            return_type="json",
            timeout=3,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Nie udało się połączyć z NOTIFICATION-SERVICE: {exc}",
        ) from exc

    matched = [
        item
        for item in notifications_data
        if isinstance(item, dict) and item.get("report_id") == report.id
    ]
    return {
        "report_id": report.id,
        "notifications": matched,
    }

@router.get("/{report_id}/comments", response_model=list[ReportComment])
def list_report_comments(
    report_id: int,
    principal: Principal = Depends(get_principal),
    service: ReportService = Depends(get_report_service),
) -> list[ReportComment]:
    try:
        report = service.get_report(report_id)
        assert_department_access(principal, report.department_id)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    with service._repository.sessions() as db:
        rows = db.scalars(
            select(ReportCommentRow)
            .where(ReportCommentRow.report_id == report_id)
            .order_by(ReportCommentRow.id.asc())
        ).all()
        return [ReportComment.model_validate(row) for row in rows]

@router.post(
    "/{report_id}/comments",
    response_model=ReportComment,
    status_code=status.HTTP_201_CREATED,
)
def add_report_comment(
    report_id: int,
    payload: ReportCommentCreate,
    principal: Principal = Depends(require_roles("reporter", "tech", "admin")),
    service: ReportService = Depends(get_report_service),
) -> ReportComment:
    try:
        report = service.get_report(report_id)
        assert_department_access(principal, report.department_id)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if report.status == "solved":
        raise HTTPException(
            status_code=409,
            detail="Nie można komentować zamkniętego zgłoszenia.",
        )

    with service._repository.sessions.begin() as db:
        row = ReportCommentRow(
            report_id=report_id,
            author=principal.subject,
            body=payload.body,
        )
        db.add(row)
        db.flush()
        return ReportComment.model_validate(row)