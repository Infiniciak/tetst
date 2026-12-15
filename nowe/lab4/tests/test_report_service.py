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


def test_service_creates_report() -> None:
    events: list[tuple[str, int, str]] = []
    service = ReportService(
        InMemoryReportRepository(),
        notify=lambda event_type, report: events.append(
            (event_type, report.id, report.status)
        ),
    )

    report = service.create_report(sample_report())

    assert report.id == 1
    assert report.department_id == 1
    assert report.status == "unsolved"
    assert report.assigned_to is None
    assert report.description == "Drukarka jest offline"
    assert service.get_report(report.id) == report
    assert events == [("report.created", report.id, "unsolved")]


def test_service_rejects_duplicate_without_adding_second_report() -> None:
    events: list[tuple[str, int]] = []
    repository = InMemoryReportRepository()
    service = ReportService(
        repository,
        notify=lambda event_type, report: events.append((event_type, report.id)),
    )
    first = service.create_report(sample_report())

    with pytest.raises(DuplicateReportError):
        service.create_report(sample_report())

    assert len(service.get_all_reports()) == 1
    assert events == [("report.created", first.id)]


def test_service_updates_status_and_emits_notification() -> None:
    events: list[tuple[str, int, str]] = []
    service = ReportService(
        InMemoryReportRepository(),
        notify=lambda event_type, report: events.append(
            (event_type, report.id, report.status)
        ),
    )
    report = service.create_report(sample_report())

    updated = service.update_status(report.id, "during", actor="marek")

    assert updated.status == "during"
    assert updated.assigned_to == "marek"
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
        service.update_status(123, "during", actor="marek")


def test_service_deletes_report() -> None:
    events: list[tuple[str, int]] = []
    repository = InMemoryReportRepository()
    service = ReportService(
        repository,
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
