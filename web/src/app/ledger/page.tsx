"use client";

import { dateTime } from "@/lib/format";
import type { MovementRow } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export default function LedgerPage() {
  const moves = useApi<MovementRow[]>("/movements?limit=200");

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Stock ledger</h2>
          <p className="muted">
            Every change to stock, newest first. Stock is never edited directly; balances are the sum of these rows.
          </p>
        </div>
      </div>
      {moves.error && <div className="page-error">{moves.error}</div>}
      <div className="table-wrap">
        <table className="stock">
          <thead>
            <tr>
              <th>When</th>
              <th>Kind</th>
              <th>Item</th>
              <th>Lot</th>
              <th className="num">Qty</th>
              <th>From → To</th>
              <th>Reason</th>
              <th>By</th>
            </tr>
          </thead>
          <tbody>
            {moves.loading && !moves.data && (
              <tr>
                <td colSpan={8} className="empty">
                  Loading…
                </td>
              </tr>
            )}
            {moves.data?.map((m) => (
              <tr key={m.id}>
                <td>{dateTime(m.occurred_at)}</td>
                <td className="kind">{m.kind}</td>
                <td>
                  {m.item_name}
                  <div className="sku">{m.sku}</div>
                </td>
                <td className="sku">{m.lot_number}</td>
                <td className="num strong">{m.qty}</td>
                <td>
                  {m.from ?? "-"} → {m.to ?? "-"}
                </td>
                <td className="muted">{m.reason ?? "-"}</td>
                <td>{m.actor}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {moves.data && <p className="muted small">Showing the latest {moves.data.length} movements.</p>}
    </section>
  );
}
