"""Ersteinrichtung, Profilauswahl, PIN-Login, Logout und App-Metadaten."""

from fastapi import APIRouter, HTTPException, Request, Response
from sqlmodel import select

from ..deps import DB, CurrentUser, SettingsDep
from ..models import Role, User
from ..schemas import CategoryOut, LoginIn, MetaOut, SetupIn, UserOut
from ..seed import seed_example_recipes
from ..services import auth
from ..services.planning import next_week_start, today
from ..services.units import KNOWN_UNITS
from .presenters import categories

router = APIRouter(tags=["auth"])


def user_out(u: User) -> UserOut:
    return UserOut(id=u.id, name=u.name, role=u.role, color=u.color)


def _has_users(session) -> bool:
    return session.exec(select(User).limit(1)).first() is not None


@router.get("/meta", response_model=MetaOut)
def meta(request: Request, session: DB, settings: SettingsDep):
    t = today(settings.tz)
    return MetaOut(
        needs_setup=not _has_users(session),
        ai_enabled=request.app.state.ai.available,
        bring_enabled=request.app.state.exporter.available,
        bring_list_name=settings.bring_list_name,
        categories=[CategoryOut(**c.model_dump()) for c in categories(session)],
        units=[u for u in KNOWN_UNITS if u],
        today=t,
        next_week_start=next_week_start(t),
    )


@router.post("/setup", response_model=list[UserOut], status_code=201)
def setup(body: SetupIn, session: DB):
    """Einmalige Ersteinrichtung: nur möglich, solange es keine Benutzer gibt."""
    if _has_users(session):
        raise HTTPException(status_code=409, detail="Die App ist bereits eingerichtet.")
    if not any(u.role == Role.PARENT for u in body.users):
        raise HTTPException(status_code=400, detail="Mindestens ein Elternteil ist nötig.")
    names = [u.name.strip().casefold() for u in body.users]
    if len(set(names)) != len(names):
        raise HTTPException(status_code=400, detail="Namen müssen eindeutig sein.")
    users = []
    for u in body.users:
        user = User(name=u.name.strip(), role=u.role, color=u.color, pin_hash=auth.hash_pin(u.pin))
        session.add(user)
        users.append(user)
    session.flush()
    if body.example_recipes:
        seed_example_recipes(session)
    session.commit()
    return [user_out(u) for u in users]


@router.get("/auth/profiles", response_model=list[UserOut])
def profiles(session: DB):
    """Öffentlich: Profile für den Anmeldebildschirm (ohne PIN-Daten)."""
    users = session.exec(select(User).order_by(User.role.desc(), User.name)).all()
    return [user_out(u) for u in users]


@router.post("/auth/login", response_model=UserOut)
def login(body: LoginIn, response: Response, session: DB, settings: SettingsDep):
    user = session.get(User, body.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Profil nicht gefunden.")
    token = auth.login(session, settings, user, body.pin)
    response.set_cookie(
        settings.cookie_name,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return user_out(user)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, session: DB, settings: SettingsDep):
    auth.logout(session, request.cookies.get(settings.cookie_name))
    response.delete_cookie(settings.cookie_name, path="/")


@router.get("/auth/me", response_model=UserOut)
def me(user: CurrentUser):
    return user_out(user)
