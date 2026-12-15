from typing import Protocol

from app.schemas.report import Report, ReportCreate, ReportStatus


class ReportRepository(Protocol):
    def all(self) -> list[Report]: ...

    def get(self, report_id: int) -> Report | None: ...

    def find_by_desc(self, description: str) -> Report | None: ...

    def add(self, data: ReportCreate) -> Report: ...

    def update_status(
        self,
        report_id: int,
        status: ReportStatus,
        actor: str | None = None,
    ) -> Report | None: ...

    def delete(self, report_id: int) -> bool: ...
