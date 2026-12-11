"""Speisekarte eines Anbieters aus einem Link übernehmen.

Viele Restaurantseiten beschreiben ihre Karte für Suchmaschinen maschinenlesbar
als schema.org/Menu (JSON-LD: Menu, MenuSection, MenuItem mit Offer). Diesen
Weg nutzen wir zuerst, er braucht keine KI. Gibt es keine solchen Daten, liest
die KI (falls konfiguriert) den Seitentext. Den Abruf übernimmt der
RecipeImporter, inklusive Schutz vor Zielen im Heimnetz.
"""

import html
import json
import logging
import re
from dataclasses import dataclass, field

from .ai_provider import AIProvider, MenuEntry
from .errors import DomainError
from .recipe_import import _LD_JSON, _TAGS, _WS, RecipeImporter, _clean

log = logging.getLogger(__name__)

MAX_ITEMS = 400
AI_TEXT_LIMIT = 30000


@dataclass
class MenuDraft:
    vendor_name: str = ""
    phone: str = ""
    entries: list[MenuEntry] = field(default_factory=list)


def _nodes(node):
    """Alle Dicts eines JSON-LD-Baums (flach, tief zuerst)."""
    if isinstance(node, list):
        for item in node:
            yield from _nodes(item)
    elif isinstance(node, dict):
        yield node
        for value in node.values():
            if isinstance(value, (dict, list)):
                yield from _nodes(value)


def _types(node: dict) -> set[str]:
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return {k.split("/")[-1] for k in kinds if isinstance(k, str)}


def _price_cents(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        text = str(value).strip().replace("€", "").replace(" ", "")
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        cents = round(float(text) * 100)
    except ValueError:
        return None
    return cents if 0 <= cents < 100_000 else None


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _strip_allergens(description: str) -> str:
    """Allergen-Hinweise ("· Allergene: …") gehören nicht in die Kurzbeschreibung."""
    return re.split(r"\s*[·|–-]?\s*Allergene\b", description, maxsplit=1)[0].strip(" ·|–-")


def _entries_for(item: dict, section: str) -> list[MenuEntry]:
    name = _clean(item.get("name"))
    if not name:
        return []
    base = dict(
        section=section[:80],
        number=_clean(item.get("identifier"))[:20],
        name=name[:120],
        description=_strip_allergens(_clean(item.get("description")))[:600],
    )
    offers = [o for o in _as_list(item.get("offers")) if isinstance(o, dict)]
    if not offers:
        return [MenuEntry(**base)]
    entries = []
    for offer in offers:
        price = offer.get("price")
        if price is None and isinstance(offer.get("priceSpecification"), dict):
            price = offer["priceSpecification"].get("price")
        entries.append(
            MenuEntry(**base, variant=_clean(offer.get("name"))[:40], price_cents=_price_cents(price))
        )
    return entries


def _walk_menu(node: dict, section: str, out: list[MenuEntry], seen: set[int]) -> None:
    if id(node) in seen:
        return
    seen.add(id(node))
    types = _types(node)
    if "MenuItem" in types:
        out.extend(_entries_for(node, section))
        return
    if "MenuSection" in types:
        section = _clean(node.get("name")) or section
    for key in ("hasMenuSection", "hasMenuItem"):
        for child in _as_list(node.get(key)):
            if isinstance(child, dict):
                _walk_menu(child, section, out, seen)


def extract_menu(page: str) -> MenuDraft | None:
    """Liest schema.org/Menu aus den JSON-LD-Blöcken der Seite."""
    draft = MenuDraft()
    seen: set[int] = set()
    for raw in _LD_JSON.findall(page):
        try:
            data = json.loads(html.unescape(raw) if "&quot;" in raw else raw)
        except ValueError:
            continue
        for node in _nodes(data):
            types = _types(node)
            if types & {"Restaurant", "FoodEstablishment", "LocalBusiness"} and not draft.vendor_name:
                draft.vendor_name = _clean(node.get("name"))[:80]
                draft.phone = _clean(node.get("telephone"))[:40]
            if "Menu" in types:
                _walk_menu(node, "", draft.entries, seen)
        if not draft.entries:  # MenuSection/MenuItem ohne umgebendes Menu
            for node in _nodes(data):
                if _types(node) & {"MenuSection", "MenuItem"}:
                    _walk_menu(node, "", draft.entries, seen)
    return draft if draft.entries else None


def page_text(page: str) -> str:
    page = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", page, flags=re.I | re.S)
    text = html.unescape(_TAGS.sub("\n", page))
    lines = [_WS.sub(" ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)[:AI_TEXT_LIMIT]


async def import_menu(url: str, importer: RecipeImporter, ai: AIProvider) -> MenuDraft:
    page = await importer.fetch(url)
    draft = extract_menu(page)
    if draft is None and ai.available:
        extracted = await ai.extract_menu(page_text(page))
        draft = MenuDraft(extracted.vendor_name, extracted.phone, extracted.entries)
    if draft is None or not draft.entries:
        raise DomainError(
            "Auf dieser Seite wurde keine Speisekarte gefunden. "
            "Die Gerichte können von Hand eingetragen werden."
            + ("" if ai.available else " (Die KI ist nicht eingerichtet.)")
        )
    draft.entries = draft.entries[:MAX_ITEMS]
    return draft
