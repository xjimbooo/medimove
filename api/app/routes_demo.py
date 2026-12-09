"""Demo controls, ESG scoreboard and reports."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import clock, demo, reports
from app import transfers as tr
from app.actor import require
from app.db import get_session
from app.ledger import Actor

router = APIRouter()
DB = Annotated[Session, Depends(get_session)]
Presenter = Annotated[Actor, Depends(require("supervisor", "admin", to="use the demo controls"))]


@router.get("/demo", tags=["demo"])
def demo_state(db: DB) -> dict[str, Any]:
    return demo.state(db)


@router.post("/demo/restart", tags=["demo"])
def restart(db: DB, actor: Presenter) -> dict[str, Any]:
    """Fresh demo data, clock at the next 11 PM. Wipes everything: demo only."""
    demo.restart(db)
    return demo.state(db)


class Minutes(BaseModel):
    minutes: int = Field(ge=1, le=24 * 60)


@router.post("/demo/advance", tags=["demo"])
def advance(body: Minutes, db: DB, actor: Presenter) -> dict[str, Any]:
    demo.advance(db, body.minutes)
    db.commit()
    return demo.state(db)


@router.post("/demo/spike", tags=["demo"])
def spike(db: DB, actor: Presenter) -> dict[str, Any]:
    used = demo.spike(db)
    db.commit()
    return {"used": used, **demo.state(db)}


class Busy(BaseModel):
    location_code: str = "WARD-C"


@router.post("/demo/busy", tags=["demo"])
def busy(body: Busy, db: DB, actor: Presenter) -> dict[str, Any]:
    used = demo.busy(db, body.location_code)
    db.commit()
    return {"used": used, **demo.state(db)}


@router.post("/demo/planned", tags=["demo"])
def planned(db: DB, actor: Presenter) -> dict[str, Any]:
    """20 IV sets Ward A -> theatre, planned and approved: moved, not counted as demand."""
    t = demo.planned(db, actor)
    db.commit()
    return tr.to_dict(t)


class RunnerStep(BaseModel):
    transfer_id: int
    step: Literal["scan_out", "lift", "scan_in"]


@router.post("/demo/runner", tags=["demo"])
def runner(body: RunnerStep, db: DB, actor: Presenter) -> dict[str, Any]:
    try:
        t = demo.runner_step(db, body.transfer_id, body.step)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    db.commit()
    return tr.to_dict(t, with_events=True)


class TransferRef(BaseModel):
    transfer_id: int


@router.post("/demo/delay", tags=["demo"])
def delay(body: TransferRef, db: DB, actor: Presenter) -> dict[str, Any]:
    try:
        t = demo.delay(db, body.transfer_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    db.commit()
    return tr.to_dict(t, with_events=True)


class DripChange(BaseModel):
    location_id: int
    bed: str = Field(min_length=1, max_length=10)
    key: str = Field(min_length=4, max_length=50)
    story_id: str = Field(min_length=1, max_length=40)
    fluid_sku: str | None = Field(default=None, max_length=20)


@router.post("/drip/change", tags=["dripometer"])
def drip_change(
    body: DripChange, db: DB,
    actor: Annotated[Actor, Depends(require("nurse", "supervisor", "admin", to="record a drip-set change"))],
) -> dict[str, Any]:
    """Record a bed's drip change: one IV drip set and one bag of its fluid (counted once per key)."""
    m, new = demo.drip_set_change(db, actor, body.location_id, body.bed, body.key, body.story_id, body.fluid_sku)
    db.commit()
    return {"movement_id": m.id, "new": new}


@router.get("/esg", tags=["reports"])
def esg(db: DB) -> dict[str, Any]:
    return reports.esg(db)


@router.get("/reports/{name}", tags=["reports"])
def report(name: str, db: DB) -> Any:
    """stock-value, usage, waste or transfers. Add .csv for a spreadsheet file."""
    csv = name.endswith(".csv")
    key = name.removesuffix(".csv")
    if key not in reports.REPORTS:
        raise HTTPException(404, f"Reports: {', '.join(reports.REPORTS)}")
    rows = reports.REPORTS[key](db)
    if csv:
        stamp = clock.now().strftime("%Y%m%d-%H%M")
        return Response(reports.to_csv(rows), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="medimove-{key}-{stamp}.csv"'})
    return rows
