"use client";

import { Boxes, CalendarClock, CircleSlash, PackageX, TriangleAlert, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { StatusPill } from "@/components/StatusPill";
import { rm } from "@/lib/format";
import type { StockRow, StockStatus, Summary } from "@/lib/types";
import { useApi } from "@/lib/useApi";

const CARDS: { status: StockStatus | null; title: string; caption: string; tone: string; icon: LucideIcon }[] = [
  { status: null, title: "Items", caption: "Consumables in the catalogue", tone: "teal", icon: Boxes },
  { status: "low", title: "Low stock", caption: "Below the ward's minimum level", tone: "amber", icon: TriangleAlert },
  { status: "out", title: "Out of stock", caption: "None left where a ward needs it", tone: "red", icon: CircleSlash },
  { status: "expiring", title: "Expiring", caption: "Batches expiring within 30 days", tone: "amber", icon: CalendarClock },
  { status: "expired", title: "Expired", caption: "Past expiry, still on a shelf", tone: "red", icon: PackageX },
];

// Worst problems first in the attention list.
const ORDER: StockStatus[] = ["out", "expired", "low", "expiring"];

export default function DashboardPage() {
  const summary = useApi<Summary>("/summary");
  const stock = useApi<StockRow[]>("/stock");
  const error = summary.error ?? stock.error;

  const attention = (stock.data ?? [])
    .filter((r) => ORDER.includes(r.status))
    .sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status));

  return (
    <>
      {error && <div className="page-error">{error}</div>}
      {summary.data && (
        <div className="stats five">
          {CARDS.map(({ status, title, caption, tone, icon: Icon }) => {
            const value = status ? summary.data!.status_counts[status] : summary.data!.items;
            return (
              <Link key={title} href={status ? `/stock?status=${status}` : "/catalogue"} className="stat-link">
                <div className="stat">
                  <div className="stat-head">
                    <span className={`stat-icon ${tone}`}>
                      <Icon size={22} strokeWidth={1.8} />
                    </span>
                    <h3>{title}</h3>
                  </div>
                  <p className="stat-caption">{caption}</p>
                  <div className={`stat-value ${status && value > 0 ? (tone === "teal" ? "" : tone) : ""}`}>{value}</div>
                </div>
              </Link>
            );
          })}
        </div>
      )}

      <div className="row two">
        <section className="card">
          <h2>Needs attention</h2>
          {stock.loading && !stock.data ? (
            <p className="muted">Loading…</p>
          ) : attention.length === 0 ? (
            <p className="muted">Nothing needs attention.</p>
          ) : (
            <ul className="attention">
              {attention.slice(0, 12).map((r) => (
                <li key={`${r.location_id}-${r.item_id}`}>
                  <div>
                    <Link className="link" href={`/catalogue/${r.item_id}`}>
                      {r.item_name}
                    </Link>
                    <div className="where">
                      {r.location_name} · {r.qty} {r.unit}
                      {r.min_qty !== null && ` (min ${r.min_qty})`}
                      {r.expired_qty > 0 && ` · ${r.expired_qty} expired`}
                      {r.expiring_qty > 0 && ` · ${r.expiring_qty} expiring`}
                    </div>
                  </div>
                  <StatusPill status={r.status} />
                </li>
              ))}
            </ul>
          )}
          {attention.length > 12 && (
            <p>
              <Link className="link" href="/stock">
                See all {attention.length} in Stock →
              </Link>
            </p>
          )}
        </section>

        {summary.data && (
          <section className="card">
            <h2>Stock value</h2>
            <div className="stat-value">{rm(summary.data.stock_value_rm)}</div>
            <p className="muted">
              Usable stock across {summary.data.locations} locations, at unit cost.
            </p>
            <h2 style={{ marginTop: 20 }}>Expired on shelves</h2>
            <div className="stat-value red">{rm(summary.data.expired_value_rm)}</div>
            <p className="muted">Should be quarantined and disposed of (with a reason) so it is never used.</p>
          </section>
        )}
      </div>
    </>
  );
}
