import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.bring_service import BringEntry


class FakeExporter:
    available = True

    def __init__(self):
        self.sent: list[BringEntry] = []

    async def send(self, entries):
        self.sent.extend(entries)
        return len(entries)


@pytest.fixture
def app(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/test.db",
        cookie_secure=False,
        ai_api_key="",
        bring_email="",
        bring_password="",
        static_dir=tmp_path / "static",
        _env_file=None,
    )
    app = create_app(settings)
    app.state.exporter = FakeExporter()
    return app


FAMILY = [
    {"name": "Mama", "role": "parent", "pin": "1111"},
    {"name": "Papa", "role": "parent", "pin": "2222"},
    {"name": "Lena", "role": "child", "pin": "3333"},
    {"name": "Tom", "role": "child", "pin": "4444"},
]


@pytest.fixture
def family(app):
    """Richtet die Familie ein und liefert je Person einen angemeldeten Client."""
    with TestClient(app) as setup_client:
        r = setup_client.post("/api/setup", json={"users": FAMILY, "example_recipes": True})
        assert r.status_code == 201, r.text
        ids = {u["name"]: u["id"] for u in r.json()}

    clients = {}
    for member in FAMILY:
        c = TestClient(app)
        c.__enter__()
        r = c.post("/api/auth/login", json={"user_id": ids[member["name"]], "pin": member["pin"]})
        assert r.status_code == 200, r.text
        clients[member["name"]] = c
    clients["_ids"] = ids
    yield clients
    for name, c in clients.items():
        if name != "_ids":
            c.__exit__(None, None, None)
