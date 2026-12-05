"""Rezept aus einem Link übernehmen.

Fast alle Rezeptseiten (Chefkoch, Blogs, Zeitschriften) beschreiben ihr
Rezept für Suchmaschinen maschinenlesbar als schema.org/Recipe in JSON-LD.
Dieser Dienst lädt die Seite, liest diese Daten und macht daraus einen
RecipeDraft für 4 Personen. Die Zutatenzeilen ("500 g Nudeln") zerlegt die KI,
wenn sie konfiguriert ist, sonst ein einfacher Parser.

Der Abruf geht nur an öffentliche Adressen: Ziele im Heimnetz, auf localhost
oder Link-Local-Adressen (Cloud-Metadaten) werden abgelehnt, auch nach
Weiterleitungen.
"""

import asyncio
import html
import ipaddress
import json
import logging
import math
import re
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx

from ..seed import CATEGORY_KEYS, DEFAULT_CATEGORY
from .ai_provider import AIProvider, IngredientDraft, RecipeDraft
from .errors import DomainError, Unavailable
from .units import is_unit_word, normalize_unit

log = logging.getLogger(__name__)

SERVINGS = 4
MAX_BYTES = 3 * 1024 * 1024
MAX_REDIRECTS = 5
USER_AGENT = "Mozilla/5.0 (compatible; Essensplaner/0.1; Rezept-Import)"

Resolver = Callable[[str, int], Awaitable[list[str]]]


@dataclass
class ScrapedRecipe:
    title: str
    description: str = ""
    servings: int | None = None
    total_minutes: int | None = None
    ingredients: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- Abruf
async def _resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


class RecipeImporter:
    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = _resolve,
        timeout: float = 15.0,
    ):
        self._transport = transport
        self._resolver = resolver
        self._timeout = timeout

    async def _check_url(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise DomainError("Bitte einen vollständigen Link mit http:// oder https:// eingeben.")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        try:
            addresses = await self._resolver(parts.hostname, port)
        except OSError:
            raise DomainError("Die Adresse ist unbekannt. Ist der Link richtig?")
        if not addresses or not all(_is_public(a) for a in addresses):
            raise DomainError("Nur öffentliche Internetseiten können importiert werden.")

    async def fetch(self, url: str) -> str:
        url = url.strip()
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                transport=self._transport,
                follow_redirects=False,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
            ) as client:
                for _ in range(MAX_REDIRECTS + 1):
                    await self._check_url(url)
                    async with client.stream("GET", url) as resp:
                        if resp.is_redirect and "location" in resp.headers:
                            url = urljoin(url, resp.headers["location"])
                            continue
                        if resp.status_code >= 400:
                            raise DomainError(
                                f"Die Seite hat den Abruf abgelehnt (HTTP {resp.status_code})."
                            )
                        body = bytearray()
                        async for chunk in resp.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > MAX_BYTES:
                                raise DomainError("Die Seite ist zu groß für den Import.")
                        return body.decode(resp.encoding or "utf-8", errors="replace")
                raise DomainError("Zu viele Weiterleitungen.")
        except httpx.HTTPError as exc:
            log.warning("Rezept-Import von %s fehlgeschlagen: %s", url, exc)
            raise Unavailable("Die Seite ist gerade nicht erreichbar.")

    async def import_recipe(self, url: str, ai: AIProvider) -> RecipeDraft:
        page = await self.fetch(url)
        scraped = extract_recipe(page)
        if scraped is None or not scraped.ingredients:
            raise DomainError(
                "Auf dieser Seite wurde kein Rezept mit Zutatenliste gefunden. "
                "Bitte die Zutaten von Hand eintragen."
            )
        draft = None
        if ai.available:
            try:
                draft = await ai.structure_recipe(_as_text(scraped))
            except DomainError as exc:
                log.info("KI-Strukturierung fehlgeschlagen, nutze Parser: %s", exc.message)
        if draft is None or not draft.ingredients:
            draft = heuristic_draft(scraped)
        # Werte von der Seite haben Vorrang vor der Schätzung der KI.
        draft.title = scraped.title[:120] or draft.title
        if scraped.total_minutes:
            draft.prep_minutes = scraped.total_minutes
        intro = (scraped.description or draft.description).strip()[:1500]
        draft.description = f"{intro}\n\nQuelle: {url.strip()}".strip()
        return draft


def _as_text(r: ScrapedRecipe) -> str:
    lines = [f"Titel: {r.title}", f"Portionen: {r.servings or 'unbekannt'}", "Zutaten:"]
    lines += [f"- {line}" for line in r.ingredients]
    return "\n".join(lines)


