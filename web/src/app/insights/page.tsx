"use client";

import { BrainCircuit, Calculator } from "lucide-react";
import { useState } from "react";
import { Notice } from "@/components/Notice";
import { date, dateTime } from "@/lib/format";
import { useRole } from "@/lib/role";
import type { ForecastMethod, Insights } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

const time = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { hour: "numeric", minute: "2-digit", hour12: true });

export default function InsightsPage() {
  const { role } = useRole();
  const insights = useApi<Insights>("/insights");
  const { post, busy, error, clearError } = useAction();
  const [all, setAll] = useState(false);
  const d = insights.data;
  if (!d) return <p className="muted">{insights.error ?? "Loading the forecast…"}</p>;

  const m = d.model;
  const short = d.rows.filter((r) => r.shortfall > 0).sort((a, b) => b.shortfall - a.shortfall);
  const expiring = d.rows.filter((r) => r.expiring_unused > 0).sort((a, b) => b.expiring_unused - a.expiring_unused);
  const rows = all ? d.rows : [...short, ...expiring.filter((r) => !short.includes(r))];
  const switchTo = (mode: ForecastMethod) => post("/settings/forecast-mode", { mode });

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Forecast</h2>
            <p className="muted">
              Each ward&apos;s use until the next top-up at {time(d.next_topup)}, from{" "}
              {d.method === "ai" ? "the AI forecast" : "the simple rule (recent use continues)"}. Use in the last 6 hours
              counts, so a surge shows straight away.
            </p>
          </div>
          {(role === "supervisor" || role === "admin") && (
            <div className="mode-picker">
              <button className={d.method === "ai" ? "chosen" : undefined} disabled={busy} onClick={() => switchTo("ai")}>
                <BrainCircuit size={16} /> AI forecast
              </button>
              <button className={d.method === "simple" ? "chosen" : undefined} disabled={busy} onClick={() => switchTo("simple")}>
                <Calculator size={16} /> Simple rule
              </button>
            </div>
          )}
        </div>
        {error && <Notice kind="error" onClose={clearError}>{error}</Notice>}
        <p className="model-note">
          <BrainCircuit size={16} />
          <span>
            Gradient-boosting model trained on {m.history_days} days of <strong>simulated</strong> usage for {m.series} ward
            and item pairs. Scored on the last {m.test_days} days in two-week windows, each predicted by a model that never
            saw it: off by {m.model_mae} units a day on average, against {m.simple_mae} for the simple rule
            {m.improvement_pct !== null &&
              (m.improvement_pct > 0 ? ` (${m.improvement_pct}% better)` : " (no better: use the simple rule)")}
            .
          </span>
        </p>
        <div className="stats three">
          <div className="stat">
            <h3>Will run short</h3>
            <p className="stat-caption">Before the {time(d.next_topup)} top-up</p>
            <div className={`stat-value ${short.length ? "red" : ""}`}>{short.length}</div>
          </div>
          <div className="stat">
            <h3>Expiring unused</h3>
            <p className="stat-caption">Units that will expire before the ward uses them</p>
            <div className={`stat-value ${expiring.length ? "amber" : ""}`}>{expiring.reduce((s, r) => s + r.expiring_unused, 0)}</div>
          </div>
          <div className="stat">
            <h3>Surges</h3>
            <p className="stat-caption">Wards using an item faster than usual right now</p>
            <div className="stat-value">{d.rows.filter((r) => (r.surge ?? 0) > 1.5).length}</div>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>{all ? "Every ward and item" : "Needs attention"}</h2>
          <label className="lift-toggle">
            <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
            <span>Show everything ({d.rows.length})</span>
          </label>
        </div>
        {rows.length === 0 ? (
          <p className="muted">No ward will run short before the top-up, and nothing will expire unused.</p>
        ) : (
          <div className="table-wrap">
            <table className="stock">
              <thead>
                <tr>
                  <th>Ward</th>
                  <th>Item</th>
                  <th className="num">On shelf</th>
                  <th className="num">Use / hour</th>
                  <th>Runs out</th>
                  <th className="num">Short before top-up</th>
                  <th>Will expire unused</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={`${r.location_id}-${r.item_id}`}>
                    <td>{r.location_name}</td>
                    <td>
                      <span className="strong">{r.item_name}</span>
                      <div className="sku">{r.sku}</div>
                    </td>
                    <td className="num strong">
                      {r.stock}
                      {r.incoming > 0 && <div className="sub muted">+{r.incoming} coming</div>}
                    </td>
                    <td className="num">
                      {r.rate_per_hour}
                      {r.surge && r.surge > 1.2 && <div className="sub warn strong">{r.surge}× usual</div>}
                    </td>
                    <td className={r.shortfall > 0 ? "bad strong" : undefined}>{r.runs_out_at ? dateTime(r.runs_out_at) : "-"}</td>
                    <td className={`num ${r.shortfall > 0 ? "bad strong" : "muted"}`}>{r.shortfall || "-"}</td>
                    <td>
                      {r.expiring_unused > 0
                        ? r.batches.filter((b) => b.spare > 0).map((b) => (
                            <div key={b.batch_id} className="warn">
                              {b.spare} of lot {b.lot_number} (exp. {date(b.expires_on)})
                            </div>
                          ))
                        : <span className="muted">-</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
