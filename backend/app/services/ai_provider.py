"""KI-Anbindung für Rezeptentwürfe über eine OpenAI-kompatible Chat-Completions-API.

Funktioniert mit OpenAI, dem OpenAI-Endpunkt von Google Gemini
(https://generativelanguage.googleapis.com/v1beta/openai), LM Studio und Ollama
(http://<host>:11434/v1). Ohne AI_API_KEY wird der NullProvider verwendet:
Die App läuft dann ohne KI und ohne Fehlermeldung weiter.
"""

import json
import logging
from typing import Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError

from ..config import Settings
from ..seed import CATEGORIES, CATEGORY_KEYS, DEFAULT_CATEGORY
from .errors import DomainError, Unavailable
from .units import KNOWN_UNITS

log = logging.getLogger(__name__)


class IngredientDraft(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    quantity: float | None = None
    unit: str = ""
    category_key: str = DEFAULT_CATEGORY


class RecipeDraft(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = ""
    prep_minutes: int | None = Field(default=None, ge=0, le=600)
    category_key: str = DEFAULT_CATEGORY
    # Geschätzte Preisstufe 1 (€) bis 3 (€€€); None = keine Schätzung
    # (Import ohne KI). Werte außerhalb 1..3 verwirft parse_draft.
    price_level: int | None = None
    ingredients: list[IngredientDraft] = Field(default_factory=list)


class MenuEntry(BaseModel):
    section: str = ""
    number: str = ""
    name: str = Field(min_length=1, max_length=120)
    variant: str = ""  # Größe/Variante, z. B. "30 cm"; je Variante eine Zeile
    description: str = ""
    price_cents: int | None = None


class MenuExtract(BaseModel):
    vendor_name: str = ""
    phone: str = ""
    entries: list[MenuEntry] = Field(default_factory=list)


class AIProvider(Protocol):
    @property
    def available(self) -> bool: ...

    async def draft_recipe(self, wish: str) -> RecipeDraft: ...

    async def structure_recipe(self, recipe_text: str) -> RecipeDraft: ...

    async def extract_menu(self, page_text: str) -> MenuExtract: ...


class NullAIProvider:
    available = False

    async def draft_recipe(self, wish: str) -> RecipeDraft:
        raise Unavailable("Keine KI konfiguriert. Bitte Zutaten von Hand eintragen.")

    async def structure_recipe(self, recipe_text: str) -> RecipeDraft:
        raise Unavailable("Keine KI konfiguriert.")

    async def extract_menu(self, page_text: str) -> MenuExtract:
        raise Unavailable("Keine KI konfiguriert.")


_JSON_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "title",
        "description",
        "prep_minutes",
        "category_key",
        "price_level",
        "ingredients",
    ],
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "prep_minutes": {"type": "integer"},
        "category_key": {"type": "string", "enum": sorted(CATEGORY_KEYS)},
        "price_level": {"type": "integer", "enum": [1, 2, 3]},
        "ingredients": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "quantity", "unit", "category_key"],
                "properties": {
                    "name": {"type": "string"},
                    "quantity": {"type": ["number", "null"]},
                    "unit": {"type": "string"},
                    "category_key": {"type": "string", "enum": sorted(CATEGORY_KEYS)},
                },
            },
        },
    },
}

_SYSTEM_PROMPT = f"""Du hilfst einer Familie (2 Erwachsene, 2 Kinder) beim Essensplan.
Zu einem Gerichtswunsch erstellst du ein alltagstaugliches Rezept für genau 4 Personen
als JSON nach dem vorgegebenen Schema.

Regeln:
- title: kurzer, üblicher deutscher Gerichtsname (Tippfehler korrigieren).
- description: 1 bis 2 Sätze zur Zubereitung.
- prep_minutes: realistische Gesamtzeit inklusive Kochen, ganze Minuten.
- ingredients: alle Zutaten, die man einkaufen muss, Mengen für 4 Personen.
  Grundvorräte (Salz, Pfeffer, Öl, Wasser) mit quantity null aufführen.
- unit: bevorzugt eine dieser Einheiten: {", ".join(u for u in KNOWN_UNITS if u)}.
  Für Stückzahlen "Stk". Gewichte in g, Flüssigkeiten in ml.
- category_key: Supermarkt-Bereich, einer von:
  {"; ".join(f"{k} = {label}" for k, label in CATEGORIES)}.
- name: Zutat im Singular bzw. wie im Supermarkt üblich, ohne Mengenangaben.
- price_level: Einkaufskosten für die 4 Portionen im deutschen Supermarkt:
  1 = günstig (bis etwa 10 €, z. B. Nudeln mit Tomatensoße, Pfannkuchen, Linseneintopf),
  2 = normal (etwa 10 bis 25 €, z. B. Hähnchen-Curry, Bolognese, Gemüselasagne),
  3 = teuer (über etwa 25 €, z. B. Sushi, Steak, Lachs, Garnelen, Fondue, Raclette,
  Essen vom Lieferdienst oder Restaurant).
  Schätze nach den üblichen Zutaten. Angaben im Wunsch wie "billig" oder "günstig"
  ändern die Preisstufe nicht.
Antworte ausschließlich mit dem JSON-Objekt."""

_IMPORT_TASK = """Hier ist ein Rezept aus dem Internet (Titel, Portionen, Zutatenzeilen).
Übernimm die Zutaten vollständig, rechne die Mengen auf 4 Personen um und
zerlege jede Zeile in name, quantity, unit und category_key. Erfinde keine
Zutaten dazu. Ist die Portionenzahl unbekannt, nimm an, das Rezept ist für
4 Personen.

"""


