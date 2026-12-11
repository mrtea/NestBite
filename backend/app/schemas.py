"""Request- und Response-Modelle der API (getrennt von den Tabellen)."""

from datetime import date, datetime

from pydantic import BaseModel, Field

from .models import (
    Decision,
    DayStatus,
    OrderStatus,
    RecipeSource,
    RecipeStatus,
    Role,
    VoteKind,
    WeekStatus,
)


# --------------------------------------------------------------------------- users/auth
class UserOut(BaseModel):
    id: int
    name: str
    role: Role
    color: str


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    role: Role
    pin: str
    color: str = "#16a34a"


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    role: Role | None = None
    pin: str | None = None
    color: str | None = None


class SetupIn(BaseModel):
    users: list[UserCreate] = Field(min_length=1, max_length=12)
    example_recipes: bool = True


class LoginIn(BaseModel):
    user_id: int
    pin: str


# --------------------------------------------------------------------------- meta
class CategoryOut(BaseModel):
    key: str
    label: str
    sort_order: int


class MetaOut(BaseModel):
    needs_setup: bool
    ai_enabled: bool
    bring_enabled: bool
    bring_list_name: str
    categories: list[CategoryOut]
    units: list[str]
    today: date
    next_week_start: date


# --------------------------------------------------------------------------- recipes
class IngredientIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    quantity: float | None = Field(default=None, ge=0)
    unit: str = Field(default="", max_length=20)
    category_key: str | None = None


class IngredientOut(IngredientIn):
    id: int


class RecipeIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    prep_minutes: int | None = Field(default=None, ge=0, le=600)
    category_key: str | None = None
    source: RecipeSource = RecipeSource.MANUAL
    # Preisstufe 1 (€) bis 3 (€€€); nur Eltern dürfen sie setzen, sonst bleibt
    # sie unverändert (neue Rezepte: 2)
    price_level: int | None = Field(default=None, ge=1, le=3)
    ingredients: list[IngredientIn] = Field(default_factory=list, max_length=60)


class RecipeSummary(BaseModel):
    id: int
    title: str
    prep_minutes: int | None
    category_key: str | None
    price_level: int
    status: RecipeStatus
    source: RecipeSource
    created_by: int | None
    ingredient_count: int = 0


class RecipeOut(RecipeSummary):
    description: str
    ingredients: list[IngredientOut]


class AIDraftIn(BaseModel):
    wish: str = Field(min_length=2, max_length=200)


class ImportUrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


# --------------------------------------------------------------------------- weeks
class VoterOut(BaseModel):
    user_id: int
    kind: VoteKind


class ProposalOut(BaseModel):
    id: int
    recipe: RecipeSummary
    proposed_by: int | None
    vetoed: bool
    vetoed_by: int | None
    veto_reason: str
    score: int
    ups: int
    favorites: int
    voters: list[VoterOut]
    my_vote: VoteKind | None
    is_leader: bool
    # Warum der Vorschlag nicht per Mehrheit gewinnen kann (Budget, Abwechslung,
    # noch nicht freigegebener Wunsch); Eltern können ihn trotzdem "nehmen".
    limit_hint: str | None = None


# --------------------------------------------------------------------------- Bestellen
class VendorSummary(BaseModel):
    id: int
    name: str
    url: str
    phone: str
    delivers: bool
    note: str


class VendorOut(VendorSummary):
    menu_url: str
    menu_imported_at: datetime | None
    menu_count: int


class MenuItemOut(BaseModel):
    id: int
    section: str
    number: str
    name: str
    variant: str
    description: str
    price_cents: int | None
    label: str  # "12. Margherita (30 cm)"


class VendorDetail(VendorOut):
    menu: list[MenuItemOut]


class VendorIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(default="", max_length=500)
    phone: str = Field(default="", max_length=40)
    delivers: bool = False
    note: str = Field(default="", max_length=200)


class VendorPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    url: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=40)
    delivers: bool | None = None
    note: str | None = Field(default=None, max_length=200)


class MenuImportIn(BaseModel):
    url: str = Field(min_length=1, max_length=500)


class MenuImportOut(BaseModel):
    vendor: VendorDetail
    imported: int


class MenuItemIn(BaseModel):
    section: str = Field(default="", max_length=80)
    number: str = Field(default="", max_length=20)
    name: str = Field(min_length=1, max_length=120)
    variant: str = Field(default="", max_length=40)
    description: str = Field(default="", max_length=600)
    price_cents: int | None = Field(default=None, ge=0, le=100_000)


