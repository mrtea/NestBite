"""Bestelltage: Abstimmung über den Anbieter, Bestellungen, Sammelübersicht.

Ein Bestelltag ist ein normaler Tag der Woche mit einem OrderDay-Eintrag.
Er ersetzt das Rezept: Statt Gerichten werden Anbieter vorgeschlagen und per
👍/⭐ bewertet (gleiche Punkte wie bei Gerichten, ein ⭐ pro Person und Tag).
Eltern schließen die Abstimmung und legen fest, wer bestellt. Danach trägt
jede Person ihre Positionen ein; der Besteller sieht die Summe für alle.
"""

from dataclasses import dataclass

from sqlmodel import Session, col, select

from ..models import (
    DayPlan,
    MenuItem,
    OrderDay,
    OrderItem,
    OrderStatus,
    Proposal,
    Role,
    User,
    Vendor,
    VendorProposal,
    VendorVote,
    VoteKind,
    WeekPlan,
    WeekStatus,
    utcnow,
)
from .errors import Conflict, DomainError, Forbidden, NotFound


# --------------------------------------------------------------------------- Zugriff
def get_order(session: Session, day_id: int) -> OrderDay | None:
    return session.exec(select(OrderDay).where(OrderDay.day_id == day_id)).first()


def require_order(session: Session, day: DayPlan) -> OrderDay:
    order = get_order(session, day.id)
    if not order:
        raise NotFound("Dieser Tag ist kein Bestelltag.")
    return order


def get_vendor(session: Session, vendor_id: int) -> Vendor:
    vendor = session.get(Vendor, vendor_id)
    if not vendor:
        raise NotFound("Anbieter nicht gefunden.")
    return vendor


def get_vendor_proposal(session: Session, proposal_id: int) -> tuple[VendorProposal, OrderDay]:
    proposal = session.get(VendorProposal, proposal_id)
    if not proposal:
        raise NotFound("Vorschlag nicht gefunden.")
    return proposal, session.get(OrderDay, proposal.order_day_id)


def get_item(session: Session, item_id: int) -> tuple[OrderItem, OrderDay]:
    item = session.get(OrderItem, item_id)
    if not item:
        raise NotFound("Position nicht gefunden.")
    return item, session.get(OrderDay, item.order_day_id)


def day_of(session: Session, order: OrderDay) -> DayPlan:
    return session.get(DayPlan, order.day_id)


# --------------------------------------------------------------------------- Bestelltag
def make_order_day(session: Session, day: DayPlan) -> OrderDay:
    week = session.get(WeekPlan, day.week_id)
    if week.status != WeekStatus.PLANNING:
        raise Conflict("Die Woche ist bereits fixiert. Ein Elternteil kann sie wieder öffnen.")
    if get_order(session, day.id):
        raise Conflict("Dieser Tag ist schon ein Bestelltag.")
    has_recipes = session.exec(select(Proposal.id).where(Proposal.day_id == day.id)).first()
    if has_recipes is not None or day.chosen_proposal_id is not None:
        raise Conflict("Für diesen Tag gibt es schon Gerichte. Bitte erst entfernen.")
    order = OrderDay(day_id=day.id)
    session.add(order)
    session.flush()
    return order


def remove_order_day(session: Session, day: DayPlan) -> None:
    order = require_order(session, day)
    week = session.get(WeekPlan, day.week_id)
    if week.status != WeekStatus.PLANNING:
        raise Conflict("Die Woche ist bereits fixiert. Ein Elternteil kann sie wieder öffnen.")
    for item in session.exec(select(OrderItem).where(OrderItem.order_day_id == order.id)):
        session.delete(item)
    for p in session.exec(select(VendorProposal).where(VendorProposal.order_day_id == order.id)):
        for v in session.exec(select(VendorVote).where(VendorVote.proposal_id == p.id)):
            session.delete(v)
        session.delete(p)
    session.delete(order)
    session.flush()


# --------------------------------------------------------------------------- Abstimmung
def _require_voting(order: OrderDay) -> None:
    if order.status != OrderStatus.VOTING:
        raise Conflict("Die Abstimmung ist bereits abgeschlossen.")


def nominate_vendor(session: Session, order: OrderDay, vendor_id: int, user: User) -> None:
    _require_voting(order)
    get_vendor(session, vendor_id)
    exists = session.exec(
        select(VendorProposal.id).where(
            VendorProposal.order_day_id == order.id, VendorProposal.vendor_id == vendor_id
        )
    ).first()
    if exists is not None:
        raise Conflict("Dieser Anbieter steht schon zur Wahl.")
    proposal = VendorProposal(order_day_id=order.id, vendor_id=vendor_id, proposed_by=user.id)
    session.add(proposal)
    session.flush()
    session.add(VendorVote(proposal_id=proposal.id, user_id=user.id, kind=VoteKind.UP))
    session.flush()


