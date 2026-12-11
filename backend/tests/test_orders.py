"""Bestelltage: Speisekarten-Import, Anbieter-Abstimmung, Bestellungen."""

import asyncio
import json
from datetime import date, timedelta

import httpx
import pytest

from app.services.ai_provider import MenuEntry, MenuExtract, NullAIProvider
from app.services.errors import DomainError
from app.services.menu_import import extract_menu, import_menu, page_text
from app.services.recipe_import import RecipeImporter

MENU_LD = {
    "@context": "https://schema.org",
    "@graph": [
        {
            "@type": ["Restaurant"],
            "name": "Pizzeria Beispiel",
            "telephone": "0123 456789",
            "hasMenu": {
                "@type": "Menu",
                "hasMenuSection": [
                    {
                        "@type": "MenuSection",
                        "name": "Pizza",
                        "hasMenuItem": [
                            {
                                "@type": "MenuItem",
                                "name": "Margherita",
                                "identifier": "2",
                                "description": "mit Käse · Allergene: Gluten",
                                "offers": [
                                    {"@type": "Offer", "price": "9.00", "name": "30 cm"},
                                    {"@type": "Offer", "price": "15.00", "name": "40 cm"},
                                ],
                            }
                        ],
                    },
                    {
                        "@type": "MenuSection",
                        "name": "Snacks",
                        "hasMenuItem": [
                            {
                                "@type": "MenuItem",
                                "name": "Pommes",
                                "identifier": "60",
                                "offers": {"@type": "Offer", "price": "4,50"},
                            },
                            {"@type": "MenuItem", "name": "Überraschung"},
                        ],
                    },
                ],
            },
        }
    ],
}
PAGE = f'<html><script type="application/ld+json">{json.dumps(MENU_LD)}</script></html>'


def test_extract_menu_schema_org():
    draft = extract_menu(PAGE)
    assert draft.vendor_name == "Pizzeria Beispiel"
    assert draft.phone == "0123 456789"
    rows = [(e.section, e.number, e.name, e.variant, e.price_cents) for e in draft.entries]
    assert rows == [
        ("Pizza", "2", "Margherita", "30 cm", 900),
        ("Pizza", "2", "Margherita", "40 cm", 1500),
        ("Snacks", "60", "Pommes", "", 450),
        ("Snacks", "", "Überraschung", "", None),
    ]
    assert draft.entries[0].description == "mit Käse"


def test_extract_menu_without_data():
    assert extract_menu("<html><body>Hallo</body></html>") is None
    assert "Hallo" in page_text("<script>x()</script><p>Hallo</p>")


class FakeAI(NullAIProvider):
    available = True

    async def extract_menu(self, text):
        return MenuExtract(
            vendor_name="KI-Laden", entries=[MenuEntry(name="Burger", price_cents=800)]
        )


def _importer(body: str) -> RecipeImporter:
    async def resolve(h, p):
        return ["93.184.215.14"]

    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=body))
    return RecipeImporter(transport=transport, resolver=resolve)


def test_import_menu_prefers_schema_org_then_ai():
    d = asyncio.run(import_menu("https://x.test/", _importer(PAGE), FakeAI()))
    assert d.vendor_name == "Pizzeria Beispiel"
    d = asyncio.run(import_menu("https://x.test/", _importer("<p>Burger 8 €</p>"), FakeAI()))
    assert d.entries[0].name == "Burger"
    with pytest.raises(DomainError):
        asyncio.run(import_menu("https://x.test/", _importer("<p>leer</p>"), NullAIProvider()))


# --------------------------------------------------------------------------- API-Ablauf
def _week_for(client, offset_days=0):
    r = client.get("/api/weeks", params={"start": (date.today() + timedelta(days=14)).isoformat()})
    assert r.status_code == 200, r.text
    return r.json()


