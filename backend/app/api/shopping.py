"""Einkaufsliste der Woche: gruppiert anzeigen, abhaken, ergänzen, an Bring! senden."""

from fastapi import APIRouter, HTTPException
from sqlmodel import col, select

from ..deps import DB, CurrentUser, Exporter, Parent, SettingsDep
from ..models import BringSyncLog, OrderStatus, ShoppingItem, WeekPlan, WeekStatus, utcnow
from ..schemas import (
    BringResult,
    ManualItemIn,
    ShoppingGroup,
    ShoppingOut,
    ShoppingPatch,
)
from ..seed import DEFAULT_CATEGORY
from ..services import ordering
from ..services.aggregation import is_pending, rebuild_shopping_list
from ..services.bring_service import BringEntry
from ..services.errors import DomainError
from ..services.planning import week_days
from ..services.units import format_quantity, normalize_unit
from .presenters import categories, shopping_item_out

router = APIRouter(tags=["shopping"])


def _week(session, week_id: int) -> WeekPlan:
    week = session.get(WeekPlan, week_id)
    if not week:
        raise HTTPException(status_code=404, detail="Woche nicht gefunden.")
    return week


def _item(session, item_id: int) -> ShoppingItem:
    item = session.get(ShoppingItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden.")
    return item


def shopping_out(session, week: WeekPlan) -> ShoppingOut:
    items = session.exec(
        select(ShoppingItem).where(ShoppingItem.week_id == week.id).order_by(col(ShoppingItem.name))
    ).all()
    cats = categories(session)
    groups = []
    for cat in cats:
        in_cat = [
            i for i in items if (i.category_key or DEFAULT_CATEGORY) == cat.key
        ]
        if in_cat:
            groups.append(
                ShoppingGroup(
                    category_key=cat.key,
                    label=cat.label,
                    items=[shopping_item_out(i) for i in in_cat],
                )
            )
    days = week_days(session, week)
    last = session.exec(
        select(BringSyncLog)
        .where(BringSyncLog.week_id == week.id)
        .order_by(col(BringSyncLog.at).desc())
    ).first()
    return ShoppingOut(
        week_id=week.id,
        week_start=week.week_start,
        week_status=week.status,
        groups=groups,
        open_count=sum(1 for i in items if not i.in_pantry),
        pantry_count=sum(1 for i in items if i.in_pantry),
        pending_count=sum(1 for i in items if is_pending(i)),
        days_fixed=sum(
            1
            for d in days
            if d.chosen_proposal_id is not None
            or ((o := ordering.get_order(session, d.id)) and o.status != OrderStatus.VOTING)
        ),
        days_total=len(days),
        last_sync=last.at if last else None,
        last_sync_error="" if not last or last.ok else last.error,
    )


@router.get("/weeks/{week_id}/shopping", response_model=ShoppingOut)
def get_shopping(week_id: int, session: DB, _: CurrentUser):
    return shopping_out(session, _week(session, week_id))


@router.post("/weeks/{week_id}/shopping/rebuild", response_model=ShoppingOut)
def rebuild(week_id: int, session: DB, _: Parent):
    """Neu abgleichen, z. B. nachdem ein Rezept nachträglich ergänzt wurde."""
    week = _week(session, week_id)
    rebuild_shopping_list(session, week)
    session.commit()
    return shopping_out(session, week)


@router.post("/weeks/{week_id}/shopping", response_model=ShoppingOut, status_code=201)
def add_manual(week_id: int, body: ManualItemIn, session: DB, _: Parent):
    week = _week(session, week_id)
    unit, qty = normalize_unit(body.unit, body.quantity)
    session.add(
        ShoppingItem(
            week_id=week.id,
            name=body.name.strip(),
            quantity=qty,
            unit=unit,
            category_key=body.category_key,
            manual=True,
        )
    )
    session.commit()
    return shopping_out(session, week)


@router.patch("/shopping/{item_id}", response_model=ShoppingOut)
def patch_item(item_id: int, body: ShoppingPatch, session: DB, _: Parent):
    item = _item(session, item_id)
    fields = body.model_fields_set
    if "in_pantry" in fields and body.in_pantry is not None:
        item.in_pantry = body.in_pantry
    if "name" in fields and body.name:
        item.name = body.name.strip()
    if "category_key" in fields:
        item.category_key = body.category_key
    if "quantity" in fields or "unit" in fields:
        unit, qty = normalize_unit(
            body.unit if "unit" in fields else item.unit,
            body.quantity if "quantity" in fields else item.quantity,
        )
        item.unit, item.quantity = unit, qty
    session.add(item)
    session.commit()
    return shopping_out(session, _week(session, item.week_id))


@router.delete("/shopping/{item_id}", response_model=ShoppingOut)
def delete_item(item_id: int, session: DB, _: Parent):
    item = _item(session, item_id)
    week_id = item.week_id
    session.delete(item)
    session.commit()
    return shopping_out(session, _week(session, week_id))


@router.post("/weeks/{week_id}/shopping/bring", response_model=BringResult)
async def send_to_bring(
    week_id: int, session: DB, parent: Parent, exporter: Exporter, settings: SettingsDep
):
    """Sendet die neuen oder seit dem letzten Versand gestiegenen Einträge
    (ohne "im Vorrat") mit der Menge als Spezifikation an die Bring!-Liste.
    Auch eine noch unvollständige Woche darf (teilweise) gesendet werden."""
    week = _week(session, week_id)
    items = [
        i
        for i in session.exec(select(ShoppingItem).where(ShoppingItem.week_id == week.id)).all()
        if is_pending(i)
    ]
    if not items:
        raise HTTPException(status_code=409, detail="Nichts Neues zu senden.")
    entries = [BringEntry(name=i.name, spec=format_quantity(i.quantity, i.unit)) for i in items]

    log = BringSyncLog(week_id=week.id, user_id=parent.id, item_count=len(entries))
    try:
        sent = await exporter.send(entries)
    except DomainError as exc:
        log.ok = False
        log.error = exc.message
        session.add(log)
        session.commit()
        raise

    now = utcnow()
    for i in items:
        i.synced_at = now
        i.synced_quantity = i.quantity
        session.add(i)
    week.synced_at = now
    if week.status == WeekStatus.FIXED:
        week.status = WeekStatus.SYNCED
    session.add(week)
    session.add(log)
    session.commit()
    return BringResult(sent=sent, list_name=settings.bring_list_name)
