"""Grenzen gegen „jeden Tag Sushi“: Preisstufe, Wochenbudget, Abwechslung,
Freigabe von Wünschen und Vorschlags-Kontingent der Kinder."""

import sqlite3

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _sushi(mama, price_level=3) -> int:
    r = mama.post("/api/recipes", json={"title": "Sushi", "price_level": price_level})
    assert r.status_code == 201 and r.json()["price_level"] == price_level
    return r.json()["id"]


def _days(client):
    return client.get("/api/weeks").json()["days"]


def test_only_parents_set_price_level(family):
    mama, lena = family["Mama"], family["Lena"]
    wish = lena.post("/api/recipes", json={"title": "Hummer", "price_level": 1}).json()
    assert wish["price_level"] == 2  # Kinder können die Preisstufe nicht setzen
    r = lena.put(f"/api/recipes/{wish['id']}", json={"title": "Hummer", "price_level": 1})
    assert r.json()["price_level"] == 2
    r = mama.put(f"/api/recipes/{wish['id']}", json={"title": "Hummer", "price_level": 3})
    assert r.json()["price_level"] == 3
    # Ohne Angabe bleibt die Preisstufe erhalten
    r = mama.put(f"/api/recipes/{wish['id']}", json={"title": "Hummer XXL"})
    assert r.json()["price_level"] == 3
    assert mama.post("/api/recipes", json={"title": "X", "price_level": 4}).status_code == 422


def test_expensive_budget_per_week(family):
    mama, lena, tom = family["Mama"], family["Lena"], family["Tom"]
    sushi = _sushi(mama)
    mon, tue, wed = (d["id"] for d in _days(mama)[:3])

    # Kinder schlagen Sushi für Montag und Dienstag vor; Montag gewinnt per Mehrheit
    lena.post(f"/api/days/{mon}/proposals", json={"recipe_id": sushi})
    lena.post(f"/api/days/{tue}/proposals", json={"recipe_id": sushi})
    w = mama.post(f"/api/days/{mon}/decide", json={}).json()
    assert w["days"][0]["chosen"]["title"] == "Sushi"
    assert w["expensive_used"] == 1 and w["expensive_max"] == 1

    # Budget ausgeschöpft: Dienstag nicht per Mehrheit, Hinweis am Vorschlag
    tue_prop = w["days"][1]["proposals"][0]
    assert "Budget für teure Gerichte" in tue_prop["limit_hint"]
    r = mama.post(f"/api/days/{tue}/decide", json={})
    assert r.status_code == 409 and r.json()["blocked"] == [tue_prop["id"]]
    auto = mama.post(f"/api/weeks/{w['id']}/auto-decide").json()
    assert tue in auto["blocked"]

    # Kinder können Sushi auch nicht mehr neu vorschlagen
    r = tom.post(f"/api/days/{wed}/proposals", json={"recipe_id": sushi})
    assert r.status_code == 409 and "Budget" in r.json()["detail"]

    # Eltern dürfen bewusst abweichen (Geburtstag)
    w = mama.post(f"/api/days/{tue}/decide", json={"proposal_id": tue_prop["id"]}).json()
    assert w["days"][1]["chosen"]["title"] == "Sushi"
    assert w["expensive_used"] == 2
    assert mama.post(f"/api/days/{wed}/proposals", json={"recipe_id": sushi}).status_code == 201


def test_budget_frees_up_when_day_reopened(family):
    mama, lena = family["Mama"], family["Lena"]
    sushi = _sushi(mama)
    mon, tue = (d["id"] for d in _days(mama)[:2])
    lena.post(f"/api/days/{mon}/proposals", json={"recipe_id": sushi})
    mama.post(f"/api/days/{mon}/decide", json={})
    assert lena.post(f"/api/days/{tue}/proposals", json={"recipe_id": sushi}).status_code == 409
    mama.post(f"/api/days/{mon}/reopen")
    assert lena.post(f"/api/days/{tue}/proposals", json={"recipe_id": sushi}).status_code == 201


