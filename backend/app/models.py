"""Datenbankmodelle (SQLModel/SQLAlchemy, SQLite).

Bewusst ohne ORM-Relationships: Die Services laden, was sie brauchen,
mit expliziten Abfragen. Das hält die Modelle einfach und die Abfragen
nachvollziehbar.
"""

from datetime import date, datetime, timezone
from enum import StrEnum

from sqlalchemy import Column, ForeignKey, Integer, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def fk(target: str, ondelete: str = "CASCADE", nullable: bool = False, index: bool = True):
    """Fremdschlüssel mit ON DELETE-Verhalten (SQLite braucht PRAGMA foreign_keys)."""
    return Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey(target, ondelete=ondelete), nullable=nullable, index=index
        ),
    )


class Role(StrEnum):
    PARENT = "parent"
    CHILD = "child"


class RecipeStatus(StrEnum):
    WISH = "wish"  # von einem Kind eingereicht, noch nicht von den Eltern übernommen
    ACTIVE = "active"  # Teil des Rezept-Pools
    ARCHIVED = "archived"


class RecipeSource(StrEnum):
    MANUAL = "manual"
    AI = "ai"
    IMPORT = "import"  # aus einem Rezept-Link übernommen


class WeekStatus(StrEnum):
    PLANNING = "planning"
    FIXED = "fixed"
    SYNCED = "synced"  # Einkaufsliste wurde an Bring! gesendet


class DayStatus(StrEnum):
    OPEN = "open"  # noch kein Vorschlag
    VOTING = "voting"  # Vorschläge vorhanden, Abstimmung läuft
    FIXED = "fixed"


class Decision(StrEnum):
    VOTES = "votes"  # eindeutige Mehrheit
    TIEBREAK = "tiebreak"  # Patt, Elternteil hat entschieden
    PARENT = "parent"  # Elternteil hat abweichend von der Mehrheit entschieden


class VoteKind(StrEnum):
    UP = "up"  # 1 Punkt
    FAVORITE = "favorite"  # 2 Punkte, höchstens einer pro Person und Tag


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(unique=True, max_length=40)
    role: Role
    pin_hash: str
    color: str = Field(default="#16a34a", max_length=9)
    failed_logins: int = 0
    locked_until: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)


class AuthSession(SQLModel, table=True):
    __tablename__ = "auth_session"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = fk("user.id")
    token_hash: str = Field(unique=True, index=True)
    expires_at: datetime
    created_at: datetime = Field(default_factory=utcnow)


class Category(SQLModel, table=True):
    """Supermarkt-Bereich. Eigene Tabelle, damit später Markt-spezifische
    Zuordnungen (Gang-Reihenfolge, Angebots-Mapping) andocken können."""

    key: str = Field(primary_key=True, max_length=40)
    label: str
    sort_order: int = 0


class Recipe(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(index=True, max_length=120)
    description: str = ""
    prep_minutes: int | None = None
    category_key: str | None = Field(default=None, foreign_key="category.key")
    # Preisstufe 1 (€, günstig) bis 3 (€€€, teuer); setzen nur Eltern
    price_level: int = Field(default=2, ge=1, le=3)
    status: RecipeStatus = RecipeStatus.ACTIVE
    source: RecipeSource = RecipeSource.MANUAL
    created_by: int | None = fk("user.id", ondelete="SET NULL", nullable=True)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class RecipeIngredient(SQLModel, table=True):
    __tablename__ = "recipe_ingredient"

    id: int | None = Field(default=None, primary_key=True)
    recipe_id: int = fk("recipe.id")
    name: str = Field(max_length=80)
    quantity: float | None = None  # Menge für 4 Personen; None = "nach Bedarf"
    unit: str = Field(default="", max_length=20)
    category_key: str | None = Field(default=None, foreign_key="category.key")
    position: int = 0


class WeekPlan(SQLModel, table=True):
    __tablename__ = "week_plan"

    id: int | None = Field(default=None, primary_key=True)
    week_start: date = Field(unique=True, index=True)  # immer ein Montag
    status: WeekStatus = WeekStatus.PLANNING
    fixed_at: datetime | None = None
    fixed_by: int | None = fk("user.id", ondelete="SET NULL", nullable=True, index=False)
    synced_at: datetime | None = None


class DayPlan(SQLModel, table=True):
    """Eine gemeinsame Hauptmahlzeit (ab 16 Uhr) an einem Tag."""

    __tablename__ = "day_plan"
    __table_args__ = (UniqueConstraint("week_id", "date"),)

    id: int | None = Field(default=None, primary_key=True)
    week_id: int = fk("week_plan.id")
    date: date
    note: str = Field(default="", max_length=120)  # z. B. "Homeoffice", "Training bis 18 Uhr"
    # Kein FK, um den Zyklus day_plan <-> proposal zu vermeiden; die
    # Services halten die Referenz konsistent.
    chosen_proposal_id: int | None = None
    decision: Decision | None = None
    decided_by: int | None = fk("user.id", ondelete="SET NULL", nullable=True, index=False)
    decided_at: datetime | None = None


class Proposal(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("day_id", "recipe_id"),)

    id: int | None = Field(default=None, primary_key=True)
    day_id: int = fk("day_plan.id")
    recipe_id: int = fk("recipe.id")
    proposed_by: int | None = fk("user.id", ondelete="SET NULL", nullable=True, index=False)
    vetoed: bool = False
    vetoed_by: int | None = fk("user.id", ondelete="SET NULL", nullable=True, index=False)
    veto_reason: str = Field(default="", max_length=200)
    created_at: datetime = Field(default_factory=utcnow)


class Vote(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("proposal_id", "user_id"),)

    id: int | None = Field(default=None, primary_key=True)
    proposal_id: int = fk("proposal.id")
    user_id: int = fk("user.id")
    kind: VoteKind = VoteKind.UP
    created_at: datetime = Field(default_factory=utcnow)


class ShoppingItem(SQLModel, table=True):
    __tablename__ = "shopping_item"

    id: int | None = Field(default=None, primary_key=True)
    week_id: int = fk("week_plan.id")
    name: str = Field(max_length=80)
    quantity: float | None = None
    unit: str = ""
    category_key: str | None = Field(default=None, foreign_key="category.key")
    # JSON-Liste der Rezepttitel, aus denen die Zutat stammt (nur Anzeige)
    sources: str = "[]"
    in_pantry: bool = False  # "haben wir schon" -> wird nicht an Bring! gesendet
    manual: bool = False  # von Hand ergänzt, bleibt bei Neuberechnung erhalten
    synced_at: datetime | None = None
    # Menge, die zuletzt an Bring! gesendet wurde (für "neu/geändert seit Versand")
    synced_quantity: float | None = None


class BringSyncLog(SQLModel, table=True):
    __tablename__ = "bring_sync_log"

    id: int | None = Field(default=None, primary_key=True)
    week_id: int = fk("week_plan.id")
    user_id: int | None = fk("user.id", ondelete="SET NULL", nullable=True, index=False)
    at: datetime = Field(default_factory=utcnow)
    item_count: int = 0
    ok: bool = True
    error: str = ""


# --------------------------------------------------------------------------- Bestellen
class OrderStatus(StrEnum):
    VOTING = "voting"  # Abstimmung über den Anbieter läuft
    ORDERING = "ordering"  # Anbieter steht fest, alle tragen ihre Bestellung ein
    PLACED = "placed"  # der Besteller hat bestellt, Bestellungen sind gesperrt


class Vendor(SQLModel, table=True):
    """Anbieter, bei dem an Bestelltagen bestellt wird (Lieferdienst oder Abholung)."""

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=80, index=True)
    url: str = Field(default="", max_length=500)  # Webseite bzw. Bestellseite
    menu_url: str = Field(default="", max_length=500)  # Quelle des Speisekarten-Imports
    phone: str = Field(default="", max_length=40)
    delivers: bool = False  # False = Abholung/Telefon, True = Lieferung
    note: str = Field(default="", max_length=200)
    menu_imported_at: datetime | None = None
    created_by: int | None = fk("user.id", ondelete="SET NULL", nullable=True, index=False)
    created_at: datetime = Field(default_factory=utcnow)


