"""Einkaufsliste aus den fixierten Gerichten einer Woche erzeugen."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlmodel import Session, select

from ..models import (
    DayPlan,
    Proposal,
    Recipe,
    RecipeIngredient,
    ShoppingItem,
    WeekPlan,
)
from .units import name_key, normalize_unit


@dataclass
class AggregatedItem:
    name: str
    quantity: float | None
    unit: str
    category_key: str | None
    sources: list[str] = field(default_factory=list)


@dataclass
class IngredientLine:
    name: str
    quantity: float | None
    unit: str
    category_key: str | None
    source: str


def aggregate(lines: Iterable[IngredientLine]) -> list[AggregatedItem]:
    """Summiert gleiche Zutaten mit gleicher Basiseinheit.

    - '500 g Nudeln' + '0,5 kg Nudeln' -> '1000 g Nudeln'
    - '2 Stk Zwiebel' + '1 EL Zwiebel' bleiben getrennt (unterschiedliche Einheit)
    - 'Salz' ohne Menge wird nur einmal aufgeführt
    """
    merged: dict[tuple[str, str], AggregatedItem] = {}
    for line in lines:
        unit, qty = normalize_unit(line.unit, line.quantity)
        key = (name_key(line.name), unit)
        item = merged.get(key)
        if item is None:
            merged[key] = AggregatedItem(
                name=line.name.strip(),
                quantity=qty,
                unit=unit,
                category_key=line.category_key,
                sources=[line.source],
            )
            continue
        if qty is not None:
            item.quantity = qty if item.quantity is None else item.quantity + qty
        if item.category_key is None:
            item.category_key = line.category_key
        if line.source not in item.sources:
            item.sources.append(line.source)
    return list(merged.values())


def collect_week_lines(session: Session, week: WeekPlan) -> list[IngredientLine]:
    days = session.exec(select(DayPlan).where(DayPlan.week_id == week.id)).all()
    proposal_ids = [d.chosen_proposal_id for d in days if d.chosen_proposal_id]
    if not proposal_ids:
        return []
    proposals = session.exec(select(Proposal).where(Proposal.id.in_(proposal_ids))).all()
    # Ein Gericht kann an zwei Tagen gewählt sein -> Zutaten zweimal zählen
    recipe_counts: dict[int, int] = {}
    for p in proposals:
        recipe_counts[p.recipe_id] = recipe_counts.get(p.recipe_id, 0) + 1
    recipes = {
        r.id: r for r in session.exec(select(Recipe).where(Recipe.id.in_(recipe_counts))).all()
    }
    ingredients = session.exec(
        select(RecipeIngredient)
        .where(RecipeIngredient.recipe_id.in_(recipe_counts))
        .order_by(RecipeIngredient.recipe_id, RecipeIngredient.position)
    ).all()
    lines: list[IngredientLine] = []
    for ing in ingredients:
        recipe = recipes[ing.recipe_id]
        for _ in range(recipe_counts[ing.recipe_id]):
            lines.append(
                IngredientLine(
                    name=ing.name,
                    quantity=ing.quantity,
                    unit=ing.unit,
                    category_key=ing.category_key or recipe.category_key,
                    source=recipe.title,
                )
            )
    return lines


def rebuild_shopping_list(session: Session, week: WeekPlan) -> list[ShoppingItem]:
    """Ersetzt die berechneten Einträge der Woche. Von Hand ergänzte Einträge
    und der Haken "im Vorrat" bleiben (über Name+Einheit) erhalten."""
    existing = session.exec(select(ShoppingItem).where(ShoppingItem.week_id == week.id)).all()
    pantry = {(name_key(i.name), i.unit) for i in existing if i.in_pantry and not i.manual}
    for item in existing:
        if not item.manual:
            session.delete(item)
    session.flush()

    created: list[ShoppingItem] = []
    for agg in aggregate(collect_week_lines(session, week)):
        item = ShoppingItem(
            week_id=week.id,
            name=agg.name,
            quantity=agg.quantity,
            unit=agg.unit,
            category_key=agg.category_key,
            sources=json.dumps(agg.sources, ensure_ascii=False),
            in_pantry=(name_key(agg.name), agg.unit) in pantry,
        )
        session.add(item)
        created.append(item)
    session.flush()
    return created
