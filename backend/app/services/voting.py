"""Vorschläge, Abstimmung, Veto und Fixieren von Tagen und Wochen.

Regeln:
- Jede Person hat pro Vorschlag eine Stimme: "up" (1 Punkt) oder
  "favorite" (2 Punkte). Pro Tag gibt es höchstens einen Favoriten je Person;
  ein neuer Favorit stuft den alten zu "up" herab.
- Wer etwas vorschlägt, stimmt automatisch mit "up" dafür.
- Ein Veto (nur Eltern) nimmt einen Vorschlag aus der Wertung.
- Eindeutiger Spitzenreiter -> Tag kann per Mehrheit fixiert werden.
  Gleichstand an der Spitze (Patt) -> ein Elternteil muss entscheiden.
- Eltern dürfen jederzeit einen anderen (nicht gesperrten) Vorschlag wählen.
- Die Einkaufsliste wächst mit jedem fixierten Tag (siehe aggregation.py).
- Die Woche lässt sich erst fixieren, wenn alle 7 Tage fixiert sind.
- Grenzen gegen „jeden Tag Sushi“ (Budget, Abwechslung, Kontingent) stehen
  in limits.py; sie gelten für Kinder und für Mehrheitsentscheidungen.
"""

from dataclasses import dataclass

from sqlmodel import Session, col, select

from ..models import (
    DayPlan,
    DayStatus,
    Decision,
    OrderStatus,
    Proposal,
    Recipe,
    RecipeIngredient,
    RecipeStatus,
    Role,
    User,
    Vote,
    VoteKind,
    WeekPlan,
    WeekStatus,
    utcnow,
)
from . import ordering
from .aggregation import rebuild_shopping_list
from .errors import Conflict, DomainError, Forbidden, NotFound
from .limits import Limits, check_nomination, majority_block, week_usage
from .planning import week_days

POINTS = {VoteKind.UP: 1, VoteKind.FAVORITE: 2}


@dataclass
class ProposalScore:
    proposal: Proposal
    score: int
    ups: int
    favorites: int


# --------------------------------------------------------------------------- helpers


def _week_of(session: Session, day: DayPlan) -> WeekPlan:
    week = session.get(WeekPlan, day.week_id)
    assert week is not None
    return week


def _require_planning(session: Session, day: DayPlan) -> WeekPlan:
    week = _week_of(session, day)
    if week.status != WeekStatus.PLANNING:
        raise Conflict("Die Woche ist bereits fixiert. Ein Elternteil kann sie wieder öffnen.")
    return week


def _require_open_day(session: Session, day: DayPlan) -> None:
    _require_planning(session, day)
    if ordering.get_order(session, day.id):
        raise Conflict("Das ist ein Bestelltag, hier wird nicht gekocht.")
    if day.chosen_proposal_id is not None:
        raise Conflict("Dieser Tag ist schon fixiert.")


def day_proposals(session: Session, day: DayPlan) -> list[Proposal]:
    return list(
        session.exec(
            select(Proposal).where(Proposal.day_id == day.id).order_by(Proposal.created_at)
        )
    )


def day_status(day: DayPlan, proposal_count: int) -> DayStatus:
    if day.chosen_proposal_id is not None:
        return DayStatus.FIXED
    return DayStatus.VOTING if proposal_count else DayStatus.OPEN


def get_day(session: Session, day_id: int) -> DayPlan:
    day = session.get(DayPlan, day_id)
    if not day:
        raise NotFound("Tag nicht gefunden.")
    return day


def get_proposal(session: Session, proposal_id: int) -> tuple[Proposal, DayPlan]:
    proposal = session.get(Proposal, proposal_id)
    if not proposal:
        raise NotFound("Vorschlag nicht gefunden.")
    return proposal, get_day(session, proposal.day_id)


# --------------------------------------------------------------------------- proposals


def nominate(
    session: Session, day: DayPlan, recipe_id: int, user: User, limits: Limits
) -> Proposal:
    _require_open_day(session, day)
    recipe = session.get(Recipe, recipe_id)
    if not recipe or recipe.status == RecipeStatus.ARCHIVED:
        raise NotFound("Rezept nicht gefunden.")
    existing = session.exec(
        select(Proposal).where(Proposal.day_id == day.id, Proposal.recipe_id == recipe_id)
    ).first()
    if existing:
        raise Conflict("Dieses Gericht ist für den Tag schon vorgeschlagen.")
    check_nomination(session, limits, day, recipe, user)
    proposal = Proposal(day_id=day.id, recipe_id=recipe_id, proposed_by=user.id)
    session.add(proposal)
    session.flush()
    session.add(Vote(proposal_id=proposal.id, user_id=user.id, kind=VoteKind.UP))
    session.flush()
    return proposal


