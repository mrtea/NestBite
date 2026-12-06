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


def is_pending(item: ShoppingItem) -> bool:
    """Neu oder seit dem letzten Bring!-Versand mehr geworden (und nicht im Vorrat)."""
    if item.in_pantry:
        return False
    if item.synced_at is None:
        return True
    if item.quantity is None:
        return False
    return item.synced_quantity is None or item.quantity > item.synced_quantity


def rebuild_shopping_list(session: Session, week: WeekPlan) -> list[ShoppingItem]:
    """Gleicht die berechneten Einträge mit den aktuell gewählten Gerichten ab.

    Es werden nur die Tage mit gewähltem Gericht berücksichtigt, die Liste
    darf also unvollständig sein und wächst mit der Planung. Bestehende
    Einträge (gleicher Name + Einheit) werden aktualisiert statt ersetzt, damit
    Vorrat-Haken und Versandstand erhalten bleiben. Steigt die Menge, wird der
    Haken "im Vorrat" zurückgesetzt, damit der Bestand neu geprüft wird.
    Nicht mehr benötigte Einträge entfallen; von Hand ergänzte bleiben."""
    existing = session.exec(select(ShoppingItem).where(ShoppingItem.week_id == week.id)).all()
    computed: dict[tuple[str, str], ShoppingItem] = {}
    for item in existing:
        if item.manual:
            continue
        key = (name_key(item.name), item.unit)
        if key in computed:  # Dublette (z. B. nach Umbenennen) -> entfernen
            session.delete(item)
        else:
            computed[key] = item

    result: list[ShoppingItem] = []
    for agg in aggregate(collect_week_lines(session, week)):
        key = (name_key(agg.name), agg.unit)
        item = computed.pop(key, None)
        sources = json.dumps(agg.sources, ensure_ascii=False)
        if item is None:
            item = ShoppingItem(
                week_id=week.id,
                name=agg.name,
                quantity=agg.quantity,
                unit=agg.unit,
                category_key=agg.category_key,
                sources=sources,
            )
        else:
            if (
                item.in_pantry
                and agg.quantity is not None
                and (item.quantity is None or agg.quantity > item.quantity)
            ):
                item.in_pantry = False
            item.quantity = agg.quantity
            item.sources = sources
            if item.category_key is None:
                item.category_key = agg.category_key
        session.add(item)
        result.append(item)
    for stale in computed.values():
        session.delete(stale)
    session.flush()
    return result
