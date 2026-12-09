"""Endpoints for replenishment (par levels, top-ups, purchase orders), stock counts, alerts, expiry."""

from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock, counts, replenishment as rp
from app.actor import require
from app.db import get_session
from app.ledger import Actor
from app.models import Alert, Batch, Item, Location, ParLevel, PurchaseOrder, StockBalance, StockCount
from app import transfers as tr

router = APIRouter()
DB = Annotated[Session, Depends(get_session)]

Planner = Annotated[Actor, Depends(require("storekeeper", "supervisor", "admin", to="plan top-ups or orders"))]
LevelSetter = Annotated[Actor, Depends(require("supervisor", "admin", to="change par levels"))]
Counter = Annotated[Actor, Depends(require("nurse", "storekeeper", "supervisor", "admin", to="count stock"))]
Approver = Annotated[Actor, Depends(require("supervisor", "admin", to="approve stock counts"))]


def _found(fn, *args):
    try:
        return fn(*args)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


# ---------------------------------------------------------------- par levels


@router.get("/par-levels", tags=["replenishment"])
def list_par_levels(db: DB, location_id: int | None = None) -> list[dict[str, Any]]:
    q = select(ParLevel, Item, Location).join(Item, ParLevel.item_id == Item.id).join(Location, ParLevel.location_id == Location.id)
    if location_id is not None:
        q = q.where(ParLevel.location_id == location_id)
    return [
        {
            "id": p.id, "location_id": l.id, "location_name": l.name, "item_id": i.id, "sku": i.sku,
            "item_name": i.name, "unit": i.unit, "min_qty": p.min_qty, "par_qty": p.par_qty, "max_qty": p.max_qty,
            "typical_daily_use": float(p.typical_daily_use),
        }
        for p, i, l in db.execute(q.order_by(Location.id, Item.sku))
    ]


class ParIn(BaseModel):
    min_qty: int = Field(ge=0)
    par_qty: int = Field(gt=0)
    max_qty: int = Field(gt=0)


@router.put("/par-levels/{par_id}", tags=["replenishment"])
def set_par_level(par_id: int, body: ParIn, db: DB, actor: LevelSetter) -> dict[str, Any]:
    p = _found(rp.update_par, db, actor, par_id, body.min_qty, body.par_qty, body.max_qty)
    db.commit()
    return {"id": p.id, "min_qty": p.min_qty, "par_qty": p.par_qty, "max_qty": p.max_qty}


# ---------------------------------------------------------------- alerts


@router.get("/alerts", tags=["alerts"])
def list_alerts(db: DB, include_resolved: bool = False) -> list[dict[str, Any]]:
    rp.refresh_alerts(db)
    db.commit()
    q = select(Alert).order_by(Alert.opened_at.desc())
    if not include_resolved:
        q = q.where(Alert.resolved_at.is_(None))
    order = {k: i for i, k in enumerate(("out", "count_variance", "expired", "low", "reorder", "expiring"))}
    return sorted((rp.alert_dict(a) for a in db.scalars(q.limit(300))), key=lambda a: order.get(a["kind"], 9))


# ---------------------------------------------------------------- ward top-ups


@router.get("/top-ups/suggestions", tags=["replenishment"])
def top_up_suggestions(db: DB) -> list[dict[str, Any]]:
    """Ward items below par, with what the store can send (urgent = below min)."""
    return [t.to_dict() for t in rp.top_up_suggestions(db)]


class TopUpLine(BaseModel):
    location_id: int
    item_id: int
    qty: int = Field(gt=0)


class TopUpIn(BaseModel):
    lines: list[TopUpLine] = Field(min_length=1)


@router.post("/top-ups", status_code=201, tags=["replenishment"])
def create_top_ups(body: TopUpIn, db: DB, actor: Planner) -> dict[str, Any]:
    made = rp.create_top_ups(db, actor, [(l.location_id, l.item_id, l.qty) for l in body.lines])
    db.commit()
    return {"transfers": [tr.to_dict(t) for t in made]}


# ---------------------------------------------------------------- purchase orders


@router.get("/purchase-orders/suggestions", tags=["purchasing"])
def reorder_suggestions(db: DB) -> list[dict[str, Any]]:
    return [s.to_dict() for s in rp.reorder_suggestions(db)]


@router.get("/purchase-orders", tags=["purchasing"])
def list_purchase_orders(db: DB) -> list[dict[str, Any]]:
    return [rp.po_dict(po) for po in db.scalars(select(PurchaseOrder).order_by(PurchaseOrder.id.desc()).limit(100))]


@router.get("/purchase-orders/{po_id}", tags=["purchasing"])
def get_purchase_order(po_id: int, db: DB) -> dict[str, Any]:
    po = db.get(PurchaseOrder, po_id)
    if po is None:
        raise HTTPException(404, "Purchase order not found")
    return rp.po_dict(po)