def remove_vendor_proposal(
    session: Session, proposal: VendorProposal, order: OrderDay, user: User
) -> None:
    _require_voting(order)
    if user.role != Role.PARENT and proposal.proposed_by != user.id:
        raise Forbidden("Nur Eltern oder die vorschlagende Person können das entfernen.")
    for v in session.exec(select(VendorVote).where(VendorVote.proposal_id == proposal.id)):
        session.delete(v)
    session.delete(proposal)
    session.flush()


def set_vendor_vote(
    session: Session,
    proposal: VendorProposal,
    order: OrderDay,
    user: User,
    kind: VoteKind | None,
) -> None:
    _require_voting(order)
    mine = session.exec(
        select(VendorVote).where(
            VendorVote.proposal_id == proposal.id, VendorVote.user_id == user.id
        )
    ).first()
    if kind is None:
        if mine:
            session.delete(mine)
    else:
        if kind == VoteKind.FAVORITE:  # höchstens ein ⭐ pro Person und Tag
            ids = select(VendorProposal.id).where(VendorProposal.order_day_id == order.id)
            for other in session.exec(
                select(VendorVote).where(
                    col(VendorVote.proposal_id).in_(ids),
                    VendorVote.user_id == user.id,
                    VendorVote.kind == VoteKind.FAVORITE,
                    VendorVote.proposal_id != proposal.id,
                )
            ):
                other.kind = VoteKind.UP
                session.add(other)
        if mine:
            mine.kind = kind
            session.add(mine)
        else:
            session.add(VendorVote(proposal_id=proposal.id, user_id=user.id, kind=kind))
    session.flush()


@dataclass
class VendorScore:
    proposal: VendorProposal
    score: int
    ups: int
    favorites: int


def tally(session: Session, order: OrderDay) -> list[VendorScore]:
    proposals = list(
        session.exec(
            select(VendorProposal)
            .where(VendorProposal.order_day_id == order.id)
            .order_by(VendorProposal.created_at, VendorProposal.id)
        )
    )
    votes = (
        session.exec(
            select(VendorVote).where(col(VendorVote.proposal_id).in_([p.id for p in proposals]))
        ).all()
        if proposals
        else []
    )
    scores = []
    for p in proposals:
        mine = [v for v in votes if v.proposal_id == p.id]
        favs = sum(1 for v in mine if v.kind == VoteKind.FAVORITE)
        ups = len(mine) - favs
        scores.append(VendorScore(p, ups + 2 * favs, ups, favs))
    return sorted(scores, key=lambda s: -s.score)


def leaders(scores: list[VendorScore]) -> list[VendorProposal]:
    if not scores or scores[0].score <= 0:
        return []
    top = scores[0].score
    return [s.proposal for s in scores if s.score == top]


def decide(
    session: Session,
    order: OrderDay,
    parent: User,
    proposal_id: int | None,
    orderer_id: int | None,
) -> None:
    """Schließt die Abstimmung. Ohne `proposal_id` gewinnt der eindeutige Spitzenreiter."""
    _require_voting(order)
    scores = tally(session, order)
    if proposal_id is None:
        top = leaders(scores)
        if not top:
            raise Conflict("Es gibt noch keinen Anbieter mit Stimmen.")
        if len(top) > 1:
            raise Conflict("Patt: Bitte einen der Anbieter auswählen.")
        chosen = top[0]
    else:
        chosen = next((s.proposal for s in scores if s.proposal.id == proposal_id), None)
        if chosen is None:
            raise NotFound("Dieser Anbieter steht an diesem Tag nicht zur Wahl.")
    if orderer_id is not None and not session.get(User, orderer_id):
        raise NotFound("Person nicht gefunden.")
    order.vendor_id = chosen.vendor_id
    order.orderer_id = orderer_id
    order.decided_by = parent.id
    order.status = OrderStatus.ORDERING
    session.add(order)
    session.flush()


def reopen_voting(session: Session, order: OrderDay) -> None:
    if order.status == OrderStatus.VOTING:
        raise Conflict("Die Abstimmung läuft noch.")
    order.status = OrderStatus.VOTING
    order.vendor_id = None
    order.orderer_id = None
    order.decided_by = None
    order.placed_at = None
    session.add(order)
    session.flush()


def set_orderer(session: Session, order: OrderDay, orderer_id: int | None) -> None:
    if order.status == OrderStatus.VOTING:
        raise Conflict("Erst die Abstimmung abschließen.")
    if orderer_id is not None and not session.get(User, orderer_id):
        raise NotFound("Person nicht gefunden.")
    order.orderer_id = orderer_id
    session.add(order)
    session.flush()


def _can_manage(order: OrderDay, user: User) -> bool:
    return user.role == Role.PARENT or order.orderer_id == user.id


