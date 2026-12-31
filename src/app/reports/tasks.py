import asyncio
import uuid
from datetime import date, datetime, time, timedelta, timezone

from celery import Celery
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.models import User
from app.config import settings
from app.reports.models import ReportType, StudentReport
from app.tasks.models import EisenhowerTag, Task
from app.timers.models import TimerLog

celery_app = Celery("taskflow", broker=settings.CELERY_BROKER_URL)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
)


def get_report_period(
    report_type: ReportType, reference_date: date | None = None
) -> tuple[date, date]:
    """Return the completed period to aggregate for a report run.

    Scheduled triggers run just after midnight UTC, so daily reports cover the
    previous UTC day and weekly reports cover the previous ISO week (Mon-Sun).
    """
    today = reference_date or datetime.now(timezone.utc).date()
    if report_type == ReportType.DAILY:
        previous_day = today - timedelta(days=1)
        return previous_day, previous_day
    current_week_start = today - timedelta(days=today.weekday())
    period_start = current_week_start - timedelta(days=7)
    period_end = current_week_start - timedelta(days=1)
    return period_start, period_end


async def aggregate_reports(report_type: ReportType) -> int:
    period_start, period_end = get_report_period(report_type)
    start_dt = datetime.combine(period_start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(
        period_end + timedelta(days=1), time.min, tzinfo=timezone.utc
    )

    engine = create_async_engine(settings.DATABASE_URL)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as session:
            user_ids = list((await session.execute(select(User.id))).scalars().all())

            focus_rows = await session.execute(
                select(
                    TimerLog.user_id,
                    func.coalesce(func.sum(TimerLog.duration_seconds), 0),
                )
                .where(TimerLog.started_at >= start_dt, TimerLog.started_at < end_dt)
                .group_by(TimerLog.user_id)
            )
            focus_by_user: dict[uuid.UUID, int] = {
                user_id: int(total_seconds)
                for user_id, total_seconds in focus_rows.all()
            }

            task_rows = await session.execute(
                select(Task).where(Task.created_at >= start_dt, Task.created_at < end_dt)
            )
            tasks = list(task_rows.scalars().all())
            completed_by_user: dict[uuid.UUID, int] = {}
            breakdown_by_user: dict[uuid.UUID, dict[str, int]] = {}
            for task in tasks:
                counts = breakdown_by_user.setdefault(
                    task.user_id, {tag.value: 0 for tag in EisenhowerTag}
                )
                tag_value = (
                    task.eisenhower_tag.value
                    if isinstance(task.eisenhower_tag, EisenhowerTag)
                    else str(task.eisenhower_tag)
                )
                counts[tag_value] = counts.get(tag_value, 0) + 1
                if task.is_completed:
                    completed_by_user[task.user_id] = (
                        completed_by_user.get(task.user_id, 0) + 1
                    )

            now = datetime.now(timezone.utc)
            for user_id in user_ids:
                breakdown = breakdown_by_user.get(
                    user_id, {tag.value: 0 for tag in EisenhowerTag}
                )
                values = {
                    "user_id": user_id,
                    "report_type": report_type,
                    "period_start": period_start,
                    "period_end": period_end,
                    "total_focus_seconds": focus_by_user.get(user_id, 0),
                    "tasks_completed": completed_by_user.get(user_id, 0),
                    "eisenhower_breakdown": breakdown,
                    "generated_at": now,
                }
                statement = (
                    pg_insert(StudentReport)
                    .values(**values)
                    .on_conflict_do_update(
                        index_elements=["user_id", "report_type", "period_start"],
                        set_={
                            "period_end": values["period_end"],
                            "total_focus_seconds": values["total_focus_seconds"],
                            "tasks_completed": values["tasks_completed"],
                            "eisenhower_breakdown": values["eisenhower_breakdown"],
                            "generated_at": values["generated_at"],
                        },
                    )
                )
                await session.execute(statement)

            await session.commit()
            return len(user_ids)
    finally:
        await engine.dispose()


@celery_app.task(name="reports.generate_daily_report")
def generate_daily_report() -> int:
    return asyncio.run(aggregate_reports(ReportType.DAILY))


@celery_app.task(name="reports.generate_weekly_report")
def generate_weekly_report() -> int:
    return asyncio.run(aggregate_reports(ReportType.WEEKLY))
