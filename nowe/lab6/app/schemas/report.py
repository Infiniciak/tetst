import re
from typing import Literal
import unicodedata
from pydantic import BaseModel, ConfigDict, Field, field_validator
from datetime import datetime


ReportStatus = Literal["unsolved", "during", "solved"]

ALLOWED_TRANSITIONS: dict[ReportStatus, set[ReportStatus]] = {
    "unsolved": {"during"},
    "during": {"solved", "unsolved"},
    "solved": set(),
}


def assert_transition(current: ReportStatus, target: ReportStatus) -> None:
    if target not in ALLOWED_TRANSITIONS[current]:
        raise ValueError(f"Nie można zmienić statusu z '{current}' na '{target}'")


def normalize_dedup_text(text: str) -> str:
    ascii_text = (
        unicodedata.normalize("NFKD", text)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    cleaned = re.sub(r"[^a-z0-9]+", " ", ascii_text)
    return " ".join(cleaned.split())


class ReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    department_id: int = Field(gt=0, description="ID działu przypisanego do zgłoszenia")
    reported_by: str = Field(min_length=1, max_length=120)
    report_type: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=1000)

    @field_validator("report_type")
    @classmethod
    def normalize_report_type(cls, value: str) -> str:
        return value.lower()


class ReportStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: ReportStatus


class Report(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(gt=0)
    department_id: int = Field(gt=0)
    reported_by: str = Field(min_length=1)
    report_type: str = Field(min_length=1)
    description: str = Field(min_length=1)
    status: ReportStatus = "unsolved"
    assigned_to: str | None = None

class ReportCommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    body: str = Field(min_length=1, max_length=1000)

class ReportComment(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    report_id: int
    author: str
    body: str
    created_at: datetime
