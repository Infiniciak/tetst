from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

EventType = Literal["report.created", "report.status_changed", "report.deleted"]
ReportStatus = Literal["unsolved", "during", "solved"]
NotificationPriority = Literal["high", "normal", "low"]

EVENT_PRIORITY: dict[EventType, NotificationPriority] = {
    "report.created": "high",
    "report.status_changed": "normal",
    "report.deleted": "low",
}


class NotificationEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    event_id: UUID
    event_type: EventType
    report_id: int = Field(gt=0)
    department_id: int = Field(gt=0)
    previous_status: ReportStatus | None = None
    status: ReportStatus
    message: str = Field(min_length=1, max_length=1000)
    occurred_at: datetime

    @model_validator(mode="after")
    def validate_event_envelope(self) -> "NotificationEventIn":
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at musi zawierać strefę czasową")

        if self.event_type == "report.created" and self.previous_status is not None:
            raise ValueError("report.created nie może mieć previous_status")

        if self.event_type == "report.status_changed":
            if self.previous_status is None:
                raise ValueError("report.status_changed wymaga previous_status")
            if self.previous_status == self.status:
                raise ValueError("Nowy status musi różnić się od poprzedniego")

        return self


class NotificationRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: str | None = None
    received_at: datetime
    occurred_at: datetime | None = None
    event_type: EventType
    priority: NotificationPriority = "normal"
    report_id: int
    department_id: int
    previous_status: ReportStatus | None = None
    status: ReportStatus
    message: str
    is_read: bool = False
    acknowledged_by: str | None = None
    acknowledged_at: datetime | None = None
