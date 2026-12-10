from fastapi import Request

from app.repositories.interfaces import ReportRepository
from app.services.report_service import NotificationHook, ReportService


def get_report_repository(request: Request) -> ReportRepository:
    return request.app.state.report_repository


def get_notification_hook(request: Request) -> NotificationHook | None:
    return getattr(request.app.state, "notification_hook", None)


def get_report_service(request: Request) -> ReportService:
    repository = get_report_repository(request)
    notify = get_notification_hook(request)
    return ReportService(repository=repository, notify=notify)