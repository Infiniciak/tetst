import pytest

from app.repositories.report_repository import InMemoryReportRepository
from app.schemas.report import ReportCreate
from app.services.report_service import (
    DuplicateReportError,
    ReportNotFoundError,
    ReportService,
)


def sample_report(description: str = "Drukarka jest offline") -> ReportCreate:
    return ReportCreate(
        department_id=1,
        reported_by="Alicja",
        report_type="Hardware",
        description=description,
    )


def test_service_creates_report_with_department_and_default_status() -> None:
    service = ReportService(InMemoryReportRepository())

    report = service.create_report(sample_report())

    assert report.id == 1
    assert report.department_id == 1
    assert report.description == "Drukarka jest offline"
    assert report.status == "unsolved"
    assert service.get_report(report.id) == report


def test_service_rejects_duplicate_without_adding_second_report() -> None:
    events: list[tuple[str, int]] = []
    service = ReportService(
        InMemoryReportRepository(),
        notify=lambda event_type, report: events.append((event_type, report.id)),
    )
    first = service.create_report(sample_report())

    with pytest.raises(DuplicateReportError):
        service.create_report(sample_report())

    assert len(service.get_all_reports()) == 1
    assert events == [("report.created", first.id)]


def test_service_updates_report_status_and_emits_notification() -> None:
    events: list[tuple[str, int, str]] = []
    service = ReportService(
        InMemoryReportRepository(),
        notify=lambda event_type, report: events.append(
            (event_type, report.id, report.status)
        ),
    )
    report = service.create_report(sample_report())

    updated = service.update_status(report.id, "during")

    assert updated.status == "during"
    assert service.get_report(report.id).status == "during"
    assert events == [
        ("report.created", report.id, "unsolved"),
        ("report.status_changed", report.id, "during"),
    ]


def test_service_raises_when_report_does_not_exist() -> None:
    service = ReportService(InMemoryReportRepository())

    with pytest.raises(ReportNotFoundError):
        service.get_report(123)

    with pytest.raises(ReportNotFoundError):
        service.update_status(123, "solved")


def test_service_deletes_report_and_emits_notification() -> None:
    events: list[tuple[str, int]] = []
    service = ReportService(
        InMemoryReportRepository(),
        notify=lambda event_type, report: events.append((event_type, report.id)),
    )
    report = service.create_report(sample_report())

    service.delete_report(report.id)

    with pytest.raises(ReportNotFoundError):
        service.get_report(report.id)

    assert events == [
        ("report.created", report.id),
        ("report.deleted", report.id),
    ]


def test_service_ignores_notification_hook_errors() -> None:
    def failing_notify(event_type: str, report) -> None:
        raise RuntimeError("Błąd wysyłki powiadomienia")

    service = ReportService(InMemoryReportRepository(), notify=failing_notify)

    report = service.create_report(sample_report())

    assert report.id == 1
    assert len(service.get_all_reports()) == 1