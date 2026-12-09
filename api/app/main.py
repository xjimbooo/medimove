import logging
import threading
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from starlette.concurrency import run_in_threadpool

from pydantic import BaseModel

from app import (
    clock,
    demo,
    forecast,
    insights,
    replenishment,
    routes_demo,
    routes_ops,
    routes_replenish,
    routes_transfers,
    stock,
    suggest,
)
from app.actor import require
from app.db import SessionLocal
from app.ledger import Actor, LedgerError
from app.live import hub
from app.config import settings
from app.db import get_session
from app.models import Batch, Item, Location, Movement, Supplier

app = FastAPI(title="MediMove IMS API", version=settings.version)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB = Annotated[Session, Depends(get_session)]

app.include_router(routes_ops.router)
app.include_router(routes_transfers.router)
app.include_router(routes_replenish.router)
app.include_router(routes_demo.router)


log = logging.getLogger("medimove")

# One analysis at a time: two writes at once would otherwise both see "no suggestion yet"
# and propose the same move twice.
_analysis_lock = threading.Lock()


def _refresh_alerts() -> None:
    """After a change: MediMove's suggestions and SMS first (they can add transfers), then alerts."""
    with _analysis_lock, SessionLocal() as s:
        suggest.analyse(s)
        replenishment.refresh_alerts(s)
        s.commit()


@app.on_event("startup")
def _train_model() -> None:
    """Train the forecast now (a few seconds) rather than on the first request, then look at the
    current state once, so suggestions and alerts are there before anyone changes anything."""
    try:
        with SessionLocal() as s:
            demo.load(s)  # the demo clock, where the last demo left it
            forecast.get(s)
        _refresh_alerts()
    except Exception:  # an empty or unmigrated database: train later, on first use
        pass


@app.get("/insights", tags=["ai"])
def get_insights(db: DB, location_id: int | None = None, method: str | None = None) -> dict[str, Any]:
    """Per ward and item: use per hour until the 07:00 top-up, run-out time, shortfall, stock expiring unused."""
    if method is not None and method not in insights.MODES:
        raise HTTPException(422, f"method must be one of {insights.MODES}")
    outs = insights.outlooks(db, method)
    if location_id is not None:
        outs = [o for o in outs if o.row.location.id == location_id]
    return {
        "method": method or insights.mode(db),
        "next_topup": insights.next_topup(clock.now()).isoformat(),
        "rows": [o.to_dict() for o in outs],
        "model": insights.model_info(db),
    }


class ForecastMode(BaseModel):
    mode: str


@app.post("/settings/forecast-mode", tags=["ai"])
def set_forecast_mode(body: ForecastMode, db: DB, actor: Annotated[Actor, Depends(require("supervisor", "admin", to="change the forecast"))]) -> dict[str, Any]:
    if body.mode not in insights.MODES:
        raise HTTPException(422, f"mode must be one of {insights.MODES}")
    insights.set_mode(db, body.mode)
    replenishment.audit(db, actor, "Forecast changed", "setting", None, mode=body.mode)
    db.commit()
    return insights.model_info(db)


@app.get("/notifications", tags=["ai"])
def list_notifications(db: DB, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict[str, Any]]:
    """Simulated SMS (stored and shown; nothing is sent)."""
    return suggest.notifications(db, limit)


@app.middleware("http")
async def tell_screens_after_changes(request: Request, call_next):
    """After any successful write: update alerts, then every open screen refreshes (see app/live.py)."""
    response = await call_next(request)
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and response.status_code < 400:
        try:
            await run_in_threadpool(_refresh_alerts)
        except Exception:
            # The change itself is saved; don't report it as failed. Log, and the next write retries.
            log.exception("Analysis after %s failed", request.url.path)
        await hub.broadcast({"type": "changed", "path": request.url.path})
    return response


@app.websocket("/ws")
async def live(ws: WebSocket) -> None:
    await hub.join(ws)
    try:
        await ws.send_json({"type": "hello"})
        while True:
            await ws.receive_text()  # screens don't send anything; this waits for them to go
    except WebSocketDisconnect:
        pass
    finally:
        hub.leave(ws)


@app.exception_handler(LedgerError)
def ledger_error(_: Request, exc: LedgerError) -> JSONResponse:
    """A stock rule was broken (not enough stock, expired lot, wrong direction): 409 with the reason."""
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse("/docs")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": settings.version}


@app.get("/summary")
def get_summary(db: DB) -> dict[str, Any]:
    """Numbers for the dashboard's stat cards."""
    return stock.summary(db)


@app.get("/locations")
def list_locations(db: DB, include_transit: bool = False) -> list[dict[str, Any]]:
    """Real places. The "In transit" holding location is left out unless asked for."""
    query = select(Location).where(Location.active).order_by(Location.id)
    if not include_transit:
        query = query.where(Location.kind != "transit")
    return [
        {"id": l.id, "code": l.code, "name": l.name, "kind": l.kind, "map_x": l.map_x, "map_y": l.map_y}
        for l in db.scalars(query)
    ]


