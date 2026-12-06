"""End-to-end über die API: Login, Wünsche, Abstimmung, Patt, Veto, Einkaufsliste, Bring!."""

from fastapi.testclient import TestClient


def recipes(client):
    return {r["title"]: r["id"] for r in client.get("/api/recipes").json()}


def test_meta_and_setup_only_once(app):
    with TestClient(app) as c:
        meta = c.get("/api/meta").json()
        assert meta["needs_setup"] is True
        assert meta["ai_enabled"] is False
        assert meta["next_week_start"] > meta["today"]
        r = c.post("/api/setup", json={"users": [{"name": "Kind", "role": "child", "pin": "1234"}]})
        assert r.status_code == 400  # ohne Elternteil
        ok = c.post("/api/setup", json={"users": [{"name": "Mama", "role": "parent", "pin": "1234"}]})
        assert ok.status_code == 201
        again = c.post("/api/setup", json={"users": [{"name": "X", "role": "parent", "pin": "1234"}]})
        assert again.status_code == 409


def test_login_lockout(app, family):
    with TestClient(app) as c:
        uid = family["_ids"]["Tom"]
        for _ in range(5):
            assert c.post("/api/auth/login", json={"user_id": uid, "pin": "0000"}).status_code == 403
        r = c.post("/api/auth/login", json={"user_id": uid, "pin": "4444"})
        assert r.status_code == 403 and "Fehlversuche" in r.json()["detail"]
        assert c.get("/api/auth/me").status_code == 401


def test_child_wish_and_permissions(family):
    lena, mama = family["Lena"], family["Mama"]
    r = lena.post("/api/recipes", json={"title": "Pizza", "ingredients": [{"name": "Mehl", "quantity": 500, "unit": "g"}]})
    assert r.status_code == 201 and r.json()["status"] == "wish"
    wish_id = r.json()["id"]
    assert lena.post(f"/api/recipes/{wish_id}/activate").status_code == 403
    assert family["Tom"].put(f"/api/recipes/{wish_id}", json={"title": "Hack"}).status_code == 403
    assert mama.post(f"/api/recipes/{wish_id}/activate").json()["status"] == "active"
    assert lena.post("/api/recipes/ai-draft", json={"wish": "Pfannkuchen"}).status_code == 503