class POLineIn(BaseModel):
    item_id: int
    qty: int = Field(gt=0)


class POIn(BaseModel):
    supplier_id: int
    note: str | None = Field(default=None, max_length=500)
    lines: list[POLineIn] = Field(min_length=1)


@router.post("/purchase-orders", status_code=201, tags=["purchasing"])
def create_purchase_order(body: POIn, db: DB, actor: Planner) -> dict[str, Any]:
    po = rp.create_po(db, actor, body.supplier_id, [(l.item_id, l.qty) for l in body.lines], body.note)
    db.commit()
    db.refresh(po)
    return rp.po_dict(po)


@router.post("/purchase-orders/{po_id}/send", tags=["purchasing"])
def send_purchase_order(po_id: int, db: DB, actor: Planner) -> dict[str, Any]:
    po = _found(rp.send_po, db, actor, po_id)
    db.commit()
    return rp.po_dict(po)


@router.post("/purchase-orders/{po_id}/cancel", tags=["purchasing"])
def cancel_purchase_order(po_id: int, db: DB, actor: Planner) -> dict[str, Any]:
    po = _found(rp.cancel_po, db, actor, po_id)
    db.commit()
    return rp.po_dict(po)


# ---------------------------------------------------------------- stock counts


@router.get("/counts", tags=["counts"])
def list_counts(db: DB) -> list[dict[str, Any]]:
    return [
        {k: v for k, v in counts.to_dict(c).items() if k != "lines"}
        for c in db.scalars(select(StockCount).order_by(StockCount.id.desc()).limit(50))
    ]


@router.get("/counts/{count_id}", tags=["counts"])
def get_count(count_id: int, db: DB) -> dict[str, Any]:
    return counts.to_dict(_found(counts._count, db, count_id))


class StartCount(BaseModel):
    location_id: int


@router.post("/counts", status_code=201, tags=["counts"])
def start_count(body: StartCount, db: DB, actor: Counter) -> dict[str, Any]:
    c = counts.start(db, actor, body.location_id)
    db.commit()
    db.refresh(c)
    return counts.to_dict(c)


class CountLines(BaseModel):
    lines: dict[int, int | None]  # count line id -> what was found (null = not counted yet)


@router.put("/counts/{count_id}", tags=["counts"])
def save_count(count_id: int, body: CountLines, db: DB, actor: Counter) -> dict[str, Any]:
    c = _found(counts.save, db, actor, count_id, body.lines)
    db.commit()
    return counts.to_dict(c)


@router.post("/counts/{count_id}/submit", tags=["counts"])
def submit_count(count_id: int, db: DB, actor: Counter) -> dict[str, Any]:
    c = _found(counts.submit, db, actor, count_id)
    db.commit()
    return counts.to_dict(c)


class Decision(BaseModel):
    note: str | None = Field(default=None, max_length=500)


@router.post("/counts/{count_id}/approve", tags=["counts"])
def approve_count(count_id: int, db: DB, actor: Approver, body: Decision | None = None) -> dict[str, Any]:
    c = _found(counts.approve, db, actor, count_id, body.note if body else None)
    db.commit()
    return counts.to_dict(c)


@router.post("/counts/{count_id}/reject", tags=["counts"])
def reject_count(count_id: int, db: DB, actor: Approver, body: Decision | None = None) -> dict[str, Any]:
    c = _found(counts.reject, db, actor, count_id, body.note if body else None)
    db.commit()
    return counts.to_dict(c)


# ---------------------------------------------------------------- expiry


@router.get("/expiry", tags=["stock"])
def expiry_list(db: DB, days: Annotated[int, Query(ge=1, le=365)] = 90) -> list[dict[str, Any]]:
    """Every lot on a shelf that has expired or expires within `days`, soonest first."""
    today = clock.today()
    rows = db.execute(
        select(StockBalance, Batch, Item, Location)
        .join(Batch, StockBalance.batch_id == Batch.id)
        .join(Item, Batch.item_id == Item.id)
        .join(Location, StockBalance.location_id == Location.id)
        .where(StockBalance.qty > 0, Batch.expires_on <= today + timedelta(days=days), Location.kind != "transit")
        .order_by(Batch.expires_on, Location.id)
    )
    return [
        {
            "location_id": l.id, "location_name": l.name, "item_id": i.id, "sku": i.sku, "item_name": i.name,
            "unit": i.unit, "batch_id": b.id, "lot_number": b.lot_number, "expires_on": b.expires_on.isoformat(),
            "days_to_expiry": (b.expires_on - today).days, "qty": bal.qty, "value_rm": float(i.unit_cost * bal.qty),
        }
        for bal, b, i, l in rows
    ]
