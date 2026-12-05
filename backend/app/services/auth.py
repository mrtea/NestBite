"""PIN-Login mit Sperre nach Fehlversuchen und Server-Sessions."""

import hashlib
import re
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlmodel import Session, delete, select

from ..config import Settings
from ..models import AuthSession, User, utcnow
from .errors import DomainError, Forbidden

_hasher = PasswordHasher()
_PIN_RE = re.compile(r"^\d{4,8}$")


def validate_pin(pin: str) -> str:
    if not _PIN_RE.match(pin or ""):
        raise DomainError("Die PIN muss aus 4 bis 8 Ziffern bestehen.")
    return pin


def hash_pin(pin: str) -> str:
    return _hasher.hash(validate_pin(pin))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def login(session: Session, settings: Settings, user: User, pin: str) -> str:
    """Prüft die PIN und liefert ein neues Session-Token (Klartext, nur für das Cookie)."""
    now = utcnow()
    if user.locked_until and user.locked_until > now:
        minutes = int((user.locked_until - now).total_seconds() // 60) + 1
        raise Forbidden(f"Zu viele Fehlversuche. Bitte in {minutes} Minuten erneut versuchen.")

    try:
        _hasher.verify(user.pin_hash, pin or "")
    except (VerificationError, InvalidHashError):
        user.failed_logins += 1
        if user.failed_logins >= settings.login_max_failures:
            user.locked_until = now + timedelta(minutes=settings.login_lock_minutes)
            user.failed_logins = 0
        session.add(user)
        session.commit()
        raise Forbidden("Falsche PIN.")

    user.failed_logins = 0
    user.locked_until = None
    if _hasher.check_needs_rehash(user.pin_hash):
        user.pin_hash = _hasher.hash(pin)
    session.add(user)

    token = secrets.token_urlsafe(32)
    session.add(
        AuthSession(
            user_id=user.id,
            token_hash=_token_hash(token),
            expires_at=now + timedelta(days=settings.session_days),
        )
    )
    # Abgelaufene Sessions bei Gelegenheit aufräumen
    session.exec(delete(AuthSession).where(AuthSession.expires_at < now))
    session.commit()
    return token


def user_for_token(session: Session, token: str | None) -> User | None:
    if not token:
        return None
    auth = session.exec(
        select(AuthSession).where(AuthSession.token_hash == _token_hash(token))
    ).first()
    if not auth or auth.expires_at < utcnow():
        return None
    return session.get(User, auth.user_id)


def logout(session: Session, token: str | None) -> None:
    if token:
        session.exec(delete(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
        session.commit()


def logout_everywhere(session: Session, user_id: int) -> None:
    session.exec(delete(AuthSession).where(AuthSession.user_id == user_id))
