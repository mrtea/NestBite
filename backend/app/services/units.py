"""Einheiten und Zutatennamen normalisieren, damit gleiche Zutaten summierbar sind."""

import re

# Alias -> (Basiseinheit, Faktor)
_UNIT_ALIASES: dict[str, tuple[str, float]] = {
    "g": ("g", 1),
    "gr": ("g", 1),
    "gramm": ("g", 1),
    "kg": ("g", 1000),
    "kilo": ("g", 1000),
    "kilogramm": ("g", 1000),
    "mg": ("g", 0.001),
    "ml": ("ml", 1),
    "milliliter": ("ml", 1),
    "cl": ("ml", 10),
    "dl": ("ml", 100),
    "l": ("ml", 1000),
    "liter": ("ml", 1000),
    "": ("Stk", 1),
    "stk": ("Stk", 1),
    "stk.": ("Stk", 1),
    "stück": ("Stk", 1),
    "stueck": ("Stk", 1),
    "x": ("Stk", 1),
    "el": ("EL", 1),
    "esslöffel": ("EL", 1),
    "tl": ("TL", 1),
    "teelöffel": ("TL", 1),
    "prise": ("Prise", 1),
    "prisen": ("Prise", 1),
    "pck": ("Pck", 1),
    "pck.": ("Pck", 1),
    "päckchen": ("Pck", 1),
    "packung": ("Pck", 1),
    "dose": ("Dose", 1),
    "dosen": ("Dose", 1),
    "bund": ("Bund", 1),
    "zehe": ("Zehe", 1),
    "zehen": ("Zehe", 1),
    "becher": ("Becher", 1),
    "glas": ("Glas", 1),
    "gläser": ("Glas", 1),
    "scheibe": ("Scheibe", 1),
    "scheiben": ("Scheibe", 1),
    "dose(n)": ("Dose", 1),
}

KNOWN_UNITS = sorted({base for base, _ in _UNIT_ALIASES.values()})


def is_unit_word(word: str) -> bool:
    """True, wenn das Wort eine bekannte Einheit ist (z. B. 'kg', 'EL', 'Zehen')."""
    return word.strip().lower() not in ("", "x") and word.strip().lower() in _UNIT_ALIASES


def normalize_unit(unit: str | None, quantity: float | None) -> tuple[str, float | None]:
    """Liefert (Basiseinheit, umgerechnete Menge). Unbekannte Einheiten bleiben
    unverändert (Faktor 1), damit nichts verloren geht."""
    raw = (unit or "").strip()
    base, factor = _UNIT_ALIASES.get(raw.lower(), (raw, 1))
    if quantity is None:
        return base, None
    return base, quantity * factor


_SPACES = re.compile(r"\s+")


def name_key(name: str) -> str:
    """Vergleichsschlüssel für Zutaten: klein, ohne Mehrfach-Leerzeichen."""
    return _SPACES.sub(" ", name.strip().casefold())


def _fmt_number(value: float) -> str:
    rounded = round(value, 2)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def format_quantity(quantity: float | None, unit: str) -> str:
    """Menschenlesbare Menge, z. B. '1,5 kg', '750 g', '3 Stk', '' (nach Bedarf)."""
    if quantity is None:
        return ""
    if unit == "g" and quantity >= 1000:
        return f"{_fmt_number(quantity / 1000)} kg"
    if unit == "ml" and quantity >= 1000:
        return f"{_fmt_number(quantity / 1000)} l"
    return f"{_fmt_number(quantity)} {unit}".strip()
