"""Grenzen für Wünsche, damit es nicht jeden Tag Sushi gibt.

Regeln (Werte aus der Konfiguration, siehe config.py):
- Preisstufe: Jedes Rezept hat eine Preisstufe 1 (€) bis 3 (€€€), die nur
  Eltern setzen. Pro Woche gewinnen höchstens `expensive_per_week` teure
  Gerichte (€€€) per Mehrheit.
- Abwechslung: Dasselbe Gericht gewinnt pro Woche höchstens
  `same_recipe_per_week`-mal per Mehrheit.
- Wünsche: Ein Wunsch, den die Eltern noch nicht in den Pool übernommen
  haben, kann nicht per Mehrheit gewinnen.
- Kontingent: Jedes Kind macht pro Woche höchstens
  `child_proposals_per_week` Vorschläge (0 = unbegrenzt).
- Kinder können nichts vorschlagen, was wegen Budget oder Abwechslung
  ohnehin nicht mehr gewinnen kann.

Eltern sind ausgenommen: Mit „Nehmen“ (explizite Auswahl) dürfen sie jedes
nicht gesperrte Gericht wählen, und ihre eigenen Vorschläge zählen nicht
gegen ein Kontingent.
"""

from dataclasses import dataclass

from sqlalchemy import func
from sqlmodel import Session, col, select

from ..models import DayPlan, Proposal, Recipe, RecipeStatus, Role, User
from .errors import Conflict

EXPENSIVE = 3
PRICE_LABELS = {1: "€", 2: "€€", 3: "€€€"}


@dataclass(frozen=True)
class Limits:
    expensive_per_week: int = 1
    same_recipe_per_week: int = 1
    child_proposals_per_week: int = 7

    @classmethod
    def from_settings(cls, settings) -> "Limits":
        return cls(
            expensive_per_week=settings.expensive_per_week,
            same_recipe_per_week=settings.same_recipe_per_week,
            child_proposals_per_week=settings.child_proposals_per_week,
        )


@dataclass
class WeekUsage:
    """Was in der Woche schon fixiert ist (ohne den betrachteten Tag)."""

    chosen: dict[int, Recipe]  # day_id -> gewähltes Rezept

    def others(self, day_id: int) -> list[Recipe]:
        return [r for d, r in self.chosen.items() if d != day_id]

    @property
    def expensive_used(self) -> int:
        return sum(1 for r in self.chosen.values() if r.price_level >= EXPENSIVE)


def week_usage(session: Session, week_id: int) -> WeekUsage:
    rows = session.exec(
        select(DayPlan.id, Recipe)
        .join(Proposal, col(Proposal.id) == col(DayPlan.chosen_proposal_id))
        .join(Recipe, col(Recipe.id) == col(Proposal.recipe_id))
        .where(DayPlan.week_id == week_id)
    ).all()
    return WeekUsage(chosen={day_id: recipe for day_id, recipe in rows})


def budget_block(limits: Limits, usage: WeekUsage, day_id: int, recipe: Recipe) -> str | None:
    """Grund, warum das Rezept an diesem Tag nicht mehr per Mehrheit gewinnen
    kann (teuer-Budget oder Abwechslung), sonst None."""
    others = usage.others(day_id)
    if recipe.price_level >= EXPENSIVE:
        used = sum(1 for r in others if r.price_level >= EXPENSIVE)
        if used >= limits.expensive_per_week:
            return (
                f"Das Budget für teure Gerichte (€€€) ist diese Woche ausgeschöpft "
                f"({used}/{limits.expensive_per_week})."
            )
    if limits.same_recipe_per_week > 0:
        same = sum(1 for r in others if r.id == recipe.id)
        if same >= limits.same_recipe_per_week:
            return f"„{recipe.title}“ gibt es diese Woche schon."
    return None


def majority_block(limits: Limits, usage: WeekUsage, day_id: int, recipe: Recipe) -> str | None:
    """Grund, warum das Rezept nicht per Mehrheit fixiert werden darf."""
    if recipe.status == RecipeStatus.WISH:
        return f"„{recipe.title}“ ist noch ein Wunsch. Mama oder Papa müssen ihn erst freigeben."
    return budget_block(limits, usage, day_id, recipe)


def proposals_by(session: Session, week_id: int, user_id: int) -> int:
    return session.exec(
        select(func.count())
        .select_from(Proposal)
        .join(DayPlan, col(DayPlan.id) == col(Proposal.day_id))
        .where(DayPlan.week_id == week_id, Proposal.proposed_by == user_id)
    ).one()


def proposals_left(session: Session, limits: Limits, week_id: int, user: User) -> int | None:
    """Verbleibende Vorschläge des Kindes in der Woche; None = unbegrenzt."""
    if user.role == Role.PARENT or limits.child_proposals_per_week <= 0:
        return None
    used = proposals_by(session, week_id, user.id)
    return max(0, limits.child_proposals_per_week - used)


def check_nomination(
    session: Session, limits: Limits, day: DayPlan, recipe: Recipe, user: User
) -> None:
    """Prüft die Grenzen für einen neuen Vorschlag eines Kindes."""
    if user.role == Role.PARENT:
        return
    left = proposals_left(session, limits, day.week_id, user)
    if left == 0:
        raise Conflict(
            f"Du hast diese Woche schon {limits.child_proposals_per_week} Gerichte vorgeschlagen. "
            "Zieh einen Vorschlag zurück, um etwas Neues vorzuschlagen."
        )
    reason = budget_block(limits, week_usage(session, day.week_id), day.id, recipe)
    if reason:
        raise Conflict(reason)