def mark_placed(session: Session, order: OrderDay, user: User) -> None:
    if order.status != OrderStatus.ORDERING:
        raise Conflict("Es kann erst bestellt werden, wenn der Anbieter feststeht.")
    if not _can_manage(order, user):
        raise Forbidden("Nur der Besteller oder Eltern können die Bestellung abschließen.")
    order.status = OrderStatus.PLACED
    order.placed_at = utcnow()
    session.add(order)
    session.flush()


def reopen_orders(session: Session, order: OrderDay, user: User) -> None:
    if order.status != OrderStatus.PLACED:
        raise Conflict("Die Bestellung ist noch offen.")
    if not _can_manage(order, user):
        raise Forbidden("Nur der Besteller oder Eltern können die Bestellung wieder öffnen.")
    order.status = OrderStatus.ORDERING
    order.placed_at = None
    session.add(order)
    session.flush()


# --------------------------------------------------------------------------- Bestellungen
def add_item(
    session: Session,
    order: OrderDay,
    actor: User,
    *,
    for_user_id: int | None,
    menu_item_id: int | None,
    name: str,
    price_cents: int | None,
    quantity: int,
    note: str,
) -> OrderItem:
    if order.status != OrderStatus.ORDERING:
        raise Conflict(
            "Bestellungen sind erst nach der Anbieterwahl möglich."
            if order.status == OrderStatus.VOTING
            else "Die Bestellung ist abgeschlossen."
        )
    owner_id = for_user_id or actor.id
    if owner_id != actor.id:
        if not _can_manage(order, actor):
            raise Forbidden("Nur der Besteller oder Eltern können für andere eintragen.")
        if not session.get(User, owner_id):
            raise NotFound("Person nicht gefunden.")
    name = name.strip()
    if menu_item_id is not None:
        menu = session.get(MenuItem, menu_item_id)
        if not menu or menu.vendor_id != order.vendor_id:
            raise DomainError("Dieses Gericht gehört nicht zur Karte des gewählten Anbieters.")
        name = menu_name(menu)
        price_cents = menu.price_cents
    if not name:
        raise DomainError("Bitte ein Gericht auswählen oder eintragen.")
    item = OrderItem(
        order_day_id=order.id,
        user_id=owner_id,
        menu_item_id=menu_item_id,
        name=name[:160],
        price_cents=price_cents,
        quantity=quantity,
        note=note.strip(),
    )
    session.add(item)
    session.flush()
    return item


def _require_item_access(order: OrderDay, item: OrderItem, user: User) -> None:
    if order.status != OrderStatus.ORDERING:
        raise Conflict("Die Bestellung ist nicht mehr änderbar.")
    if item.user_id != user.id and not _can_manage(order, user):
        raise Forbidden("Das ist nicht deine Bestellung.")


def update_item(
    session: Session,
    item: OrderItem,
    order: OrderDay,
    user: User,
    *,
    quantity: int | None,
    note: str | None,
) -> None:
    _require_item_access(order, item, user)
    if quantity is not None:
        item.quantity = quantity
    if note is not None:
        item.note = note.strip()
    session.add(item)
    session.flush()


def remove_item(session: Session, item: OrderItem, order: OrderDay, user: User) -> None:
    _require_item_access(order, item, user)
    session.delete(item)
    session.flush()


# --------------------------------------------------------------------------- Karte/Summen
def menu_name(menu: MenuItem) -> str:
    label = f"{menu.number}. {menu.name}" if menu.number else menu.name
    return f"{label} ({menu.variant})" if menu.variant else label


@dataclass
class SummaryLine:
    name: str
    note: str
    quantity: int
    price_cents: int | None

    @property
    def total_cents(self) -> int | None:
        return None if self.price_cents is None else self.price_cents * self.quantity


def summarize(items: list[OrderItem]) -> list[SummaryLine]:
    """Gleiche Position mit gleicher Anmerkung wird summiert (3× Margherita)."""
    lines: dict[tuple[str, str, int | None], SummaryLine] = {}
    for item in items:
        key = (item.name.casefold(), item.note.casefold(), item.price_cents)
        if key in lines:
            lines[key].quantity += item.quantity
        else:
            lines[key] = SummaryLine(item.name, item.note, item.quantity, item.price_cents)
    return sorted(lines.values(), key=lambda line: line.name.casefold())


def money(cents: int | None) -> str:
    return "–" if cents is None else f"{cents / 100:.2f}".replace(".", ",") + " €"


def summary_text(vendor: Vendor | None, lines: list[SummaryLine]) -> str:
    head = f"Bestellung bei {vendor.name}" if vendor else "Bestellung"
    body = []
    for line in lines:
        row = f"{line.quantity}× {line.name}"
        if line.note:
            row += f" ({line.note})"
        if line.price_cents is not None:
            row += f" – {money(line.total_cents)}"
        body.append(row)
    total = sum(line.total_cents or 0 for line in lines)
    if any(line.total_cents is not None for line in lines):
        body.append(f"Summe: {money(total)}")
    return "\n".join([head, *body])
