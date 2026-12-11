"""FastAPI-App: API unter /api, gebautes Frontend (PWA) unter /.

Start: uvicorn app.main:create_app --factory
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from .api import auth, orders, recipes, shopping, users, weeks
from .config import Settings, get_settings
from .db import init_db, make_engine
from .services.ai_provider import build_ai_provider
from .services.bring_service import build_exporter
from .services.errors import DomainError
from .services.recipe_import import RecipeImporter

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Diese Dateien dürfen nicht lange gecacht werden, sonst sehen iPhones
# nach einem Update weiter die alte App.
_NO_CACHE = {"index.html", "sw.js", "registerSW.js", "manifest.webmanifest"}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(app.state.engine)
        yield
        app.state.engine.dispose()

    app = FastAPI(
        title="Familien-Essensplaner",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.engine = make_engine(settings.database_url)
    app.state.ai = build_ai_provider(settings)
    app.state.exporter = build_exporter(settings)
    app.state.importer = RecipeImporter()

    @app.exception_handler(DomainError)
    async def domain_error_handler(_: Request, exc: DomainError):
        return JSONResponse(
            status_code=exc.status_code, content={"detail": exc.message, **exc.details}
        )

    api = APIRouter(prefix="/api")

    @api.get("/health", include_in_schema=False)
    def health():
        with app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok"}

    for module in (auth, users, recipes, weeks, orders, shopping):
        api.include_router(module.router)
    app.include_router(api)

    _mount_frontend(app, settings.static_dir)
    return app


def _mount_frontend(app: FastAPI, static_dir: Path) -> None:
    """Liefert das Vite-Build aus; unbekannte Pfade fallen auf index.html
    zurück (Client-seitiges Routing). /api wird nie überdeckt."""
    root = static_dir.resolve()
    index = root / "index.html"

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/") or path == "api":
            return JSONResponse(status_code=404, content={"detail": "Nicht gefunden."})
        if not index.exists():
            return JSONResponse(
                status_code=503,
                content={"detail": "Frontend nicht gebaut (siehe README, Abschnitt Entwicklung)."},
            )
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return _file(candidate)
        return _file(index)


def _file(path: Path) -> FileResponse:
    if path.name in _NO_CACHE:
        headers = {"Cache-Control": "no-cache"}
    elif "assets" in path.parts:
        headers = {"Cache-Control": "public, max-age=31536000, immutable"}
    else:
        headers = {"Cache-Control": "public, max-age=3600"}
    return FileResponse(path, headers=headers)
