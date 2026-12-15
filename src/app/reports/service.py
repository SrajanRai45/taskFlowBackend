import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.reports.models import ReportType, StudentReport


class ReportService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_user_reports(
        self,
        user_id: uuid.UUID,
        report_type: str | ReportType | None = None,
    ) -> list[StudentReport]:
        stmt = select(StudentReport).where(StudentReport.user_id == user_id)
        if report_type is not None:
            try:
                normalized = (
                    report_type
                    if isinstance(report_type, ReportType)
                    else ReportType(str(report_type).upper())
                )
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid report_type; expected DAILY or WEEKLY",
                ) from exc
            stmt = stmt.where(StudentReport.report_type == normalized)
        stmt = stmt.order_by(
            StudentReport.period_start.desc(), StudentReport.generated_at.desc()
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