def test_cheap_recipe_not_limited_by_budget(family):
    mama, lena = family["Mama"], family["Lena"]
    sushi = _sushi(mama)
    pool = {r["title"]: r["id"] for r in mama.get("/api/recipes").json()}
    mon, tue = (d["id"] for d in _days(mama)[:2])
    lena.post(f"/api/days/{mon}/proposals", json={"recipe_id": sushi})
    mama.post(f"/api/days/{mon}/decide", json={})
    lena.post(f"/api/days/{tue}/proposals", json={"recipe_id": pool["Pfannkuchen mit Apfelmus"]})
    w = mama.post(f"/api/days/{tue}/decide", json={}).json()
    assert w["days"][1]["chosen"]["title"] == "Pfannkuchen mit Apfelmus"


def test_unreleased_wish_cannot_win_by_majority(family):
    mama, lena, tom = family["Mama"], family["Lena"], family["Tom"]
    wish = lena.post("/api/recipes", json={"title": "Sushi"}).json()
    mon = _days(mama)[0]["id"]
    w = lena.post(f"/api/days/{mon}/proposals", json={"recipe_id": wish["id"]}).json()
    prop = w["days"][0]["proposals"][0]
    tom.put(f"/api/proposals/{prop['id']}/vote", json={"kind": "favorite"})
    assert "noch ein Wunsch" in prop["limit_hint"]
    assert mama.post(f"/api/days/{mon}/decide", json={}).status_code == 409

    # Nach der Freigabe (Eltern setzen dabei die Preisstufe) zählt die Mehrheit
    mama.put(f"/api/recipes/{wish['id']}", json={"title": "Sushi", "price_level": 3})
    mama.post(f"/api/recipes/{wish['id']}/activate")
    w = mama.post(f"/api/days/{mon}/decide", json={}).json()
    assert w["days"][0]["chosen"]["title"] == "Sushi"


def test_child_proposal_quota(app, tmp_path):
    settings = app.state.settings.model_copy(update={"child_proposals_per_week": 2})
    app.state.settings = settings
    with TestClient(app) as c:
        c.post("/api/setup", json={"users": [
            {"name": "Mama", "role": "parent", "pin": "1111"},
            {"name": "Lena", "role": "child", "pin": "3333"},
        ]})
        ids = {u["name"]: u["id"] for u in c.get("/api/auth/profiles").json()}
        c.post("/api/auth/login", json={"user_id": ids["Lena"], "pin": "3333"})
        pool = [r["id"] for r in c.get("/api/recipes").json()]
        days = [d["id"] for d in c.get("/api/weeks").json()["days"]]
        assert c.get("/api/weeks").json()["my_proposals_left"] == 2
        w = c.post(f"/api/days/{days[0]}/proposals", json={"recipe_id": pool[0]}).json()
        w = c.post(f"/api/days/{days[1]}/proposals", json={"recipe_id": pool[1]}).json()
        assert w["my_proposals_left"] == 0
        r = c.post(f"/api/days/{days[2]}/proposals", json={"recipe_id": pool[2]})
        assert r.status_code == 409 and "schon 2 Gerichte" in r.json()["detail"]
        # Zurückziehen gibt den Platz wieder frei
        c.delete(f"/api/proposals/{w['days'][0]['proposals'][0]['id']}")
        assert c.post(f"/api/days/{days[2]}/proposals", json={"recipe_id": pool[2]}).status_code == 201

        c.post("/api/auth/logout")
        c.post("/api/auth/login", json={"user_id": ids["Mama"], "pin": "1111"})
        assert c.get("/api/weeks").json()["my_proposals_left"] is None
        for d in days[3:7]:
            assert c.post(f"/api/days/{d}/proposals", json={"recipe_id": pool[0]}).status_code == 201


def test_existing_database_gets_price_level_column(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE recipe (id INTEGER PRIMARY KEY, title VARCHAR(120) NOT NULL)")
    con.execute("INSERT INTO recipe (title) VALUES ('Alt')")
    con.commit()
    con.close()
    settings = Settings(
        database_url=f"sqlite:///{db}", static_dir=tmp_path / "static", _env_file=None
    )
    with TestClient(create_app(settings)):
        pass
    con = sqlite3.connect(db)
    assert con.execute("SELECT price_level FROM recipe").fetchone() == (2,)
