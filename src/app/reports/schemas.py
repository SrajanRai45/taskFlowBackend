import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from app.reports.models import ReportType


class StudentReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    report_type: ReportType
    period_start: date
    period_end: date
    total_focus_seconds: int
    tasks_completed: int
    eisenhower_breakdown: dict[str, int]
    generated_at: datetime


class ReportTriggerResponse(BaseModel):
    status: str
    report_type: ReportType
    task_id: str | None = None