# --------------------------------------------------------------------------- JSON-LD
_LD_JSON = re.compile(
    r"<script[^>]+type\s*=\s*[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)
_TAGS = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def _clean(value) -> str:
    if isinstance(value, list):
        value = " ".join(str(v) for v in value if v)
    if not isinstance(value, str):
        return ""
    text = html.unescape(_TAGS.sub(" ", html.unescape(value)))
    return _WS.sub(" ", text).strip()


def _is_recipe(node: dict) -> bool:
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return any(isinstance(k, str) and k.split("/")[-1] == "Recipe" for k in kinds)


def _find_recipe(node) -> dict | None:
    if isinstance(node, list):
        for item in node:
            if found := _find_recipe(item):
                return found
    elif isinstance(node, dict):
        if _is_recipe(node):
            return node
        for key in ("@graph", "mainEntity", "mainEntityOfPage", "itemListElement", "item"):
            if key in node and (found := _find_recipe(node[key])):
                return found
    return None


_DURATION = re.compile(
    r"P(?:(?P<d>\d+)D)?(?:T(?:(?P<h>\d+(?:\.\d+)?)H)?(?:(?P<m>\d+(?:\.\d+)?)M)?(?:\d+(?:\.\d+)?S)?)?$",
    re.IGNORECASE,
)


def parse_duration(value) -> int | None:
    """ISO-8601-Dauer wie 'PT1H20M' in Minuten."""
    if not isinstance(value, str):
        return None
    m = _DURATION.match(value.strip())
    if not m or not any(m.groupdict().values()):
        return None
    minutes = (
        int(m["d"] or 0) * 1440 + float(m["h"] or 0) * 60 + float(m["m"] or 0)
    )
    return int(round(minutes)) if 0 < minutes <= 600 else None


def parse_servings(value) -> int | None:
    values = value if isinstance(value, list) else [value]
    for v in values:
        if isinstance(v, (int, float)) and v > 0:
            return int(v)
        if isinstance(v, str) and (m := re.search(r"\d+", v)):
            n = int(m.group())
            if 0 < n <= 100:
                return n
    return None


def extract_recipe(page: str) -> ScrapedRecipe | None:
    for block in _LD_JSON.findall(page):
        try:
            data = json.loads(block.strip(), strict=False)
        except json.JSONDecodeError:
            continue
        node = _find_recipe(data)
        if node is None:
            continue
        raw_ingredients = node.get("recipeIngredient") or node.get("ingredients") or []
        if isinstance(raw_ingredients, str):
            raw_ingredients = [raw_ingredients]
        ingredients = [line for line in (_clean(i) for i in raw_ingredients) if line]
        total = parse_duration(node.get("totalTime"))
        if total is None:
            parts = [parse_duration(node.get(k)) for k in ("prepTime", "cookTime")]
            total = sum(p for p in parts if p) or None
        return ScrapedRecipe(
            title=_clean(node.get("name")) or "Importiertes Rezept",
            description=_clean(node.get("description")),
            servings=parse_servings(node.get("recipeYield") or node.get("yield")),
            total_minutes=total,
            ingredients=ingredients[:60],
        )
    return None


# --------------------------------------------------------------------------- Zutatenzeilen
_FRACTIONS = {"½": ".5", "¼": ".25", "¾": ".75", "⅓": ".33", "⅔": ".67", "⅛": ".125"}
_NUMBER = r"\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?"
_QTY = re.compile(
    rf"^(?P<q1>{_NUMBER})(?:\s*(?:-|–|bis)\s*(?P<q2>{_NUMBER}))?\s*(?P<rest>.*)$", re.IGNORECASE
)
# Einheiten, die es bei der Aggregation nicht gibt, die aber in Rezepten häufig sind
_EXTRA_UNITS = {
    "tasse": "Tasse", "tassen": "Tasse", "msp": "Msp.", "msp.": "Msp.",
    "handvoll": "Handvoll", "stange": "Stange", "stangen": "Stange",
    "kopf": "Kopf", "köpfe": "Kopf", "würfel": "Würfel", "tüte": "Tüte",
    "tüten": "Tüte", "schuss": "Schuss", "spritzer": "Spritzer",
    "zweig": "Zweig", "zweige": "Zweig", "blatt": "Blatt", "blätter": "Blatt",
    "knolle": "Knolle", "knollen": "Knolle", "rolle": "Rolle", "rollen": "Rolle",
    "pkt": "Pck", "pkt.": "Pck", "pack": "Pck", "packungen": "Pck",
}
_UNIT_PLURAL = re.compile(r"(?:\((?:n|s|e|en)\)|/n|/en|/s)$")
_FILLER = re.compile(r"^\s*(?:etwas|evtl\.?|eventuell|ggf\.?|n\.\s?B\.?|nach Belieben)\s+", re.I)
_PLURAL_MARK = re.compile(r"\((?:n|s|e|en|er|nen)\)", re.IGNORECASE)

# Grobe Zuordnung zum Supermarkt-Bereich, wenn keine KI hilft
_CATEGORY_WORDS: list[tuple[str, tuple[str, ...]]] = [
    ("gewuerze", ("salz", "pfeffer", "paprikapulver", "curry", "zimt", "muskat", "oregano",
                  "backpulver", "natron", "vanille", "zucker", "brühe", "gewürz", "chili")),
    ("konserven", ("dose", "passiert", "tomatenmark", "mais", "kidneybohnen", "kichererbsen",
                   "kokosmilch", "apfelmus")),
    ("tiefkuehl", ("tk-", "tiefkühl", "erbsen")),
    ("fleisch_fisch", ("hack", "fleisch", "hähnchen", "huhn", "pute", "rind", "schwein",
                       "speck", "schinken", "wurst", "lachs", "fisch", "thunfisch", "garnele")),
    ("kuehlregal", ("milch", "butter", "sahne", "quark", "joghurt", "käse", "ei", "eier",
                    "schmand", "crème", "creme", "mozzarella", "parmesan", "feta", "tofu")),
    ("obst_gemuese", ("zwiebel", "knoblauch", "tomate", "kartoffel", "möhre", "karotte",
                      "paprika", "zucchini", "gurke", "salat", "apfel", "äpfel", "banane",
                      "zitrone", "lauch", "porree", "sellerie", "brokkoli", "spinat", "pilz",
                      "champignon", "petersilie", "schnittlauch", "basilikum", "ingwer",
                      "aubergine", "kürbis")),
    ("getraenke", ("wasser", "mineralwasser", "saft", "wein", "bier")),
    ("backwaren", ("brot", "brötchen", "toast", "baguette", "wrap", "tortilla")),
    ("trockensortiment", ("mehl", "nudel", "spaghetti", "reis", "penne", "linsen", "öl",
                          "olivenöl", "rapsöl", "sonnenblumenöl", "essig", "haferflocken",
                          "senf", "ketchup", "sojasauce")),
]


def guess_category(name: str) -> str:
    words = re.findall(r"[\wäöüß-]+", name.casefold())
    for key, hints in _CATEGORY_WORDS:
        for hint in hints:
            if any(w == hint or (len(hint) > 3 and hint in w) for w in words):
                return key if key in CATEGORY_KEYS else DEFAULT_CATEGORY
    return DEFAULT_CATEGORY


def _number(text: str) -> float | None:
    text = text.replace(",", ".").replace(" ", "")
    try:
        if "/" in text:
            num, den = text.split("/", 1)
            return float(num) / float(den)
        return float(text)
    except (ValueError, ZeroDivisionError):
        return None


def parse_ingredient_line(line: str) -> IngredientDraft:
    """'1 ½ kg Kartoffeln, festkochend' -> Kartoffeln, 1500, g."""
    text = line.strip()
    for sym, dec in _FRACTIONS.items():
        text = re.sub(rf"(\d)\s*{sym}", lambda m: m.group(1) + dec, text)  # "1 ½" -> "1.5"
        text = text.replace(sym, "0" + dec)
    text = re.sub(r"^(\d+)\s+(\d+)/(\d+)", lambda m: str(int(m[1]) + int(m[2]) / int(m[3])), text)

    quantity: float | None = None
    rest = text
    if m := _QTY.match(text):
        q1, q2 = _number(m["q1"]), _number(m["q2"]) if m["q2"] else None
        quantity = max(q for q in (q1, q2) if q is not None) if (q1 or q2) else None
        rest = m["rest"]

    unit = ""
    first, _, after = rest.partition(" ")
    word = _UNIT_PLURAL.sub("", first.casefold())  # "Zehe/n" -> "zehe"
    if quantity is not None and after.strip():
        if word in _EXTRA_UNITS:
            unit, rest = _EXTRA_UNITS[word], after
        elif is_unit_word(word):
            unit, quantity = normalize_unit(word, quantity)
            rest = after
    if quantity is not None and not unit:
        unit = "Stk"

    main, _, note = (_PLURAL_MARK.sub("", part) for part in rest.partition(","))
    main = _FILLER.sub("", main)
    note = _WS.sub(" ", note.replace("(", " ").replace(")", " ")).strip(" -–:;.")
    name = _WS.sub(" ", main).strip(" -–:;.")
    name = (f"{name} ({note})" if note else name) or line.strip()
    return IngredientDraft(
        name=name[:80], quantity=quantity, unit=unit, category_key=guess_category(name)
    )


def _scale(quantity: float | None, unit: str, factor: float) -> float | None:
    if quantity is None:
        return None
    value = quantity * factor
    if unit in ("g", "ml"):
        return float(max(1, round(value)))
    return max(0.5, math.floor(value * 2 + 0.5) / 2)  # auf halbe Einheiten runden


def heuristic_draft(r: ScrapedRecipe) -> RecipeDraft:
    factor = SERVINGS / r.servings if r.servings else 1.0
    ingredients = []
    for line in r.ingredients:
        ing = parse_ingredient_line(line)
        ing.quantity = _scale(ing.quantity, ing.unit, factor)
        ingredients.append(ing)
    return RecipeDraft(
        title=r.title[:120] or "Importiertes Rezept",
        description=r.description,
        prep_minutes=r.total_minutes,
        category_key=DEFAULT_CATEGORY,
        ingredients=ingredients,
    )