@app.get("/suppliers")
def list_suppliers(db: DB) -> list[dict[str, Any]]:
    return [
        {"id": s.id, "name": s.name, "phone": s.phone, "email": s.email, "lead_time_days": s.lead_time_days}
        for s in db.scalars(select(Supplier).order_by(Supplier.name))
    ]


@app.get("/items")
def list_items(db: DB, q: str | None = None, category: str | None = None) -> list[dict[str, Any]]:
    """Catalogue with stock totals: in the store, on wards, and where it is short or expiring."""
    today = clock.today()
    query = select(Item).where(Item.active).order_by(Item.sku)
    if q:
        like = f"%{q}%"
        query = query.where(or_(Item.name.ilike(like), Item.sku.ilike(like), Item.barcode.ilike(like)))
    if category:
        query = query.where(Item.category == category)
    items = list(db.scalars(query))
    by_item: dict[int, list[stock.Row]] = {}
    for r in stock.rows(db):
        by_item.setdefault(r.item.id, []).append(r)

    out = []
    for item in items:
        rs = by_item.get(item.id, [])
        statuses = [r.status(today) for r in rs]
        expiries = [b.expires_on for r in rs for b, _ in r.batches if b.expires_on >= today]
        out.append(
            {
                "id": item.id,
                "sku": item.sku,
                "name": item.name,
                "category": item.category,
                "unit": item.unit,
                "pack_size": item.pack_size,
                "unit_cost": float(item.unit_cost),
                "barcode": item.barcode,
                "supplier": item.default_supplier.name if item.default_supplier else None,
                "store_qty": sum(r.usable(today) for r in rs if r.location.kind == "store"),
                "ward_qty": sum(r.usable(today) for r in rs if r.location.kind not in ("store", "transit")),
                "in_transit_qty": sum(r.usable(today) for r in rs if r.location.kind == "transit"),
                "expired_qty": sum(r.expired(today) for r in rs),
                "short_locations": sum(1 for s in statuses if s in ("out", "low")),
                "expiring_locations": sum(1 for s in statuses if s in ("expiring", "expired")),
                "next_expiry": min(expiries).isoformat() if expiries else None,
                # Worst status anywhere, so the catalogue can flag items that need attention.
                "status": min(statuses, key=stock.STATUSES.index) if statuses else "good",
            }
        )
    return out


@app.get("/items/{item_id}")
def get_item(item_id: int, db: DB) -> dict[str, Any]:
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(404, "Item not found")
    today = clock.today()
    return {
        "id": item.id,
        "sku": item.sku,
        "name": item.name,
        "category": item.category,
        "unit": item.unit,
        "pack_size": item.pack_size,
        "unit_cost": float(item.unit_cost),
        "barcode": item.barcode,
        "supplier": item.default_supplier.name if item.default_supplier else None,
        "locations": [r.to_dict(today) for r in stock.rows(db, item_id=item_id)],
    }


@app.get("/categories")
def list_categories(db: DB) -> list[str]:
    return list(db.scalars(select(Item.category).distinct().order_by(Item.category)))


@app.get("/stock")
def list_stock(
    db: DB,
    location_id: int | None = None,
    status: str | None = None,
    q: str | None = None,
) -> list[dict[str, Any]]:
    """Stock per location and item, with status (out, expired, low, expiring, overstock, good)."""
    today = clock.today()
    out = []
    for r in stock.rows(db, location_id=location_id):
        if status and r.status(today) != status:
            continue
        if q and q.lower() not in f"{r.item.name} {r.item.sku} {r.location.name}".lower():
            continue
        out.append(r.to_dict(today))
    return out


@app.get("/movements")
def list_movements(
    db: DB,
    location_id: int | None = None,
    item_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> list[dict[str, Any]]:
    """The stock ledger, newest first."""
    query = select(Movement, Item, Batch).join(Item, Movement.item_id == Item.id).join(Batch, Movement.batch_id == Batch.id)
    if location_id is not None:
        query = query.where(or_(Movement.from_location_id == location_id, Movement.to_location_id == location_id))
    if item_id is not None:
        query = query.where(Movement.item_id == item_id)
    names = {l.id: l.name for l in db.scalars(select(Location))}
    return [
        {
            "id": m.id,
            "kind": m.kind,
            "sku": i.sku,
            "item_name": i.name,
            "lot_number": b.lot_number,
            "qty": m.qty,
            "from": names.get(m.from_location_id),
            "to": names.get(m.to_location_id),
            "reason": m.reason,
            "reference": m.reference,
            "actor": f"{m.actor_name} ({m.actor_role})",
            "occurred_at": m.occurred_at.isoformat(),
        }
        for m, i, b in db.execute(query.order_by(Movement.occurred_at.desc(), Movement.id.desc()).limit(limit))
    ]
