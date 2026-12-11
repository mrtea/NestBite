"""Bestelltage: Anbieter, Speisekarten, Abstimmung und Bestellungen."""

from fastapi import APIRouter
from sqlmodel import select

from ..deps import DB, AI, CurrentUser, Importer, Parent, SettingsDep
from ..models import MenuItem, OrderItem, Vendor, VendorProposal, VendorVote, utcnow
from ..schemas import (
    MenuImportIn,
    MenuImportOut,
    MenuItemIn,
    OrderDecideIn,
    OrderItemIn,
    OrderItemPatch,
    OrdererIn,
    VendorDetail,
    VendorIn,
    VendorNominateIn,
    VendorOut,
    VendorPatch,
    VoteIn,
    WeekOut,
)
from ..services import menu_import, ordering, voting
from ..services.errors import Conflict
from ..services.limits import Limits
from ..services.recipe_import import RecipeImporter
from .presenters import menu_item_out, vendor_detail, vendor_out, week_out
from .weeks import _respond

router = APIRouter(tags=["orders"])


def _day_order(session, day_id: int):
    day = voting.get_day(session, day_id)
    return day, ordering.require_order(session, day)


def _respond_day(session, day, user, settings) -> WeekOut:
    return _respond(session, day.week_id, user, settings)


# --------------------------------------------------------------------------- Anbieter
@router.get("/vendors", response_model=list[VendorOut])
def list_vendors(session: DB, _: CurrentUser):
    vendors = session.exec(select(Vendor).order_by(Vendor.name)).all()
    return [vendor_out(session, v) for v in vendors]


@router.get("/vendors/{vendor_id}", response_model=VendorDetail)
def get_vendor(vendor_id: int, session: DB, _: CurrentUser):
    return vendor_detail(session, ordering.get_vendor(session, vendor_id))


@router.post("/vendors", response_model=VendorDetail, status_code=201)
def create_vendor(body: VendorIn, session: DB, parent: Parent):
    vendor = Vendor(**body.model_dump(), created_by=parent.id)
    vendor.name = vendor.name.strip()
    session.add(vendor)
    session.commit()
    return vendor_detail(session, vendor)


