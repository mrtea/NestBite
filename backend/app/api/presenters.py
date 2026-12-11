"""Baut die Antwortmodelle aus den Tabellen (Lesesicht für die UI)."""

import json
from datetime import timedelta

from sqlalchemy import func
from sqlmodel import Session, col, select

from ..models import (
    Category,
    DayStatus,
    MenuItem,
    OrderDay,
    OrderItem,
    OrderStatus,
    Vendor,
    VendorProposal,
    VendorVote,
    Recipe,
    RecipeIngredient,
    ShoppingItem,
    User,
    Vote,
    WeekPlan,
)
from ..schemas import (
    DayOut,
    MenuItemOut,
    OrderItemOut,
    OrderLineOut,
    OrderOut,
    OrderSummaryOut,
    VendorDetail,
    VendorOut,
    VendorProposalOut,
    VendorSummary,
    IngredientOut,
    ProposalOut,
    RecipeOut,
    RecipeSummary,
    ShoppingItemOut,
    VoterOut,
    WeekOut,
)
from ..services import ordering
from ..services.aggregation import is_pending
from ..services.limits import Limits, majority_block, proposals_left, week_usage
from ..services.planning import week_days
from ..services.units import format_quantity
from ..services.voting import day_status, leaders, tally


def ingredient_counts(session: Session, recipe_ids: list[int]) -> dict[int, int]:
    if not recipe_ids:
        return {}
    rows = session.exec(
        select(RecipeIngredient.recipe_id, func.count())
        .where(col(RecipeIngredient.recipe_id).in_(recipe_ids))
        .group_by(RecipeIngredient.recipe_id)
    ).all()
    return {rid: n for rid, n in rows}


def recipe_summary(recipe: Recipe, count: int = 0) -> RecipeSummary:
    return RecipeSummary(
        id=recipe.id,
        title=recipe.title,
        prep_minutes=recipe.prep_minutes,
        category_key=recipe.category_key,
        price_level=recipe.price_level,
        status=recipe.status,
        source=recipe.source,
        created_by=recipe.created_by,
        ingredient_count=count,
    )


def recipe_out(session: Session, recipe: Recipe) -> RecipeOut:
    ings = session.exec(
        select(RecipeIngredient)
        .where(RecipeIngredient.recipe_id == recipe.id)
        .order_by(RecipeIngredient.position)
    ).all()
    summary = recipe_summary(recipe, len(ings))
    return RecipeOut(
        **summary.model_dump(),
        description=recipe.description,
        ingredients=[
            IngredientOut(
                id=i.id,
                name=i.name,
                quantity=i.quantity,
                unit=i.unit,
                category_key=i.category_key,
            )
            for i in ings
        ],
    )


def vendor_summary(v: Vendor) -> VendorSummary:
    return VendorSummary(
        id=v.id, name=v.name, url=v.url, phone=v.phone, delivers=v.delivers, note=v.note
    )


def vendor_out(session: Session, v: Vendor) -> VendorOut:
    count = session.exec(select(func.count()).select_from(MenuItem).where(MenuItem.vendor_id == v.id)).one()
    return VendorOut(
        **vendor_summary(v).model_dump(),
        menu_url=v.menu_url,
        menu_imported_at=v.menu_imported_at,
        menu_count=count,
    )


def menu_item_out(m: MenuItem) -> MenuItemOut:
    return MenuItemOut(
        id=m.id,
        section=m.section,
        number=m.number,
        name=m.name,
        variant=m.variant,
        description=m.description,
        price_cents=m.price_cents,
        label=ordering.menu_name(m),
    )


def vendor_detail(session: Session, v: Vendor) -> VendorDetail:
    menu = session.exec(
        select(MenuItem).where(MenuItem.vendor_id == v.id).order_by(MenuItem.position, MenuItem.id)
    ).all()
    return VendorDetail(**vendor_out(session, v).model_dump(), menu=[menu_item_out(m) for m in menu])


def order_out(session: Session, order: OrderDay, user: User) -> OrderOut:
    scores = ordering.tally(session, order)
    top_ids = {p.id for p in ordering.leaders(scores)}
    vendors = {
        v.id: v
        for v in session.exec(
            select(Vendor).where(
                col(Vendor.id).in_([s.proposal.vendor_id for s in scores] + [order.vendor_id or 0])
            )
        )
    }
    votes = (
        session.exec(
            select(VendorVote).where(col(VendorVote.proposal_id).in_([s.proposal.id for s in scores]))
        ).all()
        if scores
        else []
    )
    proposals = []
    for s in scores:
        pv = [v for v in votes if v.proposal_id == s.proposal.id]
        proposals.append(
            VendorProposalOut(
                id=s.proposal.id,
                vendor=vendor_summary(vendors[s.proposal.vendor_id]),
                proposed_by=s.proposal.proposed_by,
                score=s.score,
                ups=s.ups,
                favorites=s.favorites,
                voters=[VoterOut(user_id=v.user_id, kind=v.kind) for v in pv],
                my_vote=next((v.kind for v in pv if v.user_id == user.id), None),
                is_leader=s.proposal.id in top_ids,
            )
        )
    items = list(
        session.exec(
            select(OrderItem).where(OrderItem.order_day_id == order.id).order_by(OrderItem.id)
        )
    )
    lines = ordering.summarize(items)
    priced = [ln.total_cents for ln in lines if ln.total_cents is not None]
    vendor = vendors.get(order.vendor_id) if order.vendor_id else None
    return OrderOut(
        id=order.id,
        status=order.status,
        vendor=vendor_summary(vendor) if vendor else None,
        orderer_id=order.orderer_id,
        decided_by=order.decided_by,
        placed_at=order.placed_at,
        tie=order.status == OrderStatus.VOTING and len(top_ids) > 1,
        proposals=proposals,
        items=[
            OrderItemOut(
                id=i.id,
                user_id=i.user_id,
                menu_item_id=i.menu_item_id,
                name=i.name,
                price_cents=i.price_cents,
                quantity=i.quantity,
                note=i.note,
            )
            for i in items
        ],
        summary=OrderSummaryOut(
            lines=[
                OrderLineOut(
                    name=ln.name,
                    note=ln.note,
                    quantity=ln.quantity,
                    price_cents=ln.price_cents,
                    total_cents=ln.total_cents,
                )
                for ln in lines
            ],
            total_cents=sum(priced) if priced else None,
            count=sum(i.quantity for i in items),
            text=ordering.summary_text(vendor, lines),
        ),
    )


