"use client";

import { ChevronDown, ChevronUp, Filter, Search } from "lucide-react";
import { Fragment, useState } from "react";
import { day, time } from "@/lib/format";
import type { Ward } from "@/lib/types";

type Status = "good" | "short" | "expiry" | "reserve" | "theatre";

const STATUS: Record<Status, { label: string; className: string }> = {
  good: { label: "Good", className: "ok" },
  short: { label: "Will run short", className: "critical" },
  expiry: { label: "Expiry risk", className: "warn" },
  reserve: { label: "Reserve", className: "neutral" },
  theatre: { label: "Theatre", className: "neutral" },
};

function statusOf(w: Ward): Status {
  if (w.kind === "store") return "reserve";
  if (w.kind === "theatre") return "theatre";
  if (w.health === "critical") return "short";
  if (w.health === "warn") return "expiry";
  return "good";
}

function lastsUntil(w: Ward): string {
  if (!w.runs_out_at || w.hours_left === null) return "-";
  const when = w.hours_left >= 24 ? day(w.runs_out_at) : time(w.runs_out_at);
  const span = w.hours_left < 48 ? `${Math.round(w.hours_left)} h` : `${Math.round(w.hours_left / 24)} days`;
  return `${when} · ${span}`;
}

function usage(w: Ward): string {
  if (w.usage_per_hour === 0) return "-";
  return w.usage_per_hour >= 1 ? `${w.usage_per_hour} / hour` : `${w.usage_per_day} / day`;
}

/** The AI forecast's average rate until the delivery, when it differs enough from the current rate to matter. */
function forecastNote(w: Ward): string | null {
  if (w.forecast_per_hour === null || w.usage_per_hour < 1) return null;
  return `forecast ${w.forecast_per_hour} / hour`;
}

type Props = { wards: Ward[]; item: string; query: string; onQuery: (q: string) => void };

export function StockTable({ wards, item, query, onQuery }: Props) {
  const [filter, setFilter] = useState<Status | "all">("all");
  const [open, setOpen] = useState<string | null>(null);

  const q = query.trim().toLowerCase();
  const rows = wards.filter(
    (w) => (filter === "all" || statusOf(w) === filter) && (!q || w.name.toLowerCase().includes(q)),
  );

  return (
    <section className="panel" id="stock">
      <div className="panel-head">
        <h2>Stock Overview</h2>
        <div className="panel-tools">
          <label className="search small">
            <Search size={16} />
            <input placeholder="Search ward" value={query} onChange={(e) => onQuery(e.target.value)} />
          </label>
          <label className="select">
            <Filter size={14} />
            <select value={filter} onChange={(e) => setFilter(e.target.value as Status | "all")}>
              <option value="all">All statuses</option>
              {(Object.keys(STATUS) as Status[]).map((s) => (
                <option key={s} value={s}>
                  {STATUS[s].label}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <div className="table-wrap">
      <table className="stock">
        <thead>
          <tr>
            <th>Location</th>
            <th>Item</th>
            <th>Quantity</th>
            <th>Usage</th>
            <th>Lasts until</th>
            <th>Next delivery</th>
            <th>Expiring unused</th>
            <th>Last counted</th>
            <th>Status</th>
            <th aria-label="Action" />
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr>
              <td colSpan={10} className="empty">
                No wards match.
              </td>
            </tr>
          )}
          {rows.map((w) => {
            const s = STATUS[statusOf(w)];
            const expanded = open === w.id;
            return (
              <Fragment key={w.id}>
                <tr className={expanded ? "expanded" : undefined}>
                  <td className="strong">{w.name}</td>
                  <td>{item}</td>
                  <td className="strong">{w.stock} sets</td>
                  <td>
                    {usage(w)}
                    {forecastNote(w) && <div className="sub muted">{forecastNote(w)}</div>}
                  </td>
                  <td className={w.shortfall > 0 ? "bad strong" : undefined}>{lastsUntil(w)}</td>
                  <td>{w.kind !== "ward" ? "-" : time(w.next_delivery_at)}</td>
                  <td className={w.expiring_unused > 0 ? "warn strong" : undefined}>
                    {w.kind !== "ward" ? "-" : w.expiring_unused}
                  </td>
                  <td>{time(w.counted_at)}</td>
                  <td>
                    <span className={`pill ${s.className}`}>{s.label}</span>
                    {w.shortfall > 0 && <div className="sub bad">{w.shortfall} short</div>}
                  </td>
                  <td>
                    <button
                      className="icon-btn"
                      aria-label={expanded ? "Hide batches" : "Show batches"}
                      onClick={() => setOpen(expanded ? null : w.id)}
                    >
                      {expanded ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
                    </button>
                  </td>
                </tr>
                {expanded && (
                  <tr className="batches-row">
                    <td colSpan={10}>
                      <div className="batches">
                        {w.batches.map((b) => (
                          <div key={b.id} className="batch">
                            <strong>Batch {b.id}</strong>
                            <span>{b.qty} sets</span>
                            <span>expires {day(b.expires_at)}</span>
                            {b.spare > 0 ? (
                              <span className="warn strong">{b.spare} will expire unused</span>
                            ) : (
                              <span className="muted">used in time</span>
                            )}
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
    </section>
  );
}
