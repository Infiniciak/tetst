from collections.abc import Callable
import logging

from app.cache import JsonCache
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
        cache: JsonCache | None = None,
        notify: NotificationHook | None = None,
    ) -> None:
        self._repository = repository
        self._cache = cache
        self._notify = notify

    def _emit(self, event_type: str, report: Report) -> None:
        if self._notify is None:
            return
        try:
            self._notify(event_type, report)
        except Exception:
            logger.warning(
                "Nie udało się obsłużyć powiadomienia %s dla zgłoszenia %s.",
                event_type,
                report.id,
                exc_info=True,
            )

    def get_all_reports(self) -> list[Report]:
        return self._repository.all()

    def get_report(self, report_id: int) -> Report:
        if self._cache is not None:
            cached_data, state = self._cache.get(report_id)
            if state == "HIT" and cached_data is not None:
                logger.info("Cache HIT dla zgłoszenia id=%s", report_id)
                return Report.model_validate(cached_data)
            logger.info("Cache %s dla zgłoszenia id=%s", state, report_id)

        report = self._repository.get(report_id)
        if report is None:
            raise ReportNotFoundError(
                f"Zgłoszenie o id {report_id} nie zostało znalezione."
            )

        if self._cache is not None:
            self._cache.put(report_id, report.model_dump())

        return report

    def create_report(self, data: ReportCreate) -> Report:
        if self._repository.find_by_desc(data.description) is not None:
            raise DuplicateReportError(
                "Zgłoszenie z takim opisem już istnieje."
            )
        try:
            created = self._repository.add(data)
        except ValueError as exc:
            raise DuplicateReportError(str(exc)) from exc

        if self._cache is not None:
            self._cache.put(created.id, created.model_dump())

        self._emit("report.created", created)
        return created

    def update_status(self, report_id: int, status: ReportStatus) -> Report:
        updated = self._repository.update_status(report_id, status)
        if updated is None:
            raise ReportNotFoundError(
                f"Zgłoszenie o id {report_id} nie zostało znalezione."
            )

        if self._cache is not None:
            self._cache.delete(report_id)

        self._emit("report.status_changed", updated)
        return updated

    def delete_report(self, report_id: int) -> None:
        existing = self._repository.get(report_id)
        if existing is None:
            raise ReportNotFoundError(
                f"Zgłoszenie o id {report_id} nie zostało znalezione."
            )

        deleted = self._repository.delete(report_id)
        if not deleted:
            raise ReportNotFoundError(
                f"Zgłoszenie o id {report_id} nie zostało znalezione."
            )

        if self._cache is not None:
            self._cache.delete(report_id)

        self._emit("report.deleted", existing)