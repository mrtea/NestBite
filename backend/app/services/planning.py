"""Wochen anlegen und Datumslogik (Folgewoche Montag bis Sonntag)."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlmodel import Session, select

from ..models import DayPlan, WeekPlan
from .errors import DomainError


def today(tz: str) -> date:
    return datetime.now(ZoneInfo(tz)).date()


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def next_week_start(reference: date) -> date:
    """Montag der Folgewoche (geplant wird immer für die kommende Woche)."""
    return monday_of(reference) + timedelta(days=7)


def get_or_create_week(session: Session, week_start: date) -> WeekPlan:
    if week_start.weekday() != 0:
        raise DomainError("Eine Woche beginnt immer an einem Montag.")
    week = session.exec(select(WeekPlan).where(WeekPlan.week_start == week_start)).first()
    if week:
        return week
    week = WeekPlan(week_start=week_start)
    session.add(week)
    session.flush()
    for offset in range(7):
        session.add(DayPlan(week_id=week.id, date=week_start + timedelta(days=offset)))
    session.flush()
    return week


def week_days(session: Session, week: WeekPlan) -> list[DayPlan]:
    return list(
        session.exec(select(DayPlan).where(DayPlan.week_id == week.id).order_by(DayPlan.date))
    )
