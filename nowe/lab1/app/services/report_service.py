import logging
from typing import Callable

from app.repositories.interfaces import ReportRepository
from app.schemas.report import Report, ReportCreate, ReportStatus

logger = logging.getLogger(__name__)

NotificationHook = Callable[[str, Report], None]


class DuplicateReportError(Exception):
    pass


class ReportNotFoundError(Exception):
    pass


class ReportService:
    def __init__(
        self,
        repository: ReportRepository,
        notify: NotificationHook | None = None,
    ) -> None:
        self._repository = repository
        self._notify = notify

    def _emit_notification(self, event_type: str, report: Report) -> None:
        if self._notify is None:
            return
        try:
            self._notify(event_type, report)
        except Exception:
            logger.warning(
                "Nie udało się wysłać powiadomienia %s dla report_id=%s",
                event_type,
                report.id,
                exc_info=True,
            )

    def get_all_reports(self) -> list[Report]:
        return self._repository.all()

    def get_report(self, report_id: int) -> Report:
        report = self._repository.get(report_id)
        if report is None:
            raise ReportNotFoundError("Zgłoszenie nie zostało znalezione.")
        return report

    def create_report(self, data: ReportCreate) -> Report:
        if self._repository.find_by_desc(data.description) is not None:
            raise DuplicateReportError("Zgłoszenie z takim opisem już istnieje.")

        created = self._repository.add(data)
        self._emit_notification("report.created", created)
        return created

    def update_status(self, report_id: int, status: ReportStatus) -> Report:
        updated = self._repository.update_status(report_id, status)
        if updated is None:
            raise ReportNotFoundError("Zgłoszenie nie zostało znalezione.")

        self._emit_notification("report.status_changed", updated)
        return updated

    def delete_report(self, report_id: int) -> None:
        report = self._repository.get(report_id)
        deleted = self._repository.delete(report_id)
        if not deleted:
            raise ReportNotFoundError("Zgłoszenie nie zostało znalezione.")

        if report is not None:
            self._emit_notification("report.deleted", report)