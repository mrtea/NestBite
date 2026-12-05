"""Wünsche ohne Zutaten im Hintergrund per KI ergänzen.

Kinder tragen oft nur den Namen eines Gerichts ein. Ist eine KI konfiguriert,
füllt diese Funktion nach dem Speichern Zutaten, Zeit, Kategorie,
Beschreibung und bei Wünschen die geschätzte Preisstufe aus. Damit greift
das Budget für teure Gerichte (limits.py) schon beim Vorschlagen. Die Eltern prüfen das Ergebnis, bevor sie den Wunsch in den
Pool übernehmen. Schlägt die KI fehl, bleibt der Wunsch einfach leer.
"""

import logging

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from ..models import Recipe, RecipeIngredient, RecipeSource, RecipeStatus, utcnow
from .ai_provider import AIProvider
from .errors import DomainError

log = logging.getLogger(__name__)


async def autofill_recipe(engine: Engine, ai: AIProvider, recipe_id: int, wish: str) -> None:
    try:
        draft = await ai.draft_recipe(wish)
    except DomainError as exc:
        log.info("Automatische Zutaten für Rezept %s nicht möglich: %s", recipe_id, exc.message)
        return

    with Session(engine) as session:
        recipe = session.get(Recipe, recipe_id)
        if recipe is None:
            return
        has_ingredients = session.exec(
            select(RecipeIngredient.id).where(RecipeIngredient.recipe_id == recipe_id)
        ).first()
        if has_ingredients is not None:
            return  # inzwischen von Hand befüllt, nichts überschreiben

        # Den Namen lässt die Funktion stehen, wie ihn die Person eingetippt hat.
        if not recipe.description.strip():
            recipe.description = draft.description.strip()
        if recipe.prep_minutes is None:
            recipe.prep_minutes = draft.prep_minutes
        if recipe.category_key is None:
            recipe.category_key = draft.category_key
        # Nur bei Wünschen: Die Preisstufe von Eltern-Rezepten haben die Eltern
        # selbst gewählt. Bei der Freigabe prüfen sie die Schätzung.
        if recipe.status == RecipeStatus.WISH and draft.price_level is not None:
            recipe.price_level = draft.price_level
        recipe.source = RecipeSource.AI
        recipe.updated_at = utcnow()
        session.add(recipe)
        for pos, ing in enumerate(draft.ingredients):
            session.add(
                RecipeIngredient(
                    recipe_id=recipe_id,
                    name=ing.name.strip()[:80],
                    quantity=ing.quantity,
                    unit=ing.unit.strip()[:20],
                    category_key=ing.category_key,
                    position=pos,
                )
            )
        session.commit()
        log.info("Rezept %s automatisch mit %d Zutaten ergänzt.", recipe_id, len(draft.ingredients))