def test_full_week_flow(family):
    mama, papa, lena, tom = (family[n] for n in ("Mama", "Papa", "Lena", "Tom"))
    pool = recipes(mama)
    week = mama.get("/api/weeks").json()
    assert len(week["days"]) == 7 and week["status"] == "planning"
    monday = week["days"][0]["id"]

    # Montag: Patt zwischen Bolognese (Lena+Mama) und Pfannkuchen (Tom+Papa)
    w = lena.post(f"/api/days/{monday}/proposals", json={"recipe_id": pool["Spaghetti Bolognese"]}).json()
    w = tom.post(f"/api/days/{monday}/proposals", json={"recipe_id": pool["Pfannkuchen mit Apfelmus"]}).json()
    by_title = {p["recipe"]["title"]: p["id"] for p in w["days"][0]["proposals"]}
    bolo, pfann = by_title["Spaghetti Bolognese"], by_title["Pfannkuchen mit Apfelmus"]
    mama.put(f"/api/proposals/{bolo}/vote", json={"kind": "up"})
    w = papa.put(f"/api/proposals/{pfann}/vote", json={"kind": "up"}).json()
    assert w["days"][0]["tie"] is True
    assert lena.post(f"/api/days/{monday}/decide", json={}).status_code == 403  # Kinder nicht
    r = mama.post(f"/api/days/{monday}/decide", json={})
    assert r.status_code == 409 and set(r.json()["tie"]) == {bolo, pfann}

    # Favorit bricht das Patt nicht automatisch für Kinder: Eltern entscheiden
    w = papa.post(f"/api/days/{monday}/decide", json={"proposal_id": pfann}).json()
    assert w["days"][0]["status"] == "fixed" and w["days"][0]["decision"] == "tiebreak"
    assert tom.put(f"/api/proposals/{bolo}/vote", json={"kind": "favorite"}).status_code == 409

    # Dienstag: Favorit-Regel und Veto
    tue = w["days"][1]["id"]
    w = lena.post(f"/api/days/{tue}/proposals", json={"recipe_id": pool["Spaghetti Bolognese"]}).json()
    w = lena.post(f"/api/days/{tue}/proposals", json={"recipe_id": pool["Schnelle Gemüsepfanne mit Reis"]}).json()
    ids = {p["recipe"]["title"]: p["id"] for p in w["days"][1]["proposals"]}
    lena.put(f"/api/proposals/{ids['Spaghetti Bolognese']}/vote", json={"kind": "favorite"})
    w = lena.put(f"/api/proposals/{ids['Schnelle Gemüsepfanne mit Reis']}/vote", json={"kind": "favorite"}).json()
    mine = {p["recipe"]["title"]: p["my_vote"] for p in lena.get("/api/weeks").json()["days"][1]["proposals"]}
    assert mine == {"Spaghetti Bolognese": "up", "Schnelle Gemüsepfanne mit Reis": "favorite"}
    w = mama.post(f"/api/proposals/{ids['Schnelle Gemüsepfanne mit Reis']}/veto", json={"reason": "Gestern erst"}).json()
    assert w["days"][1]["proposals"][-1]["vetoed"] is True
    w = mama.post(f"/api/days/{tue}/decide", json={}).json()
    assert w["days"][1]["chosen"]["title"] == "Spaghetti Bolognese"

    # Restliche Tage: je ein Vorschlag. Bolognese gibt es schon am Dienstag,
    # per Mehrheit also nicht noch einmal (Abwechslung); Mama nimmt sie bewusst.
    for day in w["days"][2:]:
        mama.post(f"/api/days/{day['id']}/proposals", json={"recipe_id": pool["Spaghetti Bolognese"]})
    assert lena.post(f"/api/weeks/{week['id']}/fix").status_code == 403
    auto = mama.post(f"/api/weeks/{week['id']}/auto-decide").json()
    assert auto["decided"] == [] and len(auto["blocked"]) == 5 and auto["ties"] == []
    for day in mama.get("/api/weeks").json()["days"][2:]:
        prop = day["proposals"][0]
        assert prop["limit_hint"] == "„Spaghetti Bolognese“ gibt es diese Woche schon."
        mama.post(f"/api/days/{day['id']}/decide", json={"proposal_id": prop["id"]})
    fixed = mama.post(f"/api/weeks/{week['id']}/fix").json()
    assert fixed["week"]["status"] == "fixed" and fixed["warnings"] == []

    # Einkaufsliste: 6x Bolognese (500 g Spaghetti) + 1x Pfannkuchen
    shop = lena.get(f"/api/weeks/{week['id']}/shopping").json()
    items = {i["name"]: i for g in shop["groups"] for i in g["items"]}
    assert items["Spaghetti"]["quantity"] == 3000
    assert items["Spaghetti"]["display_quantity"] == "3 kg"
    assert items["Eier"]["quantity"] == 4
    assert [g["label"] for g in shop["groups"]][0] == "Obst & Gemüse"

    # Vorrat abhaken, Kinder dürfen das nicht
    assert tom.patch(f"/api/shopping/{items['Eier']['id']}", json={"in_pantry": True}).status_code == 403
    shop = mama.patch(f"/api/shopping/{items['Eier']['id']}", json={"in_pantry": True}).json()
    assert shop["pantry_count"] == 1

    # An Bring! senden: Eier fehlen, Spaghetti mit Spezifikation
    r = mama.post(f"/api/weeks/{week['id']}/shopping/bring")
    assert r.status_code == 200
    sent = {e.name: e.spec for e in mama.app.state.exporter.sent}
    assert "Eier" not in sent and sent["Spaghetti"] == "3 kg"
    assert mama.get("/api/weeks").json()["status"] == "synced"

    # Woche wieder öffnen -> Haken "im Vorrat" überlebt die Neuberechnung
    mama.post(f"/api/weeks/{week['id']}/reopen")
    mama.post(f"/api/weeks/{week['id']}/fix")
    shop = mama.get(f"/api/weeks/{week['id']}/shopping").json()
    eggs = next(i for g in shop["groups"] for i in g["items"] if i["name"] == "Eier")
    assert eggs["in_pantry"] is True


