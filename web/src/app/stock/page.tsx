"use client";

import { ChevronDown, ChevronUp, Filter, MapPin, Search } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Fragment, Suspense, useState } from "react";
import { StatusPill } from "@/components/StatusPill";
import { date, expiryText, STATUS_LABEL } from "@/lib/format";
import type { Location, StockRow, StockStatus } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export default function StockPage() {
  // useSearchParams needs a Suspense boundary for static builds.
  return (
    <Suspense>
      <Stock />
    </Suspense>
  );
}

function Level({ row }: { row: StockRow }) {
  if (row.par_qty === null) return null;
  const pct = Math.min(100, (row.qty / Math.max(row.max_qty ?? row.par_qty, 1)) * 100);
  return (
    <div className={`level-bar ${row.status}`} title={`min ${row.min_qty} · par ${row.par_qty} · max ${row.max_qty}`}>
      <span style={{ width: `${pct}%` }} />
    </div>
  );
}

function Stock() {
  const params = useSearchParams();
  const [locationId, setLocationId] = useState(params.get("location") ?? "");
  const [status, setStatus] = useState(params.get("status") ?? "");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const locations = useApi<Location[]>("/locations");
  const query = new URLSearchParams();
  if (locationId) query.set("location_id", locationId);
  if (status) query.set("status", status);
  const stock = useApi<StockRow[]>(`/stock?${query}`);

  const needle = q.trim().toLowerCase();
  const order = Object.keys(STATUS_LABEL) as StockStatus[]; // worst first
  const rows = (stock.data ?? [])
    .filter((r) => !needle || `${r.item_name} ${r.sku} ${r.location_name}`.toLowerCase().includes(needle))
    .sort((a, b) => order.indexOf(a.status) - order.indexOf(b.status) || a.location_id - b.location_id);

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Stock by location</h2>
        <div className="panel-tools">
          <label className="search small">
            <Search size={16} />
            <input placeholder="Search item or SKU" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
          <label className="select">
            <MapPin size={14} />
            <select value={locationId} onChange={(e) => setLocationId(e.target.value)}>
              <option value="">All locations</option>
              {locations.data?.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </select>
          </label>
          <label className="select">
            <Filter size={14} />
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All statuses</option>
              {(Object.keys(STATUS_LABEL) as StockStatus[]).map((s) => (
                <option key={s} value={s}>
                  {STATUS_LABEL[s]}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {stock.error && <div className="page-error">{stock.error}</div>}

      <div className="table-wrap">
        <table className="stock">
          <thead>
            <tr>
              <th>Item</th>
              <th>Location</th>
              <th className="num">Quantity</th>
              <th>Level (min · par · max)</th>
              <th className="num">Days of stock</th>
              <th>Next expiry</th>
              <th>Status</th>
              <th aria-label="Batches" />
            </tr>
          </thead>
          <tbody>
            {stock.loading && !stock.data && (
              <tr>
                <td colSpan={8} className="empty">
                  Loading…
                </td>
              </tr>
            )}
            {stock.data && rows.length === 0 && (
              <tr>
                <td colSpan={8} className="empty">
                  Nothing matches.
                </td>
              </tr>
            )}
            {rows.map((r) => {
              const key = `${r.location_id}-${r.item_id}`;
              const expanded = open === key;
              const next = r.batches.find((b) => b.days_to_expiry >= 0);
              return (
                <Fragment key={key}>
                  <tr className={expanded ? "expanded" : undefined}>
                    <td>
                      <Link href={`/catalogue/${r.item_id}`}>{r.item_name}</Link>
                      <div className="sku">{r.sku}</div>
                    </td>
                    <td>{r.location_name}</td>
                    <td className="num strong">
                      {r.qty} {r.unit}
                      {r.expired_qty > 0 && <div className="sub bad">+{r.expired_qty} expired</div>}
                    </td>
                    <td>
                      {r.par_qty !== null ? `${r.min_qty} · ${r.par_qty} · ${r.max_qty}` : <span className="muted">-</span>}
                      <Level row={r} />
                    </td>
                    <td className="num">{r.days_of_stock ?? "-"}</td>
                    <td className={next && next.days_to_expiry <= 30 ? "warn strong" : undefined}>
                      {next ? `${date(next.expires_on)} (${expiryText(next.days_to_expiry)})` : "-"}
                    </td>
                    <td>
                      <StatusPill status={r.status} />
                    </td>
                    <td>
                      {r.batches.length > 0 && (
                        <button
                          className="icon-btn"
                          aria-label={expanded ? "Hide batches" : "Show batches"}
                          onClick={() => setOpen(expanded ? null : key)}
                        >
                          {expanded ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
                        </button>
                      )}
                    </td>
                  </tr>
                  {expanded && (
                    <tr className="batches-row">
                      <td colSpan={8}>
                        <div className="batches">
                          {r.batches.map((b) => (
                            <div key={b.batch_id} className="batch">
                              <strong>Lot {b.lot_number}</strong>
                              <span>
                                {b.qty} {r.unit}
                              </span>
                              <span className={b.days_to_expiry < 0 ? "bad strong" : b.days_to_expiry <= 30 ? "warn strong" : "muted"}>
                                expires {date(b.expires_on)} ({expiryText(b.days_to_expiry)})
                              </span>
                            </div>
                          ))}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      {stock.data && (
        <p className="muted small">
          {rows.length} rows. Quantity counts usable stock only; expired batches are shown separately.
        </p>
      )}
    </section>
  );
}
