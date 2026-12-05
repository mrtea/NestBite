"""FastAPI-Abhängigkeiten: DB-Session, angemeldeter Benutzer, Rollen."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlmodel import Session

from .config import Settings
from .db import get_session
from .models import Role, User
from .services import auth
from .services.ai_provider import AIProvider
from .services.bring_service import ShoppingExporter
from .services.recipe_import import RecipeImporter

DB = Annotated[Session, Depends(get_session)]


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]


def current_user(request: Request, session: DB, settings: SettingsDep) -> User:
    user = auth.user_for_token(session, request.cookies.get(settings.cookie_name))
    if not user:
        raise HTTPException(status_code=401, detail="Bitte anmelden.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_parent(user: CurrentUser) -> User:
    if user.role != Role.PARENT:
        raise HTTPException(status_code=403, detail="Nur für Eltern.")
    return user


Parent = Annotated[User, Depends(require_parent)]


def get_ai(request: Request) -> AIProvider:
    return request.app.state.ai


def get_exporter(request: Request) -> ShoppingExporter:
    return request.app.state.exporter


def get_importer(request: Request) -> RecipeImporter:
    return request.app.state.importer


AI = Annotated[AIProvider, Depends(get_ai)]
Importer = Annotated[RecipeImporter, Depends(get_importer)]
Exporter = Annotated[ShoppingExporter, Depends(get_exporter)]
