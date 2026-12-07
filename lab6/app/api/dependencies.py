from fastapi import Request

from app.cache import JsonCache
from app.repositories.interfaces import ReportRepository
from app.services.report_service import NotificationHook, ReportService


def get_report_repository(request: Request) -> ReportRepository:
    return request.app.state.report_repository


def get_report_cache(request: Request) -> JsonCache | None:
    return getattr(request.app.state, "cache", None)


def get_notification_hook(request: Request) -> NotificationHook | None:
    return getattr(request.app.state, "notification_hook", None)


def get_report_service(request: Request) -> ReportService:
    return ReportService(
        repository=get_report_repository(request),
        cache=get_report_cache(request),
        notify=get_notification_hook(request),
    )