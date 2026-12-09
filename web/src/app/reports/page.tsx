"use client";

import { Download } from "lucide-react";
import { useState } from "react";
import { EsgBoard } from "@/components/EsgBoard";
import { API_URL } from "@/lib/api";
import { useApi } from "@/lib/useApi";

const REPORTS = [
  { key: "stock-value", title: "Stock value", about: "Usable and expired stock value at each location, at unit cost." },
  { key: "usage", title: "Usage (30 days)", about: "Units used per location and item over the last 30 days, most valuable first." },
  { key: "waste", title: "Waste", about: "Every disposal recorded in the ledger, with the lot, reason and who did it." },
  { key: "transfers", title: "Transfer times", about: "Delivered transfers: wait from approval to pickup, carry time, and units rescued." },
] as const;

type Row = Record<string, string | number | null>;

const LABELS: Record<string, string> = {
  value_rm: "Value (RM)",
  expired_value_rm: "Expired (RM)",
  per_day: "Per day",
  approved_to_pickup_min: "Wait (min)",
  carry_min: "Carry (min)",
  rescued_from_expiry: "Rescued",
  expired_on: "Expired on",
};

function label(key: string) {
  return LABELS[key] ?? key.charAt(0).toUpperCase() + key.slice(1).replace(/_/g, " ");
}

function cell(key: string, v: Row[string]) {
  if (v === null || v === undefined) return "-";
  if (typeof v === "number" && key.endsWith("_rm")) return v.toLocaleString("en-MY", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (key === "when" && typeof v === "string") return new Date(v).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
  return String(v);
}

export default function ReportsPage() {
  const [key, setKey] = useState<(typeof REPORTS)[number]["key"]>("stock-value");
  const report = REPORTS.find((r) => r.key === key)!;
  const rows = useApi<Row[]>(`/reports/${key}`);
  const cols = rows.data?.[0] ? Object.keys(rows.data[0]) : [];

  return (
    <>
      <section className="panel">
        <h2>ESG scoreboard</h2>
        <EsgBoard />
      </section>

      <section className="panel">
        <div className="panel-head">
          <div className="report-tabs">
            {REPORTS.map((r) => (
              <button key={r.key} className={r.key === key ? "active" : undefined} onClick={() => setKey(r.key)}>
                {r.title}
              </button>
            ))}
          </div>
          <div className="panel-tools">
            <a className="button" href={`${API_URL}/reports/${key}.csv`}>
              <Download size={16} /> Download CSV
            </a>
          </div>
        </div>
        <p className="muted">{report.about}</p>
        {!rows.data ? (
          <p className="muted">{rows.error ?? "Loading…"}</p>
        ) : rows.data.length === 0 ? (
          <p className="muted">Nothing to report yet.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  {cols.map((c) => (
                    <th key={c}>{label(c)}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.data.slice(0, 200).map((r, i) => (
                  <tr key={i}>
                    {cols.map((c) => (
                      <td key={c} className={typeof r[c] === "number" ? "num" : undefined}>
                        {cell(c, r[c])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {rows.data && rows.data.length > 200 && <p className="muted small">Showing 200 of {rows.data.length}. The CSV has all of them.</p>}
      </section>
    </>
  );
}