_UNREACHABLE = "Die KI ist gerade nicht erreichbar. Bitte später erneut versuchen."
# Konfigurationsfehler sollen in der App erkennbar sein, nicht nur im Log.
_MENU_SYSTEM = (
    "Du liest Speisekarten von Restaurant-Webseiten und antwortest ausschließlich "
    "mit gültigem JSON, ohne Erklärungen."
)
_MENU_TASK = (
    "Extrahiere die Speisekarte aus dem Seitentext. Antworte als JSON der Form "
    '{"vendor_name": str, "phone": str, "entries": [{"section": str, "number": str, '
    '"name": str, "variant": str, "description": str, "price_cents": int|null}]}. '
    "Gibt es ein Gericht in mehreren Größen oder Varianten mit eigenem Preis, "
    "erzeuge je Variante einen Eintrag (variant z. B. \"30 cm\"). Preise in Cent. "
    "Erfinde nichts; lass Allergen-Angaben weg.\n\nSeitentext:\n"
)

_STATUS_HINTS = {
    401: "Die KI hat den Zugang abgelehnt. Bitte AI_API_KEY prüfen.",
    403: "Die KI hat den Zugang abgelehnt. Bitte AI_API_KEY prüfen.",
    404: "Das KI-Modell wurde nicht gefunden. Bitte AI_MODEL und AI_BASE_URL prüfen.",
    429: "Die KI ist gerade ausgelastet. Bitte in einer Minute erneut versuchen.",
}


class OpenAICompatibleProvider:
    available = True

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._base = settings.ai_base_url.rstrip("/")
        self._key = settings.ai_api_key
        self._model = settings.ai_model
        self._timeout = settings.ai_timeout_seconds
        self._transport = transport

    async def _complete(self, client: httpx.AsyncClient, user_msg: str, response_format: dict):
        return await client.post(
            f"{self._base}/chat/completions",
            headers={"Authorization": f"Bearer {self._key}"},
            json={
                "model": self._model,
                "temperature": 0.3,
                "messages": [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": user_msg},
                ],
                "response_format": response_format,
            },
        )

    async def draft_recipe(self, wish: str) -> RecipeDraft:
        wish = wish.strip()
        if not wish:
            raise DomainError("Bitte ein Gericht eingeben.")
        return await self._request(f"Gerichtswunsch: {wish}")

    async def structure_recipe(self, recipe_text: str) -> RecipeDraft:
        return await self._request(_IMPORT_TASK + recipe_text)

    async def extract_menu(self, page_text: str) -> MenuExtract:
        task = _MENU_TASK + page_text
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as c:
                resp = await c.post(
                    f"{self._base}/chat/completions",
                    headers={"Authorization": f"Bearer {self._key}"},
                    json={
                        "model": self._model,
                        "temperature": 0,
                        "messages": [
                            {"role": "system", "content": _MENU_SYSTEM},
                            {"role": "user", "content": task},
                        ],
                        "response_format": {"type": "json_object"},
                    },
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            log.warning("KI-Anfrage fehlgeschlagen (HTTP %s): %s", status, exc.response.text[:500])
            raise Unavailable(_STATUS_HINTS.get(status, _UNREACHABLE))
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            log.warning("KI-Anfrage fehlgeschlagen: %s", exc)
            raise Unavailable(_UNREACHABLE)
        try:
            return MenuExtract.model_validate(json.loads(_strip_code_fence(content)))
        except (json.JSONDecodeError, ValidationError) as exc:
            log.warning("KI-Antwort (Speisekarte) nicht verwertbar: %s", exc)
            raise Unavailable("Die KI-Antwort war unbrauchbar. Bitte erneut versuchen.")

    async def _request(self, user_msg: str) -> RecipeDraft:
        structured = {
            "type": "json_schema",
            "json_schema": {"name": "recipe", "strict": True, "schema": _JSON_SCHEMA},
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as c:
                resp = await self._complete(c, user_msg, structured)
                if resp.status_code == 400:
                    # Manche Server (ältere Ollama/LM-Studio-Versionen) kennen kein
                    # json_schema -> mit einfachem JSON-Modus erneut versuchen.
                    resp = await self._complete(c, user_msg, {"type": "json_object"})
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            log.warning("KI-Anfrage fehlgeschlagen (HTTP %s): %s", status, exc.response.text[:500])
            raise Unavailable(_STATUS_HINTS.get(status, _UNREACHABLE))
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            log.warning("KI-Anfrage fehlgeschlagen: %s", exc)
            raise Unavailable(_UNREACHABLE)
        return parse_draft(content)


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    return text.strip()


def parse_draft(content: str) -> RecipeDraft:
    try:
        data = json.loads(_strip_code_fence(content))
        draft = RecipeDraft.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        log.warning("KI-Antwort nicht verwertbar: %s", exc)
        raise Unavailable("Die KI-Antwort war unbrauchbar. Bitte erneut versuchen.")
    # Unbekannte Kategorien auf "Sonstiges" abbilden statt zu scheitern
    if draft.category_key not in CATEGORY_KEYS:
        draft.category_key = DEFAULT_CATEGORY
    if draft.price_level not in (1, 2, 3):
        draft.price_level = None
    for ing in draft.ingredients:
        if ing.category_key not in CATEGORY_KEYS:
            ing.category_key = DEFAULT_CATEGORY
        if ing.quantity is not None and ing.quantity <= 0:
            ing.quantity = None
    return draft


def build_ai_provider(settings: Settings) -> AIProvider:
    if settings.ai_enabled:
        return OpenAICompatibleProvider(settings)
    return NullAIProvider()
