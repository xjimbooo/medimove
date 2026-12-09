"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";
import { Notice } from "@/components/Notice";
import { date, expiryText, rm } from "@/lib/format";
import { useRole } from "@/lib/role";
import type { ExpiryLot, MovementBrief } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

export default function ExpiryPage() {
  const { role } = useRole();
  const [days, setDays] = useState(90);
  const lots = useApi<ExpiryLot[]>(`/expiry?days=${days}`);
  const { post, busy, error, clearError } = useAction();
  const [done, setDone] = useState<string | null>(null);
  const rows = lots.data ?? [];
  const expired = rows.filter((l) => l.days_to_expiry < 0);
  const mayDispose = role === "storekeeper" || role === "supervisor" || role === "admin";

  const dispose = async (l: ExpiryLot) => {
    setDone(null);
    const res = await post<{ movements: MovementBrief[] }>("/disposals", {
      location_id: l.location_id, batch_id: l.batch_id, qty: null, reason: "Expired",
    });
    if (res) setDone(`Disposed of ${l.qty} ${l.unit} of ${l.item_name} (lot ${l.lot_number}) at ${l.location_name}.`);
  };

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Expiring stock</h2>
          <p className="muted">
            Every lot on a shelf that has expired or expires soon, soonest first. Use or move it before it expires; dispose
            of what already has.
          </p>
        </div>
        <div className="panel-tools mode-picker">
          {[30, 60, 90].map((d) => (
            <button key={d} className={days === d ? "chosen" : undefined} onClick={() => setDays(d)}>
              {d} days
            </button>
          ))}
        </div>
      </div>
      {error && <Notice kind="error" onClose={clearError}>{error}</Notice>}
      {done && <Notice kind="ok" onClose={() => setDone(null)}>{done}</Notice>}
      <p className="strong">
        {rows.length} lots · {rm(rows.reduce((s, l) => s + l.value_rm, 0))}
        {expired.length > 0 && (
          <span className="bad"> · {expired.length} already expired ({rm(expired.reduce((s, l) => s + l.value_rm, 0))})</span>
        )}
      </p>
      <div className="table-wrap">
        <table className="stock">
          <thead>
            <tr>
              <th>Expires</th>
              <th>Item</th>
              <th>Lot</th>
              <th>Location</th>
              <th className="num">Qty</th>
              <th className="num">Value</th>
              <th aria-label="Action" />
            </tr>
          </thead>
          <tbody>
            {rows.map((l) => (
              <tr key={`${l.batch_id}-${l.location_id}`}>
                <td className={l.days_to_expiry < 0 ? "bad strong" : l.days_to_expiry <= 30 ? "warn strong" : undefined}>
                  {date(l.expires_on)}
                  <div className="sub">{expiryText(l.days_to_expiry)}</div>
                </td>
                <td>
                  <span className="strong">{l.item_name}</span>
                  <div className="sku">{l.sku}</div>
                </td>
                <td className="sku">{l.lot_number}</td>
                <td>{l.location_name}</td>
                <td className="num strong">
                  {l.qty} {l.unit}
                </td>
                <td className="num">{rm(l.value_rm)}</td>
                <td>
                  {l.days_to_expiry < 0 && mayDispose && (
                    <button disabled={busy} onClick={() => dispose(l)}>
                      <Trash2 size={14} /> Dispose
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