def remove_proposal(session: Session, proposal: Proposal, day: DayPlan, user: User) -> None:
    _require_open_day(session, day)
    if user.role != Role.PARENT and proposal.proposed_by != user.id:
        raise Forbidden("Nur eigene Vorschläge können zurückgezogen werden.")
    session.delete(proposal)
    session.flush()


def set_vote(
    session: Session, proposal: Proposal, day: DayPlan, user: User, kind: VoteKind | None
) -> None:
    _require_open_day(session, day)
    if proposal.vetoed:
        raise Conflict("Für einen Vorschlag mit Veto kann nicht abgestimmt werden.")

    vote = session.exec(
        select(Vote).where(Vote.proposal_id == proposal.id, Vote.user_id == user.id)
    ).first()
    if kind is None:
        if vote:
            session.delete(vote)
        session.flush()
        return

    if kind == VoteKind.FAVORITE:
        # Höchstens ein Favorit pro Person und Tag
        other_ids = [p.id for p in day_proposals(session, day) if p.id != proposal.id]
        if other_ids:
            for fav in session.exec(
                select(Vote).where(
                    Vote.user_id == user.id,
                    Vote.kind == VoteKind.FAVORITE,
                    col(Vote.proposal_id).in_(other_ids),
                )
            ):
                fav.kind = VoteKind.UP
                session.add(fav)

    if vote:
        vote.kind = kind
    else:
        vote = Vote(proposal_id=proposal.id, user_id=user.id, kind=kind)
    session.add(vote)
    session.flush()


# --------------------------------------------------------------------------- veto


def veto(session: Session, proposal: Proposal, day: DayPlan, parent: User, reason: str) -> None:
    _require_planning(session, day)
    proposal.vetoed = True
    proposal.vetoed_by = parent.id
    proposal.veto_reason = reason.strip()[:200]
    session.add(proposal)
    if day.chosen_proposal_id == proposal.id:
        _clear_decision(day)
        session.add(day)
    session.flush()


def lift_veto(session: Session, proposal: Proposal, day: DayPlan) -> None:
    _require_planning(session, day)
    proposal.vetoed = False
    proposal.vetoed_by = None
    proposal.veto_reason = ""
    session.add(proposal)
    session.flush()


# --------------------------------------------------------------------------- tally


def tally(session: Session, day: DayPlan) -> list[ProposalScore]:
    proposals = day_proposals(session, day)
    if not proposals:
        return []
    votes = session.exec(
        select(Vote).where(col(Vote.proposal_id).in_([p.id for p in proposals]))
    ).all()
    scores = []
    for p in proposals:
        pv = [v for v in votes if v.proposal_id == p.id]
        ups = sum(1 for v in pv if v.kind == VoteKind.UP)
        favs = sum(1 for v in pv if v.kind == VoteKind.FAVORITE)
        score = 0 if p.vetoed else ups * POINTS[VoteKind.UP] + favs * POINTS[VoteKind.FAVORITE]
        scores.append(ProposalScore(proposal=p, score=score, ups=ups, favorites=favs))
    scores.sort(key=lambda s: (s.proposal.vetoed, -s.score, s.proposal.created_at))
    return scores


def leaders(scores: list[ProposalScore]) -> list[Proposal]:
    """Nicht gesperrte Vorschläge mit der höchsten Punktzahl."""
    valid = [s for s in scores if not s.proposal.vetoed]
    if not valid:
        return []
    top = max(s.score for s in valid)
    return [s.proposal for s in valid if s.score == top]


# --------------------------------------------------------------------------- decisions


def _clear_decision(day: DayPlan) -> None:
    day.chosen_proposal_id = None
    day.decision = None
    day.decided_by = None
    day.decided_at = None


def _majority_block(session: Session, limits: Limits, day: DayPlan, proposal: Proposal) -> str | None:
    recipe = session.get(Recipe, proposal.recipe_id)
    assert recipe is not None
    return majority_block(limits, week_usage(session, day.week_id), day.id, recipe)


