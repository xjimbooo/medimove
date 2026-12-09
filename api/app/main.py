from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Callable, Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app import db, forecast, seed, services, snapshot
from app.config import settings
from app.ws import hub


@asynccontextmanager
async def lifespan(_: FastAPI):
    forecast.get()  # train the demand model now (a few seconds) rather than on the first request
    seed.seed_if_empty()
    yield


app = FastAPI(title="MediMove API", version=settings.version, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def current() -> dict[str, Any]:
    with db.connect() as conn:
        return snapshot.build(conn)


async def change(action: Callable[..., None], *args: Any) -> dict[str, Any]:
    """Run one state change, then push the new snapshot to every open dashboard."""
    try:
        with db.connect() as conn:
            action(conn, *args)
            snap = snapshot.build(conn)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except services.ActionError as e:
        raise HTTPException(409, str(e)) from e
    await hub.broadcast({"type": "snapshot", "data": snap})
    return snap


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    """Opening the API's address in a browser shows its docs instead of a 404."""
    return RedirectResponse("/docs")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": settings.version}


@app.get("/dashboard")
def dashboard() -> dict[str, Any]:
    return current()


@app.websocket("/ws")
async def ws(socket: WebSocket) -> None:
    await hub.join(socket)
    try:
        await socket.send_json({"type": "snapshot", "data": current()})
        while True:
            await socket.receive_text()  # clients don't send anything; this just waits for disconnect
    except WebSocketDisconnect:
        pass
    finally:
        hub.leave(socket)


class Decision(BaseModel):
    note: str | None = None


@app.post("/transfers/{transfer_id}/approve")
async def approve(transfer_id: int, body: Decision | None = None) -> dict[str, Any]:
    return await change(services.approve, transfer_id, body.note if body else None)


@app.post("/transfers/{transfer_id}/reject")
async def reject(transfer_id: int, body: Decision | None = None) -> dict[str, Any]:
    return await change(services.reject, transfer_id, body.note if body else None)


class Scan(BaseModel):
    transfer_id: int
    kind: Literal["out", "in"]
    zone: str
    scanned_at: datetime | None = Field(None, description="Original scan time, for scans synced after being offline")


@app.post("/scans")
async def scan(body: Scan) -> dict[str, Any]:
    return await change(services.scan, body.transfer_id, body.kind, body.zone, body.scanned_at)


# Demo controls: stand in for the nurse and runner phones until those screens exist.


@app.post("/demo/reset")
async def demo_reset() -> dict[str, Any]:
    return await change(seed.reset)


@app.post("/demo/spike")
async def demo_spike() -> dict[str, Any]:
    return await change(services.spike)


class Heartbeat(BaseModel):
    transfer_id: int
    zone: str


@app.post("/demo/heartbeat")
async def demo_heartbeat(body: Heartbeat) -> dict[str, Any]:
    return await change(services.heartbeat, body.transfer_id, body.zone)


class Advance(BaseModel):
    minutes: float = Field(gt=0, le=24 * 60)


@app.post("/demo/advance")
async def demo_advance(body: Advance) -> dict[str, Any]:
    return await change(services.advance, body.minutes)


@app.post("/demo/delay")
async def demo_delay() -> dict[str, Any]:
    """Make the current run take more than 15 minutes while the phone keeps reporting."""
    return await change(services.delay)


class Busy(BaseModel):
    ward_id: str


@app.post("/demo/busy")
async def demo_busy(body: Busy) -> dict[str, Any]:
    return await change(services.make_busy, body.ward_id)


@app.post("/demo/bulk-transfer")
async def demo_bulk_transfer() -> dict[str, Any]:
    return await change(services.bulk_transfer)


class ForecastMode(BaseModel):
    mode: Literal["ai", "simple"]


@app.post("/forecast-mode")
async def forecast_mode(body: ForecastMode) -> dict[str, Any]:
    """Switch between the AI forecast and the simple rule (stock ÷ current usage)."""
    return await change(services.set_mode, body.mode)
