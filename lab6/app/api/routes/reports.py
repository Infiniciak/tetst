from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.dependencies import get_report_service
from app.schemas.report import Report, ReportCreate, ReportStatusUpdate
from app.services.report_service import (
    DuplicateReportError,
    ReportNotFoundError,
    ReportService,
)

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("", response_model=list[Report])
def list_reports(
    service: ReportService = Depends(get_report_service),
) -> list[Report]:
    return service.get_all_reports()


@router.get("/{report_id}", response_model=Report)
def get_report(
    report_id: int,
    service: ReportService = Depends(get_report_service),
) -> Report:
    try:
        return service.get_report(report_id)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("", response_model=Report, status_code=status.HTTP_201_CREATED)
def create_report(
    payload: ReportCreate,
    service: ReportService = Depends(get_report_service),
) -> Report:
    if payload.report_type.strip().lower() == "forbidden":
        raise HTTPException(
            status_code=409,
            detail="Typ zgłoszenia 'forbidden' jest niedozwolony.",
        )
    
    try:
        return service.create_report(payload)
    except DuplicateReportError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.patch("/{report_id}/status", response_model=Report)
def update_report_status(
    report_id: int,
    payload: ReportStatusUpdate,
    service: ReportService = Depends(get_report_service),
) -> Report:
    try:
        return service.update_status(report_id, payload.status)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(
    report_id: int,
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
    service: ReportService = Depends(get_report_service),
) -> dict[str, Any]:
    try:
        report = service.get_report(report_id)
    except ReportNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    eureka_client = getattr(request.app.state, "eureka_client", None)
    if eureka_client is None:
        raise HTTPException(
            status_code=503,
            detail="Nie udało się połączyć z NOTIFICATION-SERVICE: brak klienta Eureka.",
        )

    try:
        notifications_data = await eureka_client.do_service(
            app_name="NOTIFICATION-SERVICE",
            service_path="/notifications",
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