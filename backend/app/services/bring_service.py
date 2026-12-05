"""Übertragung der Einkaufsliste an Bring! über die Bibliothek bring-api."""

import logging
from dataclasses import dataclass
from typing import Protocol
from uuid import uuid4

import aiohttp
from bring_api import Bring, BringAuthException, BringItemOperation, BringRequestException

from ..config import Settings
from .errors import DomainError, Unavailable

log = logging.getLogger(__name__)


@dataclass
class BringEntry:
    name: str  # wird zur Bring!-Artikelbezeichnung (deutsche Namen werden übersetzt)
    spec: str  # Spezifikation, z. B. "1 kg"


class ShoppingExporter(Protocol):
    @property
    def available(self) -> bool: ...

    async def send(self, entries: list[BringEntry]) -> int: ...


class DisabledExporter:
    available = False

    async def send(self, entries: list[BringEntry]) -> int:
        raise Unavailable("Bring! ist nicht konfiguriert (BRING_EMAIL/BRING_PASSWORD fehlen).")


class BringExporter:
    available = True

    def __init__(self, settings: Settings):
        self._email = settings.bring_email
        self._password = settings.bring_password
        self._list_name = settings.bring_list_name

    async def send(self, entries: list[BringEntry]) -> int:
        if not entries:
            return 0
        try:
            async with aiohttp.ClientSession() as http:
                bring = Bring(http, self._email, self._password)
                await bring.login()
                lists = (await bring.load_lists()).lists
                target = next(
                    (l for l in lists if l.name.casefold() == self._list_name.casefold()), None
                )
                if target is None:
                    names = ", ".join(l.name for l in lists) or "keine"
                    raise DomainError(
                        f"Bring!-Liste „{self._list_name}“ nicht gefunden (vorhanden: {names})."
                    )
                items = [
                    {"itemId": e.name, "spec": e.spec, "uuid": str(uuid4())} for e in entries
                ]
                await bring.batch_update_list(target.listUuid, items, BringItemOperation.ADD)
        except BringAuthException:
            raise Unavailable("Anmeldung bei Bring! fehlgeschlagen. Zugangsdaten prüfen.")
        except (BringRequestException, aiohttp.ClientError) as exc:
            log.warning("Bring!-Sync fehlgeschlagen: %s", exc)
            raise Unavailable("Bring! ist gerade nicht erreichbar. Bitte später erneut versuchen.")
        return len(entries)


def build_exporter(settings: Settings) -> ShoppingExporter:
    return BringExporter(settings) if settings.bring_enabled else DisabledExporter()