def week_out(session: Session, week: WeekPlan, user: User, limits: Limits) -> WeekOut:
    days = week_days(session, week)
    usage = week_usage(session, week.id)
    day_scores = {d.id: tally(session, d) for d in days}

    recipe_ids = {s.proposal.recipe_id for scores in day_scores.values() for s in scores}
    recipes = (
        {r.id: r for r in session.exec(select(Recipe).where(col(Recipe.id).in_(recipe_ids)))}
        if recipe_ids
        else {}
    )
    counts = ingredient_counts(session, list(recipe_ids))
    summaries = {rid: recipe_summary(r, counts.get(rid, 0)) for rid, r in recipes.items()}

    proposal_ids = [s.proposal.id for scores in day_scores.values() for s in scores]
    votes = (
        session.exec(select(Vote).where(col(Vote.proposal_id).in_(proposal_ids))).all()
        if proposal_ids
        else []
    )

    day_list = []
    for day in days:
        scores = day_scores[day.id]
        top = leaders(scores)
        top_ids = {p.id for p in top}
        proposals = []
        for s in scores:
            p = s.proposal
            pv = [v for v in votes if v.proposal_id == p.id]
            mine = next((v.kind for v in pv if v.user_id == user.id), None)
            proposals.append(
                ProposalOut(
                    id=p.id,
                    recipe=summaries[p.recipe_id],
                    proposed_by=p.proposed_by,
                    vetoed=p.vetoed,
                    vetoed_by=p.vetoed_by,
                    veto_reason=p.veto_reason,
                    score=s.score,
                    ups=s.ups,
                    favorites=s.favorites,
                    voters=[VoterOut(user_id=v.user_id, kind=v.kind) for v in pv],
                    my_vote=mine,
                    is_leader=p.id in top_ids,
                    limit_hint=(
                        majority_block(limits, usage, day.id, recipes[p.recipe_id])
                        if day.chosen_proposal_id is None and not p.vetoed
                        else None
                    ),
                )
            )
        chosen = next((s.proposal for s in scores if s.proposal.id == day.chosen_proposal_id), None)
        order = ordering.get_order(session, day.id)
        order_view = order_out(session, order, user) if order else None
        status = day_status(day, len(scores))
        if order_view:
            if order.status == OrderStatus.VOTING:
                status = DayStatus.VOTING if order_view.proposals else DayStatus.OPEN
            else:
                status = DayStatus.FIXED
        day_list.append(
            DayOut(
                id=day.id,
                date=day.date,
                note=day.note,
                status=status,
                chosen_proposal_id=day.chosen_proposal_id,
                chosen=summaries[chosen.recipe_id] if chosen else None,
                decision=day.decision,
                decided_by=day.decided_by,
                tie=day.chosen_proposal_id is None and len(top) > 1,
                proposals=proposals,
                order=order_view,
            )
        )

    return WeekOut(
        id=week.id,
        week_start=week.week_start,
        week_end=week.week_start + timedelta(days=6),
        status=week.status,
        fixed_at=week.fixed_at,
        synced_at=week.synced_at,
        prev_start=week.week_start - timedelta(days=7),
        next_start=week.week_start + timedelta(days=7),
        days=day_list,
        expensive_used=usage.expensive_used,
        expensive_max=limits.expensive_per_week,
        my_proposals_left=proposals_left(session, limits, week.id, user),
    )


def shopping_item_out(item: ShoppingItem) -> ShoppingItemOut:
    return ShoppingItemOut(
        id=item.id,
        name=item.name,
        quantity=item.quantity,
        unit=item.unit,
        display_quantity=format_quantity(item.quantity, item.unit),
        category_key=item.category_key,
        sources=json.loads(item.sources or "[]"),
        in_pantry=item.in_pantry,
        manual=item.manual,
        synced_at=item.synced_at,
        pending=is_pending(item),
    )


def categories(session: Session) -> list[Category]:
    return list(session.exec(select(Category).order_by(Category.sort_order)))
