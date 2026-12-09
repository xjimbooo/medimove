from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import transfers as tr
from app.actor import require
from app.db import get_session
from app.ledger import Actor

router = APIRouter(prefix="/transfers", tags=["transfers"])
DB = Annotated[Session, Depends(get_session)]

Requester = Annotated[Actor, Depends(require("nurse", "storekeeper", "supervisor", "admin", to="request transfers"))]
Decider = Annotated[Actor, Depends(require("storekeeper", "supervisor", "admin", to="approve or reject transfers"))]
Anyone = Annotated[Actor, Depends(require("nurse", "storekeeper", "supervisor", "admin", "runner", to="cancel transfers"))]
Carrier = Annotated[Actor, Depends(require("runner", "storekeeper", "supervisor", to="carry transfers"))]


def _not_found(e: LookupError) -> HTTPException:
    return HTTPException(404, str(e))


def _forbidden(e: tr.NotAllowed) -> HTTPException:
    return HTTPException(403, str(e))


@router.get("")
def list_transfers(db: DB, limit: int = 50) -> list[dict[str, Any]]:
    """Open transfers first (newest first), then recent finished ones."""
    return [tr.to_dict(t) for t in tr.open_and_recent(db, min(limit, 200))]


@router.get("/{transfer_id}")
def get_transfer(transfer_id: int, db: DB) -> dict[str, Any]:
    try:
        return tr.to_dict(tr.get(db, transfer_id), with_events=True)
    except LookupError as e:
        raise _not_found(e) from e


class TransferIn(BaseModel):
    from_location_id: int
    to_location_id: int
    item_id: int
    qty: int = Field(gt=0)
    reason: str | None = Field(default=None, max_length=500)


@router.post("", status_code=201)
def request_transfer(body: TransferIn, db: DB, actor: Requester) -> dict[str, Any]:
    t = tr.create(db, actor, **body.model_dump())
    db.commit()
    return tr.to_dict(t)


class Decision(BaseModel):
    note: str | None = Field(default=None, max_length=500)


def _act(db: Session, fn, *args) -> dict[str, Any]:
    try:
        t = fn(db, *args)
    except LookupError as e:
        raise _not_found(e) from e
    except tr.NotAllowed as e:
        raise _forbidden(e) from e
    db.commit()
    return tr.to_dict(t, with_events=True)


@router.post("/{transfer_id}/approve")
def approve(transfer_id: int, db: DB, actor: Decider, body: Decision | None = None) -> dict[str, Any]:
    return _act(db, tr.approve, actor, transfer_id, body.note if body else None)


@router.post("/{transfer_id}/reject")
def reject(transfer_id: int, db: DB, actor: Decider, body: Decision | None = None) -> dict[str, Any]:
    return _act(db, tr.reject, actor, transfer_id, body.note if body else None)


@router.post("/{transfer_id}/cancel")
def cancel(transfer_id: int, db: DB, actor: Anyone, body: Decision | None = None) -> dict[str, Any]:
    return _act(db, tr.cancel, actor, transfer_id, body.note if body else None)


@router.post("/{transfer_id}/accept")
def accept(transfer_id: int, db: DB, actor: Carrier) -> dict[str, Any]:
    return _act(db, tr.accept, actor, transfer_id)


class ScanIn(BaseModel):
    kind: Literal["scan_out", "heartbeat", "scan_in"]
    client_event_id: str | None = Field(default=None, max_length=64)
    code: str | None = Field(default=None, max_length=80)  # what the camera read, e.g. MM:L:WARD-B
    zone: str | None = Field(default=None, max_length=80)
    occurred_at: datetime | None = None  # the phone's time; kept when a scan syncs late


@router.post("/{transfer_id}/events")
def record_event(transfer_id: int, body: ScanIn, db: DB, actor: Carrier) -> dict[str, Any]:
    """The one endpoint phones post scans to. Safe to repeat: the same client_event_id counts once."""
    try:
        event, duplicate = tr.record_event(
            db, actor, transfer_id, kind=body.kind, client_event_id=body.client_event_id,
            code=body.code, zone=body.zone, occurred_at=body.occurred_at,
        )
    except LookupError as e:
        raise _not_found(e) from e
    db.commit()
    return {"duplicate": duplicate, "event_id": event.id, "transfer": tr.to_dict(tr.get(db, transfer_id), with_events=True)}