def test_fix_requires_all_days(family):
    mama = family["Mama"]
    week = mama.get("/api/weeks").json()
    r = mama.post(f"/api/weeks/{week['id']}/fix")
    assert r.status_code == 409 and len(r.json()["open_days"]) == 7


def test_spa_fallback_and_api_404(app, tmp_path):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html>app</html>")
    with TestClient(app) as c:
        assert c.get("/woche").text == "<html>app</html>"
        assert c.get("/api/unbekannt").status_code == 404
        assert c.get("/../etc/passwd").text == "<html>app</html>"
        assert c.get("/api/health").json() == {"status": "ok"}


def test_shopping_list_grows_with_planning(family):
    mama = family["Mama"]
    pool = recipes(mama)
    week = mama.get("/api/weeks").json()
    mon, tue = week["days"][0]["id"], week["days"][1]["id"]

    def items():
        shop = mama.get(f"/api/weeks/{week['id']}/shopping").json()
        return shop, {i["name"]: i for g in shop["groups"] for i in g["items"]}

    def plan(day_id, title):
        w = mama.post(f"/api/days/{day_id}/proposals", json={"recipe_id": pool[title]}).json()
        day = next(d for d in w["days"] if d["id"] == day_id)
        mama.post(f"/api/days/{day_id}/decide", json={"proposal_id": day["proposals"][0]["id"]})

    shop, _ = items()
    assert shop["groups"] == [] and shop["days_fixed"] == 0 and shop["days_total"] == 7

    # Schon der erste fixierte Tag erzeugt die Liste
    plan(mon, "Spaghetti Bolognese")
    shop, it = items()
    assert shop["days_fixed"] == 1 and it["Spaghetti"]["quantity"] == 500
    assert shop["pending_count"] == len(it)

    # Manuell ergänzen und Vorrat abhaken
    mama.post(f"/api/weeks/{week['id']}/shopping", json={"name": "Zahnpasta", "quantity": 1, "unit": "Stk"})
    mama.patch(f"/api/shopping/{it['Spaghetti']['id']}", json={"in_pantry": True})

    # Teilliste darf schon an Bring! gehen; Vorrat und Rest-Status bleiben
    assert mama.post(f"/api/weeks/{week['id']}/shopping/bring").status_code == 200
    assert mama.get("/api/weeks").json()["status"] == "planning"
    shop, it = items()
    assert shop["pending_count"] == 0
    assert mama.post(f"/api/weeks/{week['id']}/shopping/bring").status_code == 409

    # Zweiter Tag mit demselben Gericht: Menge steigt, Haken wird zurückgesetzt
    plan(tue, "Spaghetti Bolognese")
    shop, it2 = items()
    assert it2["Spaghetti"]["id"] == it["Spaghetti"]["id"]
    assert it2["Spaghetti"]["quantity"] == 1000 and it2["Spaghetti"]["in_pantry"] is False
    assert it2["Spaghetti"]["pending"] is True
    assert "Zahnpasta" in it2 and shop["days_fixed"] == 2

    # Erneuter Versand schickt nur das Geänderte
    mama.app.state.exporter.sent.clear()
    mama.post(f"/api/weeks/{week['id']}/shopping/bring")
    assert {e.name for e in mama.app.state.exporter.sent} == {
        n for n, i in it2.items() if i["pending"]
    }

    # Tag wieder öffnen: Menge sinkt, kein neuer Versandbedarf
    mama.post(f"/api/days/{tue}/reopen")
    shop, it3 = items()
    assert it3["Spaghetti"]["quantity"] == 500 and shop["pending_count"] == 0
    mama.post(f"/api/days/{mon}/reopen")
    _, it4 = items()
    assert set(it4) == {"Zahnpasta"}