@router.patch("/vendors/{vendor_id}", response_model=VendorDetail)
def patch_vendor(vendor_id: int, body: VendorPatch, session: DB, parent: Parent):
    vendor = ordering.get_vendor(session, vendor_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(vendor, key, value.strip() if isinstance(value, str) else value)
    session.add(vendor)
    session.commit()
    return vendor_detail(session, vendor)


@router.delete("/vendors/{vendor_id}", status_code=204)
def delete_vendor(vendor_id: int, session: DB, parent: Parent):
    vendor = ordering.get_vendor(session, vendor_id)
    in_use = session.exec(
        select(VendorProposal.id).where(VendorProposal.vendor_id == vendor.id)
    ).first()
    if in_use is not None:
        raise Conflict("Dieser Anbieter wurde schon vorgeschlagen und kann nicht gelöscht werden.")
    for m in session.exec(select(MenuItem).where(MenuItem.vendor_id == vendor.id)):
        session.delete(m)
    session.delete(vendor)
    session.commit()


def _replace_menu(session, vendor: Vendor, entries) -> int:
    for m in session.exec(select(MenuItem).where(MenuItem.vendor_id == vendor.id)):
        session.delete(m)
    session.flush()
    for pos, e in enumerate(entries):
        session.add(
            MenuItem(
                vendor_id=vendor.id,
                position=pos,
                section=e.section,
                number=e.number,
                name=e.name,
                variant=e.variant,
                description=e.description,
                price_cents=e.price_cents,
            )
        )
    vendor.menu_imported_at = utcnow()
    session.add(vendor)
    return len(entries)


@router.post("/vendors/import", response_model=MenuImportOut, status_code=201)
async def import_new_vendor(
    body: MenuImportIn, session: DB, parent: Parent, importer: Importer, ai: AI
):
    """Legt einen Anbieter samt Speisekarte aus einem Link an."""
    url = body.url.strip()
    draft = await menu_import.import_menu(url, importer, ai)
    vendor = Vendor(
        name=draft.vendor_name or "Neuer Anbieter",
        url=url,
        menu_url=url,
        phone=draft.phone,
        created_by=parent.id,
    )
    session.add(vendor)
    session.flush()
    count = _replace_menu(session, vendor, draft.entries)
    session.commit()
    return MenuImportOut(vendor=vendor_detail(session, vendor), imported=count)


@router.post("/vendors/{vendor_id}/menu/import", response_model=MenuImportOut)
async def reimport_menu(
    vendor_id: int,
    session: DB,
    parent: Parent,
    importer: Importer,
    ai: AI,
    body: MenuImportIn | None = None,
):
    """Ersetzt die Speisekarte durch den aktuellen Stand der Seite."""
    vendor = ordering.get_vendor(session, vendor_id)
    url = (body.url.strip() if body else "") or vendor.menu_url or vendor.url
    if not url:
        raise Conflict("Für diesen Anbieter ist kein Link hinterlegt.")
    draft = await menu_import.import_menu(url, importer, ai)
    vendor.menu_url = url
    count = _replace_menu(session, vendor, draft.entries)
    session.commit()
    return MenuImportOut(vendor=vendor_detail(session, vendor), imported=count)


@router.post("/vendors/{vendor_id}/menu", response_model=VendorDetail, status_code=201)
def add_menu_item(vendor_id: int, body: MenuItemIn, session: DB, parent: Parent):
    vendor = ordering.get_vendor(session, vendor_id)
    last = session.exec(
        select(MenuItem.position)
        .where(MenuItem.vendor_id == vendor.id)
        .order_by(MenuItem.position.desc())
    ).first()
    session.add(
        MenuItem(vendor_id=vendor.id, position=(last or 0) + 1, **body.model_dump())
    )
    session.commit()
    return vendor_detail(session, vendor)


@router.delete("/menu-items/{item_id}", response_model=VendorDetail)
def delete_menu_item(item_id: int, session: DB, parent: Parent):
    item = session.get(MenuItem, item_id)
    if not item:
        raise ordering.NotFound("Gericht nicht gefunden.")
    vendor = ordering.get_vendor(session, item.vendor_id)
    session.delete(item)
    session.commit()
    return vendor_detail(session, vendor)


# --------------------------------------------------------------------------- Bestelltag
@router.put("/days/{day_id}/order", response_model=WeekOut)
def make_order_day(day_id: int, session: DB, parent: Parent, settings: SettingsDep):
    day = voting.get_day(session, day_id)
    ordering.make_order_day(session, day)
    return _respond_day(session, day, parent, settings)


@router.delete("/days/{day_id}/order", response_model=WeekOut)
def remove_order_day(day_id: int, session: DB, parent: Parent, settings: SettingsDep):
    day = voting.get_day(session, day_id)
    ordering.remove_order_day(session, day)
    return _respond_day(session, day, parent, settings)


@router.post("/days/{day_id}/order/vendors", response_model=WeekOut, status_code=201)
def nominate_vendor(
    day_id: int, body: VendorNominateIn, session: DB, user: CurrentUser, settings: SettingsDep
):
    day, order = _day_order(session, day_id)
    ordering.nominate_vendor(session, order, body.vendor_id, user)
    return _respond_day(session, day, user, settings)


@router.delete("/order-proposals/{proposal_id}", response_model=WeekOut)
def remove_vendor_proposal(proposal_id: int, session: DB, user: CurrentUser, settings: SettingsDep):
    proposal, order = ordering.get_vendor_proposal(session, proposal_id)
    ordering.remove_vendor_proposal(session, proposal, order, user)
    return _respond_day(session, ordering.day_of(session, order), user, settings)


@router.put("/order-proposals/{proposal_id}/vote", response_model=WeekOut)
def vote_vendor(
    proposal_id: int, body: VoteIn, session: DB, user: CurrentUser, settings: SettingsDep
):
    proposal, order = ordering.get_vendor_proposal(session, proposal_id)
    ordering.set_vendor_vote(session, proposal, order, user, body.kind)
    return _respond_day(session, ordering.day_of(session, order), user, settings)


@router.post("/days/{day_id}/order/decide", response_model=WeekOut)
def decide_order(
    day_id: int, body: OrderDecideIn, session: DB, parent: Parent, settings: SettingsDep
):
    day, order = _day_order(session, day_id)
    ordering.decide(session, order, parent, body.proposal_id, body.orderer_id)
    return _respond_day(session, day, parent, settings)


@router.post("/days/{day_id}/order/reopen-voting", response_model=WeekOut)
def reopen_order_voting(day_id: int, session: DB, parent: Parent, settings: SettingsDep):
    day, order = _day_order(session, day_id)
    ordering.reopen_voting(session, order)
    return _respond_day(session, day, parent, settings)


@router.put("/days/{day_id}/order/orderer", response_model=WeekOut)
def set_orderer(day_id: int, body: OrdererIn, session: DB, parent: Parent, settings: SettingsDep):
    day, order = _day_order(session, day_id)
    ordering.set_orderer(session, order, body.orderer_id)
    return _respond_day(session, day, parent, settings)


@router.post("/days/{day_id}/order/place", response_model=WeekOut)
def place_order(day_id: int, session: DB, user: CurrentUser, settings: SettingsDep):
    day, order = _day_order(session, day_id)
    ordering.mark_placed(session, order, user)
    return _respond_day(session, day, user, settings)


@router.post("/days/{day_id}/order/reopen", response_model=WeekOut)
def reopen_order(day_id: int, session: DB, user: CurrentUser, settings: SettingsDep):
    day, order = _day_order(session, day_id)
    ordering.reopen_orders(session, order, user)
    return _respond_day(session, day, user, settings)


# --------------------------------------------------------------------------- Positionen
@router.post("/days/{day_id}/order/items", response_model=WeekOut, status_code=201)
def add_order_item(
    day_id: int, body: OrderItemIn, session: DB, user: CurrentUser, settings: SettingsDep
):
    day, order = _day_order(session, day_id)
    ordering.add_item(
        session,
        order,
        user,
        for_user_id=body.for_user_id,
        menu_item_id=body.menu_item_id,
        name=body.name,
        price_cents=body.price_cents,
        quantity=body.quantity,
        note=body.note,
    )
    return _respond_day(session, day, user, settings)


@router.patch("/order-items/{item_id}", response_model=WeekOut)
def patch_order_item(
    item_id: int, body: OrderItemPatch, session: DB, user: CurrentUser, settings: SettingsDep
):
    item, order = ordering.get_item(session, item_id)
    ordering.update_item(session, item, order, user, quantity=body.quantity, note=body.note)
    return _respond_day(session, ordering.day_of(session, order), user, settings)


@router.delete("/order-items/{item_id}", response_model=WeekOut)
def delete_order_item(item_id: int, session: DB, user: CurrentUser, settings: SettingsDep):
    item, order = ordering.get_item(session, item_id)
    ordering.remove_item(session, item, order, user)
    return _respond_day(session, ordering.day_of(session, order), user, settings)
