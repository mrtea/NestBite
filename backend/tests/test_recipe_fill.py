"""Autofill per KI: Wünsche bekommen die geschätzte Preisstufe, Eltern-Rezepte nicht."""

import asyncio

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.models import Recipe, RecipeStatus
from app.services.ai_provider import IngredientDraft, RecipeDraft
from app.services.recipe_fill import autofill_recipe


class FakeAI:
    available = True

    def __init__(self, price_level):
        self.price_level = price_level

    async def draft_recipe(self, wish):
        return RecipeDraft(
            title=wish,
            category_key="sonstiges",
            price_level=self.price_level,
            ingredients=[IngredientDraft(name="Reis", quantity=500, unit="g")],
        )


def _recipe(engine, status, price_level=2) -> int:
    with Session(engine) as s:
        r = Recipe(title="Sushi", status=status, price_level=price_level)
        s.add(r)
        s.commit()
        return r.id


def _price(engine, recipe_id) -> int:
    with Session(engine) as s:
        return s.get(Recipe, recipe_id).price_level


def test_wish_gets_estimated_price_level(app):
    engine = app.state.engine
    with TestClient(app):
        wish = _recipe(engine, RecipeStatus.WISH)
        asyncio.run(autofill_recipe(engine, FakeAI(3), wish, "Sushi"))
        assert _price(engine, wish) == 3


def test_parent_recipe_keeps_chosen_price_level(app):
    engine = app.state.engine
    with TestClient(app):
        active = _recipe(engine, RecipeStatus.ACTIVE, price_level=1)
        asyncio.run(autofill_recipe(engine, FakeAI(3), active, "Sushi"))
        assert _price(engine, active) == 1


def test_missing_estimate_keeps_default(app):
    engine = app.state.engine
    with TestClient(app):
        wish = _recipe(engine, RecipeStatus.WISH)
        asyncio.run(autofill_recipe(engine, FakeAI(None), wish, "Sushi"))
        assert _price(engine, wish) == 2
