"""Wochenplan, Tage, Vorschläge, Abstimmung, Veto und Fixieren."""

from datetime import date

from fastapi import APIRouter, HTTPException

from ..deps import DB, CurrentUser, Parent, SettingsDep
from ..models import User, WeekPlan
from ..schemas import (
    AutoDecideOut,
    DayPatch,
    DecideIn,
    FixWeekOut,
    NominateIn,
    VetoIn,
    VoteIn,
    WeekOut,
)
from ..services import voting
from ..services.limits import Limits
from ..services.planning import get_or_create_week, monday_of, next_week_start, today
from .presenters import week_out

router = APIRouter(tags=["weeks"])


def _week(session, week_id: int) -> WeekPlan:
    week = session.get(WeekPlan, week_id)
    if not week:
        raise HTTPException(status_code=404, detail="Woche nicht gefunden.")
    return week


def _respond(session, week_id: int, user: User, settings) -> WeekOut:
    session.commit()
    return week_out(session, _week(session, week_id), user, Limits.from_settings(settings))


# --------------------------------------------------------------------------- weeks
@router.get("/weeks", response_model=WeekOut)
def get_week(session: DB, user: CurrentUser, settings: SettingsDep, start: date | None = None):
    """Woche ab `start` (ein beliebiger Tag wird auf Montag gerundet).
    Ohne Angabe: die Folgewoche, für die geplant wird."""
    week_start = monday_of(start) if start else next_week_start(today(settings.tz))
    week = get_or_create_week(session, week_start)
    return _respond(session, week.id, user, settings)


@router.post("/weeks/{week_id}/auto-decide", response_model=AutoDecideOut)
def auto_decide(week_id: int, session: DB, parent: Parent, settings: SettingsDep):
    result = voting.auto_decide_week(
        session, _week(session, week_id), parent, Limits.from_settings(settings)
    )
    session.commit()
    return AutoDecideOut(**result)


@router.post("/weeks/{week_id}/fix", response_model=FixWeekOut)
def fix_week(week_id: int, session: DB, parent: Parent, settings: SettingsDep):
    warnings = voting.fix_week(session, _week(session, week_id), parent)
    return FixWeekOut(week=_respond(session, week_id, parent, settings), warnings=warnings)


@router.post("/weeks/{week_id}/reopen", response_model=WeekOut)
def reopen_week(week_id: int, session: DB, parent: Parent, settings: SettingsDep):
    voting.reopen_week(session, _week(session, week_id))
    return _respond(session, week_id, parent, settings)


# --------------------------------------------------------------------------- days
@router.patch("/days/{day_id}", response_model=WeekOut)
def patch_day(day_id: int, body: DayPatch, session: DB, parent: Parent, settings: SettingsDep):
    day = voting.get_day(session, day_id)
    day.note = body.note.strip()
    session.add(day)
    return _respond(session, day.week_id, parent, settings)


@router.post("/days/{day_id}/proposals", response_model=WeekOut, status_code=201)
def nominate(day_id: int, body: NominateIn, session: DB, user: CurrentUser, settings: SettingsDep):
    day = voting.get_day(session, day_id)
    voting.nominate(session, day, body.recipe_id, user, Limits.from_settings(settings))
    return _respond(session, day.week_id, user, settings)


@router.post("/days/{day_id}/decide", response_model=WeekOut)
def decide(day_id: int, body: DecideIn, session: DB, parent: Parent, settings: SettingsDep):
    day = voting.get_day(session, day_id)
    voting.decide_day(
        session, day, parent, Limits.from_settings(settings), body.proposal_id
    )
    return _respond(session, day.week_id, parent, settings)


@router.post("/days/{day_id}/reopen", response_model=WeekOut)
def reopen_day(day_id: int, session: DB, parent: Parent, settings: SettingsDep):
    day = voting.get_day(session, day_id)
    voting.reopen_day(session, day)
    return _respond(session, day.week_id, parent, settings)


# --------------------------------------------------------------------------- proposals
@router.delete("/proposals/{proposal_id}", response_model=WeekOut)
def remove_proposal(proposal_id: int, session: DB, user: CurrentUser, settings: SettingsDep):
    proposal, day = voting.get_proposal(session, proposal_id)
    voting.remove_proposal(session, proposal, day, user)
    return _respond(session, day.week_id, user, settings)


@router.put("/proposals/{proposal_id}/vote", response_model=WeekOut)
def vote(proposal_id: int, body: VoteIn, session: DB, user: CurrentUser, settings: SettingsDep):
    proposal, day = voting.get_proposal(session, proposal_id)
    voting.set_vote(session, proposal, day, user, body.kind)
    return _respond(session, day.week_id, user, settings)


@router.post("/proposals/{proposal_id}/veto", response_model=WeekOut)
def veto(proposal_id: int, body: VetoIn, session: DB, parent: Parent, settings: SettingsDep):
    proposal, day = voting.get_proposal(session, proposal_id)
    voting.veto(session, proposal, day, parent, body.reason)
    return _respond(session, day.week_id, parent, settings)


@router.delete("/proposals/{proposal_id}/veto", response_model=WeekOut)
def lift_veto(proposal_id: int, session: DB, parent: Parent, settings: SettingsDep):
    proposal, day = voting.get_proposal(session, proposal_id)
    voting.lift_veto(session, proposal, day)
    return _respond(session, day.week_id, parent, settings)
