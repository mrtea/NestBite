"""Rezept-Import aus Links und automatische Zutaten für Wünsche."""

import asyncio
import json

import httpx
import pytest

from app.services.ai_provider import IngredientDraft, NullAIProvider, RecipeDraft
from app.services.errors import DomainError, Unavailable
from app.services.recipe_import import (
    RecipeImporter,
    extract_recipe,
    parse_duration,
    parse_ingredient_line,
)

RECIPE_LD = {
    "@context": "https://schema.org",
    "@graph": [
        {"@type": "WebPage", "name": "Seite"},
        {
            "@type": ["Recipe"],
            "name": "Spaghetti Carbonara &amp; Speck",
            "description": "<p>Klassiker aus Rom.</p>",
            "recipeYield": ["2", "2 Portionen"],
            "totalTime": "PT30M",
            "recipeIngredient": [
                "250 g Spaghetti",
                "100 g Speck",
                "2 Eier",
                "1 Prise Salz",
                "Pfeffer",
            ],
        },
    ],
}
PAGE = (
    "<html><head><script type='application/ld+json'>{\"@type\":\"Organization\"}</script>"
    f'<script type="application/ld+json">{json.dumps(RECIPE_LD)}</script></head></html>'
)


def run(coro):
    return asyncio.run(coro)


def public(host, port):
    async def resolve(h, p):
        return {"evil.test": ["192.168.2.10"], "local.test": ["127.0.0.1"]}.get(h, ["93.184.215.14"])

    return resolve(host, port)


def importer(handler):
    return RecipeImporter(transport=httpx.MockTransport(handler), resolver=public)


def test_extract_recipe_from_graph():
    r = extract_recipe(PAGE)
    assert r.title == "Spaghetti Carbonara & Speck"
    assert r.description == "Klassiker aus Rom."
    assert r.servings == 2 and r.total_minutes == 30
    assert len(r.ingredients) == 5
    assert extract_recipe("<html>kein Rezept</html>") is None


def test_parse_helpers():
    assert parse_duration("PT1H20M") == 80
    assert parse_duration("P0DT0H45M") == 45
    assert parse_duration("unsinn") is None
    ing = parse_ingredient_line("1 ½ kg Kartoffeln, festkochend")
    assert (ing.name, ing.quantity, ing.unit, ing.category_key) == (
        "Kartoffeln (festkochend)", 1500, "g", "obst_gemuese"
    )
    ing = parse_ingredient_line("2 Zehe/n Knoblauch")
    assert (ing.name, ing.quantity, ing.unit) == ("Knoblauch", 2, "Zehe")
    ing = parse_ingredient_line("3 Zwiebel(n)")
    assert (ing.name, ing.quantity, ing.unit) == ("Zwiebel", 3, "Stk")
    ing = parse_ingredient_line("etwas Butter")
    assert (ing.name, ing.quantity, ing.unit) == ("Butter", None, "")


def test_import_without_ai_scales_to_four():
    draft = run(importer(lambda r: httpx.Response(200, text=PAGE)).import_recipe(
        "https://rezepte.test/carbonara", NullAIProvider()
    ))
    by_name = {i.name: i for i in draft.ingredients}
    assert by_name["Spaghetti"].quantity == 500  # 2 -> 4 Portionen
    assert by_name["Eier"].quantity == 4 and by_name["Eier"].unit == "Stk"
    assert by_name["Pfeffer"].quantity is None
    assert by_name["Speck"].category_key == "fleisch_fisch"
    assert draft.prep_minutes == 30
    assert draft.description.endswith("Quelle: https://rezepte.test/carbonara")


class StructuringAI:
    available = True

    def __init__(self):
        self.seen = ""

    async def draft_recipe(self, wish):  # pragma: no cover - hier nicht genutzt
        raise AssertionError

    async def structure_recipe(self, text):
        self.seen = text
        return RecipeDraft(
            title="Carbonara",
            description="KI-Text",
            prep_minutes=99,
            category_key="trockensortiment",
            ingredients=[IngredientDraft(name="Spaghetti", quantity=500, unit="g")],
        )


