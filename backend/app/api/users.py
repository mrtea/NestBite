"""Familienmitglieder verwalten (nur Eltern; eigene PIN darf jeder ändern)."""

from fastapi import APIRouter, HTTPException
from sqlmodel import select

from ..deps import DB, CurrentUser, Parent
from ..models import Role, User
from ..schemas import UserCreate, UserOut, UserUpdate
from ..services import auth
from .auth import user_out

router = APIRouter(prefix="/users", tags=["users"])


def _name_taken(session, name: str, exclude_id: int | None = None) -> bool:
    for u in session.exec(select(User)).all():
        if u.id != exclude_id and u.name.casefold() == name.strip().casefold():
            return True
    return False


def _parent_count(session) -> int:
    return len(session.exec(select(User).where(User.role == Role.PARENT)).all())


@router.get("", response_model=list[UserOut])
def list_users(session: DB, _: CurrentUser):
    return [user_out(u) for u in session.exec(select(User).order_by(User.name)).all()]


@router.post("", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, session: DB, _: Parent):
    if _name_taken(session, body.name):
        raise HTTPException(status_code=409, detail="Name ist schon vergeben.")
    user = User(
        name=body.name.strip(), role=body.role, color=body.color, pin_hash=auth.hash_pin(body.pin)
    )
    session.add(user)
    session.commit()
    return user_out(user)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserUpdate, session: DB, me: CurrentUser):
    user = session.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Profil nicht gefunden.")
    is_parent = me.role == Role.PARENT
    if not is_parent and (user.id != me.id or body.name or body.role or body.color):
        raise HTTPException(status_code=403, detail="Nur die eigene PIN kann geändert werden.")

    if body.name is not None:
        if _name_taken(session, body.name, exclude_id=user.id):
            raise HTTPException(status_code=409, detail="Name ist schon vergeben.")
        user.name = body.name.strip()
    if body.role is not None and body.role != user.role:
        if user.role == Role.PARENT and _parent_count(session) <= 1:
            raise HTTPException(status_code=409, detail="Es muss ein Elternteil bleiben.")
        user.role = body.role
    if body.color is not None:
        user.color = body.color
    if body.pin is not None:
        user.pin_hash = auth.hash_pin(body.pin)
        user.failed_logins = 0
        user.locked_until = None
        auth.logout_everywhere(session, user.id)
    session.add(user)
    session.commit()
    return user_out(user)


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: int, session: DB, me: Parent):
    user = session.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Profil nicht gefunden.")
    if user.id == me.id:
        raise HTTPException(status_code=409, detail="Das eigene Profil kann nicht gelöscht werden.")
    if user.role == Role.PARENT and _parent_count(session) <= 1:
        raise HTTPException(status_code=409, detail="Es muss ein Elternteil bleiben.")
    session.delete(user)
    session.commit()