def decide_day(
    session: Session,
    day: DayPlan,
    parent: User,
    limits: Limits,
    proposal_id: int | None = None,
) -> DayPlan:
    """Fixiert einen Tag. Ohne proposal_id entscheidet die Mehrheit; bei Patt
    wird ein Conflict mit den Kandidaten ausgelöst. Verletzt der Sieger eine
    Grenze (limits.py), muss ein Elternteil ausdrücklich wählen."""
    _require_planning(session, day)
    top = leaders(tally(session, day))

    if proposal_id is None:
        if not top:
            raise Conflict("Für diesen Tag gibt es keinen gültigen Vorschlag.")
        if len(top) > 1:
            raise Conflict(
                "Patt: Mehrere Vorschläge haben gleich viele Punkte. Bitte entscheiden.",
                tie=[p.id for p in top],
            )
        chosen, decision = top[0], Decision.VOTES
        reason = _majority_block(session, limits, day, chosen)
        if reason:
            raise Conflict(
                f"{reason} Bitte ein Gericht mit „Nehmen“ auswählen.", blocked=[chosen.id]
            )
    else:
        chosen = session.get(Proposal, proposal_id)
        if not chosen or chosen.day_id != day.id:
            raise NotFound("Vorschlag gehört nicht zu diesem Tag.")
        if chosen.vetoed:
            raise Conflict("Ein Vorschlag mit Veto kann nicht gewählt werden.")
        top_ids = [p.id for p in top]
        if top_ids == [chosen.id]:
            decision = Decision.VOTES
        elif chosen.id in top_ids:
            decision = Decision.TIEBREAK
        else:
            decision = Decision.PARENT

    day.chosen_proposal_id = chosen.id
    day.decision = decision
    day.decided_by = parent.id
    day.decided_at = utcnow()
    session.add(day)
    session.flush()
    rebuild_shopping_list(session, _week_of(session, day))
    return day


def reopen_day(session: Session, day: DayPlan) -> None:
    _require_planning(session, day)
    _clear_decision(day)
    session.add(day)
    session.flush()
    rebuild_shopping_list(session, _week_of(session, day))


def auto_decide_week(
    session: Session, week: WeekPlan, parent: User, limits: Limits
) -> dict[str, list[int]]:
    """Fixiert alle Tage mit eindeutigem Ergebnis. Liefert, welche Tage
    entschieden wurden, welche im Patt stehen, welche leer sind und bei
    welchen der Sieger eine Grenze verletzt (Eltern müssen wählen)."""
    if week.status != WeekStatus.PLANNING:
        raise Conflict("Die Woche ist bereits fixiert.")
    result: dict[str, list[int]] = {
        "decided": [],
        "ties": [],
        "empty": [],
        "blocked": [],
        "already": [],
    }
    for day in week_days(session, week):
        order = ordering.get_order(session, day.id)
        if order is not None:
            if order.status != OrderStatus.VOTING:
                result["already"].append(day.id)
                continue
            order_top = ordering.leaders(ordering.tally(session, order))
            if not order_top:
                result["empty"].append(day.id)
            elif len(order_top) > 1:
                result["ties"].append(day.id)
            else:
                ordering.decide(session, order, parent, order_top[0].id, None)
                result["decided"].append(day.id)
            continue
        if day.chosen_proposal_id is not None:
            result["already"].append(day.id)
            continue
        top = leaders(tally(session, day))
        if not top:
            result["empty"].append(day.id)
        elif len(top) > 1:
            result["ties"].append(day.id)
        elif _majority_block(session, limits, day, top[0]):
            result["blocked"].append(day.id)
        else:
            decide_day(session, day, parent, limits, top[0].id)
            result["decided"].append(day.id)
    return result


def fix_week(session: Session, week: WeekPlan, parent: User) -> list[str]:
    """Fixiert die Woche und erzeugt die Einkaufsliste. Liefert Warnungen
    (z. B. Gerichte ohne Zutatenliste)."""
    if week.status != WeekStatus.PLANNING:
        raise Conflict("Die Woche ist bereits fixiert.")
    days = week_days(session, week)
    orders = {d.id: ordering.get_order(session, d.id) for d in days}
    open_days = [
        d
        for d in days
        if (orders[d.id].status == OrderStatus.VOTING if orders[d.id] else d.chosen_proposal_id is None)
    ]
    if open_days:
        raise Conflict(
            "Es sind noch nicht alle Tage fixiert.", open_days=[d.id for d in open_days]
        )

    chosen = session.exec(
        select(Proposal).where(
            col(Proposal.id).in_([d.chosen_proposal_id for d in days if d.chosen_proposal_id])
        )
    ).all()
    recipe_ids = {p.recipe_id for p in chosen}
    with_ingredients = set(
        session.exec(
            select(RecipeIngredient.recipe_id).where(
                col(RecipeIngredient.recipe_id).in_(recipe_ids)
            )
        ).all()
    )
    warnings = []
    for rid in sorted(recipe_ids - with_ingredients):
        recipe = session.get(Recipe, rid)
        if recipe:
            warnings.append(f"„{recipe.title}“ hat keine Zutatenliste.")

    week.status = WeekStatus.FIXED
    week.fixed_at = utcnow()
    week.fixed_by = parent.id
    session.add(week)
    rebuild_shopping_list(session, week)
    session.flush()
    return warnings


def reopen_week(session: Session, week: WeekPlan) -> None:
    if week.status == WeekStatus.PLANNING:
        raise DomainError("Die Woche ist noch in Planung.")
    week.status = WeekStatus.PLANNING
    week.fixed_at = None
    week.fixed_by = None
    session.add(week)
    session.flush()