def _make_vendor(parent, name="Beispiel"):
    r = parent.post("/api/vendors", json={"name": name, "phone": "123"})
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    for n, (item, price) in enumerate([("Margherita", 900), ("Salami", 1000)], start=1):
        r = parent.post(
            f"/api/vendors/{vid}/menu",
            json={"number": str(n), "name": item, "variant": "30 cm", "price_cents": price},
        )
        assert r.status_code == 201, r.text
    return r.json()


def test_order_flow(family):
    mama, lena, tom = family["Mama"], family["Lena"], family["Tom"]
    ids = family["_ids"]
    week = _week_for(mama)
    day_id = week["days"][2]["id"]
    other_day = week["days"][3]["id"]

    beispiel = _make_vendor(mama)
    pizzeria = _make_vendor(mama, "Pizzeria")
    assert [m["label"] for m in beispiel["menu"]][0] == "1. Margherita (30 cm)"

    # nur Eltern machen Bestelltage
    assert lena.put(f"/api/days/{day_id}/order").status_code == 403
    r = mama.put(f"/api/days/{day_id}/order")
    assert r.status_code == 200
    day = next(d for d in r.json()["days"] if d["id"] == day_id)
    assert day["order"]["status"] == "voting" and day["status"] == "open"

    # auf Bestelltag kein Gericht, vor Anbieterwahl keine Bestellung
    recipe_id = mama.get("/api/recipes").json()[0]["id"]
    assert lena.post(f"/api/days/{day_id}/proposals", json={"recipe_id": recipe_id}).status_code == 409
    r = lena.post(f"/api/days/{day_id}/order/items", json={"name": "x"})
    assert r.status_code == 409

    # Abstimmung
    r = lena.post(f"/api/days/{day_id}/order/vendors", json={"vendor_id": beispiel["id"]})
    assert r.status_code == 201
    r = tom.post(f"/api/days/{day_id}/order/vendors", json={"vendor_id": pizzeria["id"]})
    order = next(d for d in r.json()["days"] if d["id"] == day_id)["order"]
    assert len(order["proposals"]) == 2 and order["tie"] is True
    beispiel_prop = next(p for p in order["proposals"] if p["vendor"]["id"] == beispiel["id"])
    # doppelt vorschlagen geht nicht
    assert tom.post(f"/api/days/{day_id}/order/vendors", json={"vendor_id": pizzeria["id"]}).status_code == 409

    # Lena gibt Beispiel ein Favoritenvotum, Patt ist aufgelöst
    r = lena.put(f"/api/order-proposals/{beispiel_prop['id']}/vote", json={"kind": "favorite"})
    order = next(d for d in r.json()["days"] if d["id"] == day_id)["order"]
    assert order["tie"] is False
    assert order["proposals"][0]["vendor"]["id"] == beispiel["id"]
    assert order["proposals"][0]["score"] == 2

    # Kinder schließen nicht
    assert lena.post(f"/api/days/{day_id}/order/decide", json={}).status_code == 403
    r = mama.post(
        f"/api/days/{day_id}/order/decide", json={"orderer_id": ids["Papa"]}
    )
    assert r.status_code == 200
    day = next(d for d in r.json()["days"] if d["id"] == day_id)
    assert day["status"] == "fixed"
    assert day["order"]["status"] == "ordering"
    assert day["order"]["vendor"]["name"] == "Beispiel"
    assert day["order"]["orderer_id"] == ids["Papa"]

    # Bestellungen
    menu = beispiel["menu"]
    r = lena.post(
        f"/api/days/{day_id}/order/items",
        json={"menu_item_id": menu[0]["id"], "quantity": 2, "note": "ohne Zwiebeln"},
    )
    assert r.status_code == 201, r.text
    tom.post(f"/api/days/{day_id}/order/items", json={"menu_item_id": menu[0]["id"], "note": "ohne Zwiebeln"})
    tom.post(f"/api/days/{day_id}/order/items", json={"name": "Cola", "price_cents": 250})
    # Gericht eines anderen Anbieters wird abgelehnt
    other = pizzeria["menu"][0]["id"]
    assert tom.post(f"/api/days/{day_id}/order/items", json={"menu_item_id": other}).status_code == 400
    # für andere eintragen: Kind nein, Besteller ja
    assert tom.post(f"/api/days/{day_id}/order/items", json={"name": "Y", "for_user_id": ids["Lena"]}).status_code == 403
    papa = family["Papa"]
    r = papa.post(f"/api/days/{day_id}/order/items", json={"name": "Pide", "price_cents": 1100, "for_user_id": ids["Lena"]})
    assert r.status_code == 201

    r = papa.get("/api/weeks", params={"start": week["week_start"]})
    order = next(d for d in r.json()["days"] if d["id"] == day_id)["order"]
    lines = {ln["name"]: ln for ln in order["summary"]["lines"]}
    assert lines["1. Margherita (30 cm)"]["quantity"] == 3
    assert lines["1. Margherita (30 cm)"]["total_cents"] == 2700
    assert order["summary"]["total_cents"] == 2700 + 250 + 1100
    assert order["summary"]["count"] == 5
    assert "3× 1. Margherita (30 cm) (ohne Zwiebeln)" in order["summary"]["text"]

    # fremde Position nicht anfassen; eigene ändern/löschen
    item_of_lena = next(i for i in order["items"] if i["user_id"] == ids["Lena"] and i["quantity"] == 2)
    assert tom.delete(f"/api/order-items/{item_of_lena['id']}").status_code == 403
    assert lena.patch(f"/api/order-items/{item_of_lena['id']}", json={"quantity": 1}).status_code == 200

    # bestellt: gesperrt, Kinder dürfen nicht abschließen
    assert lena.post(f"/api/days/{day_id}/order/place").status_code == 403
    assert papa.post(f"/api/days/{day_id}/order/place").status_code == 200
    assert lena.delete(f"/api/order-items/{item_of_lena['id']}").status_code == 409
    assert lena.post(f"/api/days/{day_id}/order/items", json={"name": "Z"}).status_code == 409
    assert papa.post(f"/api/days/{day_id}/order/reopen").status_code == 200

    # Abstimmung wieder öffnen, Tag zurück auf Kochen
    assert mama.post(f"/api/days/{day_id}/order/reopen-voting").status_code == 200
    assert mama.delete(f"/api/days/{day_id}/order").status_code == 200
    assert mama.delete(f"/api/days/{day_id}/order").status_code == 404
    # anderer Tag blieb unberührt
    r = mama.get("/api/weeks", params={"start": week["week_start"]})
    assert all(d["order"] is None for d in r.json()["days"])
    assert other_day