class MenuItem(SQLModel, table=True):
    """Ein Gericht der Speisekarte. Gibt es Größen, gibt es je Größe eine Zeile."""

    __tablename__ = "menu_item"

    id: int | None = Field(default=None, primary_key=True)
    vendor_id: int = fk("vendor.id")
    position: int = 0
    section: str = Field(default="", max_length=80)
    number: str = Field(default="", max_length=20)
    name: str = Field(max_length=120)
    variant: str = Field(default="", max_length=40)  # z. B. "30 cm", "Groß"
    description: str = Field(default="", max_length=600)
    price_cents: int | None = None


class OrderDay(SQLModel, table=True):
    """Markiert einen Tag als Bestelltag (statt Kochen)."""

    __tablename__ = "order_day"

    id: int | None = Field(default=None, primary_key=True)
    day_id: int = fk("day_plan.id")
    status: OrderStatus = OrderStatus.VOTING
    vendor_id: int | None = fk("vendor.id", ondelete="SET NULL", nullable=True, index=False)
    orderer_id: int | None = fk("user.id", ondelete="SET NULL", nullable=True, index=False)
    decided_by: int | None = fk("user.id", ondelete="SET NULL", nullable=True, index=False)
    placed_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)

    __table_args__ = (UniqueConstraint("day_id"),)


class VendorProposal(SQLModel, table=True):
    __tablename__ = "vendor_proposal"
    __table_args__ = (UniqueConstraint("order_day_id", "vendor_id"),)

    id: int | None = Field(default=None, primary_key=True)
    order_day_id: int = fk("order_day.id")
    vendor_id: int = fk("vendor.id")
    proposed_by: int | None = fk("user.id", ondelete="SET NULL", nullable=True, index=False)
    created_at: datetime = Field(default_factory=utcnow)


class VendorVote(SQLModel, table=True):
    __tablename__ = "vendor_vote"
    __table_args__ = (UniqueConstraint("proposal_id", "user_id"),)

    id: int | None = Field(default=None, primary_key=True)
    proposal_id: int = fk("vendor_proposal.id")
    user_id: int = fk("user.id")
    kind: VoteKind = VoteKind.UP


class OrderItem(SQLModel, table=True):
    """Eine Position der Bestellung einer Person."""

    __tablename__ = "order_item"

    id: int | None = Field(default=None, primary_key=True)
    order_day_id: int = fk("order_day.id")
    user_id: int = fk("user.id")
    menu_item_id: int | None = fk("menu_item.id", ondelete="SET NULL", nullable=True, index=False)
    name: str = Field(max_length=160)  # Name samt Größe, auch bei Freitext
    price_cents: int | None = None  # Einzelpreis
    quantity: int = 1
    note: str = Field(default="", max_length=200)  # z. B. "ohne Zwiebeln"
    created_at: datetime = Field(default_factory=utcnow)
