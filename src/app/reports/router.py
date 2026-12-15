import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.models import User
from app.config import settings
from app.database import get_db
from app.reports.models import ReportType
from app.reports.schemas import ReportTriggerResponse, StudentReportOut
from app.reports.service import ReportService
from app.reports.tasks import generate_daily_report, generate_weekly_report

router = APIRouter(tags=["reports"])


@router.get("/reports", response_model=list[StudentReportOut])
async def get_reports(
    report_type: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[StudentReportOut]:
    normalized_type: ReportType | None = None
    if report_type is not None:
        try:
            normalized_type = ReportType(report_type.upper())
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid report_type; expected DAILY or WEEKLY",
            ) from exc
    reports = await ReportService(db).get_user_reports(
        current_user.id, normalized_type
    )
    return [StudentReportOut.model_validate(report) for report in reports]


@router.post(
    "/internal/reports/trigger/{report_type}",
    response_model=ReportTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_report(
    report_type: str,
    x_cron_secret: str | None = Header(default=None, alias="X-Cron-Secret"),
) -> ReportTriggerResponse:
    if x_cron_secret is None or not secrets.compare_digest(
        x_cron_secret, settings.CRON_SECRET
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid cron secret",
        )

    try:
        normalized_type = ReportType(report_type.upper())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid report_type; expected DAILY or WEEKLY",
        ) from exc

    if normalized_type == ReportType.DAILY:
        result = generate_daily_report.delay()
    else:
        result = generate_weekly_report.delay()

    return ReportTriggerResponse(
        status="queued",
        report_type=normalized_type,
        task_id=result.id,
    )
