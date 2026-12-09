"""Database tables.

Rule 1 of the IMS: stock is never edited directly. Every change is a row in `movements`;
`stock_balances` is the running total per location and batch, updated in the same transaction
(see app/ledger.py). Purchase orders, transfers, counts, alerts and forecasts arrive in later
migrations.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

LOCATION_KINDS = ("store", "ward", "theatre", "icu", "emergency")
MOVEMENT_KINDS = (
    "opening",  # starting stock when the system goes live
    "receive",  # from a supplier into a location
    "issue",  # store to a ward (top-up or request)
    "transfer",  # ward to ward
    "use",  # used on patients at a location
    "adjust",  # correction with a reason
    "count",  # difference found by a stock count
    "dispose",  # expired or damaged, thrown away
    "return",  # back to the store or supplier
)
ROLES = ("storekeeper", "nurse", "runner", "supervisor", "admin", "system")


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    phone: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(120))
    lead_time_days: Mapped[int] = mapped_column(Integer, default=3)


class Location(Base):
    __tablename__ = "locations"
    __table_args__ = (CheckConstraint(f"kind IN {LOCATION_KINDS}", name="location_kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))
    map_x: Mapped[int] = mapped_column(Integer, default=0)
    map_y: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(default=True)


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(60))
    unit: Mapped[str] = mapped_column(String(20), default="each")
    pack_size: Mapped[int] = mapped_column(Integer, default=1)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    barcode: Mapped[str | None] = mapped_column(String(40), unique=True)
    default_supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    active: Mapped[bool] = mapped_column(default=True)

    default_supplier: Mapped[Supplier | None] = relationship()


class Batch(Base):
    """A lot of one item from one delivery, with its expiry date."""

    __tablename__ = "batches"
    __table_args__ = (UniqueConstraint("item_id", "lot_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    lot_number: Mapped[str] = mapped_column(String(40))
    expires_on: Mapped[date] = mapped_column(Date)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    received_on: Mapped[date | None] = mapped_column(Date)

    item: Mapped[Item] = relationship()


class StockBalance(Base):
    """Quantity of one batch at one location. Only app/ledger.py writes here."""

    __tablename__ = "stock_balances"
    __table_args__ = (
        UniqueConstraint("location_id", "batch_id"),
        CheckConstraint("qty >= 0", name="balance_not_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    qty: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    batch: Mapped[Batch] = relationship()
    location: Mapped[Location] = relationship()


class Movement(Base):
    """One change to stock. Stock goes out of `from_location` and into `to_location`."""

    __tablename__ = "movements"
    __table_args__ = (
        CheckConstraint(f"kind IN {MOVEMENT_KINDS}", name="movement_kind"),
        CheckConstraint("qty > 0", name="movement_qty_positive"),
        CheckConstraint(
            "from_location_id IS NOT NULL OR to_location_id IS NOT NULL", name="movement_has_a_location"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    qty: Mapped[int] = mapped_column(Integer)
    from_location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"), index=True)
    to_location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id"), index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(String(60))  # e.g. PO-0012, TR-0040
    actor_role: Mapped[str] = mapped_column(String(20))
    actor_name: Mapped[str] = mapped_column(String(80))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # When a phone records a scan offline, occurred_at keeps the phone's time; recorded_at is when it synced.
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ParLevel(Base):
    """How much of an item a location should hold: top up to par when it falls below min."""

    __tablename__ = "par_levels"
    __table_args__ = (
        UniqueConstraint("location_id", "item_id"),
        CheckConstraint("min_qty <= par_qty AND par_qty <= max_qty", name="par_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    min_qty: Mapped[int] = mapped_column(Integer)
    par_qty: Mapped[int] = mapped_column(Integer)
    max_qty: Mapped[int] = mapped_column(Integer)
    typical_daily_use: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=0)


class UsageDaily(Base):
    """Simulated usage history per day (forecast training data). Not stock movements."""

    __tablename__ = "usage_daily"
    __table_args__ = (UniqueConstraint("location_id", "item_id", "day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"))
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    day: Mapped[date] = mapped_column(Date, index=True)
    qty: Mapped[int] = mapped_column(Integer)


class Receipt(Base):
    """A delivery received into a location (goods received note). Purchase orders link in on Day 4."""

    __tablename__ = "receipts"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"))
    reference: Mapped[str | None] = mapped_column(String(60))  # supplier's delivery note number
    received_by_role: Mapped[str] = mapped_column(String(20))
    received_by_name: Mapped[str] = mapped_column(String(80))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    supplier: Mapped[Supplier] = relationship()
    location: Mapped[Location] = relationship()
    lines: Mapped[list[ReceiptLine]] = relationship(back_populates="receipt", order_by="ReceiptLine.id")

    @property
    def number(self) -> str:
        return f"GRN-{self.id:05d}"


class ReceiptLine(Base):
    __tablename__ = "receipt_lines"
    __table_args__ = (CheckConstraint("qty > 0", name="receipt_qty_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey("receipts.id"), index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    qty: Mapped[int] = mapped_column(Integer)
    movement_id: Mapped[int] = mapped_column(ForeignKey("movements.id"))

    receipt: Mapped[Receipt] = relationship(back_populates="lines")
    batch: Mapped[Batch] = relationship()


class AuditLog(Base):
    """Who did what, for actions that aren't stock movements (approvals, settings, edits)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    actor_role: Mapped[str] = mapped_column(String(20))
    actor_name: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
