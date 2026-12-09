"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { use } from "react";
import { StatusPill } from "@/components/StatusPill";
import { date, dateTime, expiryText, rm } from "@/lib/format";
import type { ItemDetail, MovementRow } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export default function ItemPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const item = useApi<ItemDetail>(`/items/${id}`);
  const moves = useApi<MovementRow[]>(`/movements?item_id=${id}&limit=20`);

  if (item.error) return <div className="page-error">{item.error}</div>;
  if (!item.data) return <p className="muted">Loading…</p>;
  const it = item.data;
  const total = it.locations.reduce((s, l) => s + l.qty, 0);

  return (
    <>
      <Link href="/catalogue" className="link">
        <ArrowLeft size={14} /> Catalogue
      </Link>

      <section className="panel">
        <div className="item-head">
          <div>
            <h2>{it.name}</h2>
            <div className="item-facts">
              <span>
                SKU <strong>{it.sku}</strong>
              </span>
              <span>
                Barcode <strong>{it.barcode}</strong>
              </span>
              <span>
                {it.category} · {it.unit}
                {it.pack_size > 1 && ` of ${it.pack_size}`}
              </span>
              <span>
                Unit cost <strong>{rm(it.unit_cost)}</strong>
              </span>
              <span>
                Supplier <strong>{it.supplier}</strong>
              </span>
            </div>
          </div>
          <div className="stat-value">
            {total} <span className="muted small">{it.unit} usable</span>
          </div>
        </div>
      </section>

      <section className="panel">
        <h2>Where it is</h2>
        <div className="table-wrap">
          <table className="stock">
            <thead>
              <tr>
                <th>Location</th>
                <th className="num">Quantity</th>
                <th>Min · par · max</th>
                <th className="num">Use / day</th>
                <th>Batches (earliest expiry first)</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {it.locations.map((l) => (
                <tr key={l.location_id}>
                  <td className="strong">{l.location_name}</td>
                  <td className="num strong">
                    {l.qty}
                    {l.expired_qty > 0 && <div className="sub bad">+{l.expired_qty} expired</div>}
                  </td>
                  <td>{l.par_qty !== null ? `${l.min_qty} · ${l.par_qty} · ${l.max_qty}` : "-"}</td>
                  <td className="num">{l.typical_daily_use ?? "-"}</td>
                  <td>
                    {l.batches.length === 0
                      ? "-"
                      : l.batches.map((b) => (
                          <div key={b.batch_id} className={b.days_to_expiry < 0 ? "bad" : b.days_to_expiry <= 30 ? "warn" : undefined}>
                            {b.lot_number}: {b.qty}, exp. {date(b.expires_on)} ({expiryText(b.days_to_expiry)})
                          </div>
                        ))}
                  </td>
                  <td>
                    <StatusPill status={l.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <h2>Recent movements</h2>
        <div className="table-wrap">
          <table className="stock">
            <thead>
              <tr>
                <th>When</th>
                <th>Kind</th>
                <th className="num">Qty</th>
                <th>Lot</th>
                <th>From → To</th>
                <th>By</th>
              </tr>
            </thead>
            <tbody>
              {moves.data?.map((m) => (
                <tr key={m.id}>
                  <td>{dateTime(m.occurred_at)}</td>
                  <td className="kind">{m.kind}</td>
                  <td className="num">{m.qty}</td>
                  <td className="sku">{m.lot_number}</td>
                  <td>
                    {m.from ?? "-"} → {m.to ?? "-"}
                  </td>
                  <td>{m.actor}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
