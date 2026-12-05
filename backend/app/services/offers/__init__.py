"""Andockpunkt für regionale Supermarkt-Angebote (siehe ROADMAP.md, Meilenstein 1).

Noch ohne Funktion: Die Einkaufsliste fragt künftig einen OfferProvider nach
passenden Angeboten je Eintrag. Bis dahin liefert NoOffers nichts.
"""

from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass
class Offer:
    store: str  # z. B. "REWE Musterstraße"
    product: str  # Produktname laut Prospekt
    price_cents: int
    unit_price: str  # z. B. "0,98 €/kg"
    valid_from: date
    valid_to: date
    category_key: str | None = None


class OfferProvider(Protocol):
    async def offers_for(self, item_names: list[str], week_start: date) -> dict[str, list[Offer]]:
        """Liefert pro Zutatenname passende Angebote der Woche."""
        ...


class NoOffers:
    async def offers_for(self, item_names: list[str], week_start: date) -> dict[str, list[Offer]]:
        return {}
