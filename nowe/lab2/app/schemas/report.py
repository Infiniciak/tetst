from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ReportStatus = Literal["unsolved", "during", "solved"]


class ReportCreate(BaseModel):
    department_id: int = Field(gt=0, description="ID działu przypisanego do zgłoszenia")
    reported_by: str = Field(min_length=1, max_length=120, strip_whitespace=True)
    report_type: str = Field(min_length=1, max_length=60, strip_whitespace=True)
    description: str = Field(min_length=1, max_length=1000, strip_whitespace=True)


class ReportStatusUpdate(BaseModel):
    status: ReportStatus


class Report(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(gt=0)
    department_id: int = Field(gt=0)
    reported_by: str = Field(min_length=1)
    report_type: str = Field(min_length=1)
    description: str = Field(min_length=1)
    status: ReportStatus = "unsolved"