class VendorProposalOut(BaseModel):
    id: int
    vendor: VendorSummary
    proposed_by: int | None
    score: int
    ups: int
    favorites: int
    voters: list[VoterOut]
    my_vote: VoteKind | None
    is_leader: bool


class OrderItemOut(BaseModel):
    id: int
    user_id: int
    menu_item_id: int | None
    name: str
    price_cents: int | None
    quantity: int
    note: str


class OrderLineOut(BaseModel):
    name: str
    note: str
    quantity: int
    price_cents: int | None
    total_cents: int | None


class OrderSummaryOut(BaseModel):
    lines: list[OrderLineOut]
    total_cents: int | None
    count: int
    text: str  # kopierbare Sammelübersicht


class OrderOut(BaseModel):
    id: int
    status: OrderStatus
    vendor: VendorSummary | None
    orderer_id: int | None
    decided_by: int | None
    placed_at: datetime | None
    tie: bool
    proposals: list[VendorProposalOut]
    items: list[OrderItemOut]
    summary: OrderSummaryOut


class OrderDecideIn(BaseModel):
    proposal_id: int | None = None
    orderer_id: int | None = None


class OrdererIn(BaseModel):
    orderer_id: int | None = None


class OrderItemIn(BaseModel):
    menu_item_id: int | None = None
    name: str = Field(default="", max_length=160)
    price_cents: int | None = Field(default=None, ge=0, le=100_000)
    quantity: int = Field(default=1, ge=1, le=50)
    note: str = Field(default="", max_length=200)
    for_user_id: int | None = None


class OrderItemPatch(BaseModel):
    quantity: int | None = Field(default=None, ge=1, le=50)
    note: str | None = Field(default=None, max_length=200)


class VendorNominateIn(BaseModel):
    vendor_id: int


class DayOut(BaseModel):
    id: int
    date: date
    note: str
    status: DayStatus
    chosen_proposal_id: int | None
    chosen: RecipeSummary | None
    decision: Decision | None
    decided_by: int | None
    tie: bool
    proposals: list[ProposalOut]
    order: OrderOut | None = None  # gesetzt, wenn der Tag ein Bestelltag ist


class WeekOut(BaseModel):
    id: int
    week_start: date
    week_end: date
    status: WeekStatus
    fixed_at: datetime | None
    synced_at: datetime | None
    prev_start: date
    next_start: date
    days: list[DayOut]
    expensive_used: int  # fixierte €€€-Gerichte in der Woche
    expensive_max: int
    my_proposals_left: int | None  # Kontingent des Kindes; None = unbegrenzt


class NominateIn(BaseModel):
    recipe_id: int


class VoteIn(BaseModel):
    kind: VoteKind | None


class VetoIn(BaseModel):
    reason: str = Field(default="", max_length=200)


class DecideIn(BaseModel):
    proposal_id: int | None = None


class DayPatch(BaseModel):
    note: str = Field(default="", max_length=120)


class AutoDecideOut(BaseModel):
    decided: list[int]
    ties: list[int]
    empty: list[int]
    blocked: list[int]
    already: list[int]


class FixWeekOut(BaseModel):
    week: WeekOut
    warnings: list[str]


# --------------------------------------------------------------------------- shopping
class ShoppingItemOut(BaseModel):
    id: int
    name: str
    quantity: float | None
    unit: str
    display_quantity: str
    category_key: str | None
    sources: list[str]
    in_pantry: bool
    manual: bool
    synced_at: datetime | None
    pending: bool  # neu oder mehr als beim letzten Bring!-Versand


class ShoppingGroup(BaseModel):
    category_key: str
    label: str
    items: list[ShoppingItemOut]


class ShoppingOut(BaseModel):
    week_id: int
    week_start: date
    week_status: WeekStatus
    groups: list[ShoppingGroup]
    open_count: int
    pantry_count: int
    pending_count: int
    days_fixed: int
    days_total: int
    last_sync: datetime | None
    last_sync_error: str


class ShoppingPatch(BaseModel):
    in_pantry: bool | None = None
    name: str | None = Field(default=None, min_length=1, max_length=80)
    quantity: float | None = Field(default=None, ge=0)
    unit: str | None = Field(default=None, max_length=20)
    category_key: str | None = None


class ManualItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    quantity: float | None = Field(default=None, ge=0)
    unit: str = Field(default="", max_length=20)
    category_key: str | None = None


class BringResult(BaseModel):
    sent: int
    list_name: str