def test_order_day_counts_for_week_fix(family):
    mama = family["Mama"]
    week = _week_for(mama)
    v = _make_vendor(mama)
    day_id = week["days"][0]["id"]
    mama.put(f"/api/days/{day_id}/order")
    r = mama.post(f"/api/weeks/{week['id']}/auto-decide")
    assert day_id in r.json()["empty"]
    mama.post(f"/api/days/{day_id}/order/vendors", json={"vendor_id": v["id"]})
    r = mama.post(f"/api/weeks/{week['id']}/auto-decide")
    assert day_id in r.json()["decided"]
    shopping = mama.get(f"/api/weeks/{week['id']}/shopping").json()
    assert shopping["days_fixed"] >= 1
    # Vendor mit Vorschlägen ist nicht löschbar
    assert mama.delete(f"/api/vendors/{v['id']}").status_code == 409


def test_vendor_import_endpoint(family, app):
    mama = family["Mama"]
    app.state.importer = _importer(PAGE)
    r = mama.post("/api/vendors/import", json={"url": "https://pizzeria-beispiel.test/"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["imported"] == 4 and body["vendor"]["name"] == "Pizzeria Beispiel"
    vid = body["vendor"]["id"]
    r = mama.post(f"/api/vendors/{vid}/menu/import")
    assert r.status_code == 200 and r.json()["imported"] == 4
    assert family["Lena"].post("/api/vendors/import", json={"url": "https://x.test/"}).status_code == 403
