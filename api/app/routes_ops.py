"""Write endpoints for everyday stock operations. Each commits once, after the whole operation."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import operations as ops
from app.actor import require
from app.db import get_session
from app.ledger import Actor
from app.models import Location, Movement, Receipt

router = APIRouter()
DB = Annotated[Session, Depends(get_session)]

Receiver = Annotated[Actor, Depends(require("storekeeper", "supervisor", "admin", to="receive deliveries"))]
Issuer = Annotated[Actor, Depends(require("storekeeper", "supervisor", "admin", to="issue stock"))]
User = Annotated[Actor, Depends(require("nurse", "supervisor", to="record use on patients"))]
Corrector = Annotated[Actor, Depends(require("storekeeper", "supervisor", "admin", to="adjust or dispose of stock"))]


def _moves(db: Session, moves: list[Movement]) -> list[dict[str, Any]]:
    names = {l.id: l.name for l in db.scalars(select(Location))}
    return [
        {
            "id": m.id, "kind": m.kind, "batch_id": m.batch_id, "qty": m.qty,
            "from": names.get(m.from_location_id), "to": names.get(m.to_location_id),
        }
        for m in moves
    ]


def receipt_dict(r: Receipt) -> dict[str, Any]:
    return {
        "id": r.id,
        "number": r.number,
        "supplier": r.supplier.name,
        "location": r.location.name,
        "reference": r.reference,
        "po_id": r.po_id,
        "received_by": f"{r.received_by_name} ({r.received_by_role})",
        "received_at": r.received_at.isoformat(),
        "lines": [
            {
                "batch_id": line.batch.id,
                "item_id": line.batch.item.id,
                "sku": line.batch.item.sku,
                "item_name": line.batch.item.name,
                "unit": line.batch.item.unit,
                "lot_number": line.batch.lot_number,
                "expires_on": line.batch.expires_on.isoformat(),
                "qty": line.qty,
            }
            for line in r.lines
        ],
    }


# ---------------------------------------------------------------- receiving


class ReceiveLineIn(BaseModel):
    item_id: int
    lot_number: str = Field(min_length=1, max_length=40)
    expires_on: date
    qty: int = Field(gt=0)
    po_line_id: int | None = None


class ReceiveIn(BaseModel):
    supplier_id: int
    location_id: int
    reference: str | None = Field(default=None, max_length=60)
    po_id: int | None = None
    lines: list[ReceiveLineIn] = Field(min_length=1)


@router.post("/receipts", status_code=201)
def create_receipt(body: ReceiveIn, db: DB, actor: Receiver) -> dict[str, Any]:
    receipt, warnings = ops.receive(
        db, actor, body.supplier_id, body.location_id,
        [ops.ReceiveLine(l.item_id, l.lot_number, l.expires_on, l.qty, l.po_line_id) for l in body.lines],
        body.reference, body.po_id,
    )
    db.commit()
    db.refresh(receipt)
    return {**receipt_dict(receipt), "warnings": warnings}


@router.get("/receipts")
def list_receipts(db: DB, limit: int = 20) -> list[dict[str, Any]]:
    return [receipt_dict(r) for r in db.scalars(select(Receipt).order_by(Receipt.id.desc()).limit(min(limit, 100)))]


@router.get("/receipts/{receipt_id}")
def get_receipt(receipt_id: int, db: DB) -> dict[str, Any]:
    r = db.get(Receipt, receipt_id)
    if r is None:
        raise HTTPException(404, "Receipt not found")
    return receipt_dict(r)


# ---------------------------------------------------------------- issue and use


class IssueIn(BaseModel):
    from_location_id: int
    to_location_id: int
    item_id: int
    qty: int = Field(gt=0)
    reference: str | None = Field(default=None, max_length=60)


@router.post("/issues", status_code=201)
def create_issue(body: IssueIn, db: DB, actor: Issuer) -> dict[str, Any]:
    moves = ops.issue(db, actor, body.from_location_id, body.to_location_id, body.item_id, body.qty, body.reference)
    db.commit()
    return {"movements": _moves(db, moves)}


class UseIn(BaseModel):
    location_id: int
    item_id: int
    qty: int = Field(gt=0)
    batch_id: int | None = None  # from a scanned label; otherwise earliest expiry first


@router.post("/usage", status_code=201)
def record_use(body: UseIn, db: DB, actor: User) -> dict[str, Any]:
    moves = ops.use(db, actor, body.location_id, body.item_id, body.qty, body.batch_id)
    db.commit()
    return {"movements": _moves(db, moves)}


# ---------------------------------------------------------------- corrections


class AdjustIn(BaseModel):
    location_id: int
    batch_id: int
    delta: int  # + found, - missing or damaged
    reason: str = Field(min_length=3, max_length=500)


@router.post("/adjustments", status_code=201)
def create_adjustment(body: AdjustIn, db: DB, actor: Corrector) -> dict[str, Any]:
    m = ops.adjust(db, actor, body.location_id, body.batch_id, body.delta, body.reason)
    db.commit()
    return {"movements": _moves(db, [m])}


class DisposeIn(BaseModel):
    location_id: int
    batch_id: int
    qty: int | None = Field(default=None, gt=0)  # empty = the whole batch at that location
    reason: str = Field(min_length=3, max_length=500)


@router.post("/disposals", status_code=201)
def create_disposal(body: DisposeIn, db: DB, actor: Corrector) -> dict[str, Any]:
    m = ops.dispose(db, actor, body.location_id, body.batch_id, body.qty, body.reason)
    db.commit()
    return {"movements": _moves(db, [m])}