def test_import_with_ai_keeps_page_values():
    ai = StructuringAI()
    draft = run(importer(lambda r: httpx.Response(200, text=PAGE)).import_recipe(
        "https://rezepte.test/x", ai
    ))
    assert "Portionen: 2" in ai.seen and "- 250 g Spaghetti" in ai.seen
    assert draft.title == "Spaghetti Carbonara & Speck"  # Titel der Seite
    assert draft.prep_minutes == 30  # Zeit der Seite statt KI-Schätzung
    assert draft.description.startswith("Klassiker aus Rom.")
    assert draft.ingredients[0].quantity == 500


def test_import_rejects_private_targets_and_bad_pages():
    ok = importer(lambda r: httpx.Response(200, text=PAGE))
    for url in ("http://local.test/", "http://evil.test/", "ftp://rezepte.test/", "rezepte.test"):
        with pytest.raises(DomainError):
            run(ok.import_recipe(url, NullAIProvider()))

    # Weiterleitung ins Heimnetz wird ebenfalls abgelehnt
    redirect = importer(
        lambda r: httpx.Response(302, headers={"location": "http://evil.test/admin"})
        if r.url.host == "rezepte.test"
        else httpx.Response(200, text=PAGE)
    )
    with pytest.raises(DomainError, match="öffentliche"):
        run(redirect.import_recipe("https://rezepte.test/", NullAIProvider()))

    no_recipe = importer(lambda r: httpx.Response(200, text="<html></html>"))
    with pytest.raises(DomainError, match="kein Rezept"):
        run(no_recipe.import_recipe("https://rezepte.test/", NullAIProvider()))

    blocked = importer(lambda r: httpx.Response(403))
    with pytest.raises(DomainError, match="HTTP 403"):
        run(blocked.import_recipe("https://rezepte.test/", NullAIProvider()))

    def down(request):
        raise httpx.ConnectError("weg")

    with pytest.raises(Unavailable):
        run(importer(down).import_recipe("https://rezepte.test/", NullAIProvider()))


# --------------------------------------------------------------------------- API
class WishAI:
    available = True

    async def draft_recipe(self, wish):
        if wish == "Kaputt":
            raise Unavailable("KI weg")
        return RecipeDraft(
            title=wish.upper(),
            description="Automatisch ergänzt.",
            prep_minutes=25,
            category_key="trockensortiment",
            ingredients=[
                IngredientDraft(name="Mehl", quantity=300, unit="g", category_key="trockensortiment"),
                IngredientDraft(name="Milch", quantity=500, unit="ml", category_key="kuehlregal"),
            ],
        )

    async def structure_recipe(self, text):  # pragma: no cover - hier nicht genutzt
        raise AssertionError


def test_child_wish_is_filled_in_background(app, family):
    app.state.ai = WishAI()
    lena = family["Lena"]

    r = lena.post("/api/recipes", json={"title": "Pfannkuchen"})
    assert r.status_code == 201 and r.json()["status"] == "wish"
    wish = lena.get(f"/api/recipes/{r.json()['id']}").json()
    assert wish["title"] == "Pfannkuchen"  # Name bleibt wie eingetippt
    assert wish["source"] == "ai" and wish["prep_minutes"] == 25
    assert [i["name"] for i in wish["ingredients"]] == ["Mehl", "Milch"]

    # Mit eigenen Zutaten oder bei KI-Fehler wird nichts ergänzt
    own = lena.post("/api/recipes", json={"title": "Toast", "ingredients": [{"name": "Toast"}]})
    assert [i["name"] for i in own.json()["ingredients"]] == ["Toast"]
    broken = lena.post("/api/recipes", json={"title": "Kaputt"}).json()
    assert lena.get(f"/api/recipes/{broken['id']}").json()["ingredients"] == []


def test_import_endpoint_only_for_parents(app, family):
    app.state.importer = importer(lambda r: httpx.Response(200, text=PAGE))
    body = {"url": "https://rezepte.test/carbonara"}
    assert family["Lena"].post("/api/recipes/import-url", json=body).status_code == 403
    r = family["Mama"].post("/api/recipes/import-url", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "Spaghetti Carbonara & Speck"
    bad = family["Mama"].post("/api/recipes/import-url", json={"url": "http://evil.test/x"})
    assert bad.status_code == 400
