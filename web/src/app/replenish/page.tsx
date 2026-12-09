"use client";

import { FilePlus2, PackagePlus, Send, Truck, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Notice } from "@/components/Notice";
import { date, rm } from "@/lib/format";
import type { PurchaseOrder, ReorderSuggestion, TopUpSuggestion, Transfer } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

export default function ReplenishPage() {
  return (
    <>
      <TopUps />
      <Reorders />
      <PurchaseOrders />
    </>
  );
}

const key = (s: TopUpSuggestion) => `${s.location_id}-${s.item_id}`;

function TopUps() {
  const suggestions = useApi<TopUpSuggestion[]>("/top-ups/suggestions");
  const { post, busy, error, clearError } = useAction();
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [qty, setQty] = useState<Record<string, string>>({});
  const [done, setDone] = useState<string | null>(null);
  const rows = suggestions.data ?? [];

  // Urgent ones (below min) are ticked by default; the rest are optional top-ups to par.
  // Depends on the API data itself (rows is a new [] on every render while loading).
  useEffect(() => {
    const data = suggestions.data;
    if (!data) return;
    setPicked((p) => {
      const fresh = data.filter((s) => !(key(s) in p));
      if (fresh.length === 0) return p; // nothing new: keep the same object, no re-render
      const next = { ...p };
      for (const s of fresh) next[key(s)] = s.urgent && s.qty > 0;
      return next;
    });
  }, [suggestions.data]);

  const chosen = rows.filter((s) => picked[key(s)] && Number(qty[key(s)] ?? s.qty) > 0);

  const create = async () => {
    setDone(null);
    const res = await post<{ transfers: Transfer[] }>("/top-ups", {
      lines: chosen.map((s) => ({ location_id: s.location_id, item_id: s.item_id, qty: Number(qty[key(s)] ?? s.qty) })),
    });
    if (res) {
      setDone(`${res.transfers.length} top-up task(s) created and approved. Runners see them on their phones.`);
      setPicked({});
      setQty({});
    }
  };

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Ward top-ups</h2>
          <p className="muted">Ward items below par, topped back up from the store. Ticked: below the minimum.</p>
        </div>
        <div className="panel-tools">
          <button className="primary" disabled={busy || chosen.length === 0} onClick={create}>
            <Truck size={16} /> Create {chosen.length || ""} top-up task{chosen.length === 1 ? "" : "s"}
          </button>
        </div>
      </div>
      {error && <Notice kind="error" onClose={clearError}>{error}</Notice>}
      {done && (
        <Notice kind="ok" onClose={() => setDone(null)}>
          {done} <Link className="link" href="/transfers">See transfers</Link>
        </Notice>
      )}
      {suggestions.data === null ? (
        <p className="muted">{suggestions.error ?? "Loading…"}</p>
      ) : rows.length === 0 ? (
        <p className="muted">Every ward is at par, or a top-up is already on its way.</p>
      ) : (
        <div className="table-wrap">
          <table className="stock">
            <thead>
              <tr>
                <th aria-label="Pick" />
                <th>Ward</th>
                <th>Item</th>
                <th className="num">On shelf</th>
                <th className="num">Min · par</th>
                <th className="num">On its way</th>
                <th>Send</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => (
                <tr key={key(s)}>
                  <td>
                    <input type="checkbox" checked={!!picked[key(s)]} disabled={s.qty === 0}
                      onChange={(e) => setPicked((p) => ({ ...p, [key(s)]: e.target.checked }))} />
                  </td>
                  <td>{s.location_name}</td>
                  <td>
                    <span className="strong">{s.item_name}</span>
                    <div className="sku">{s.sku}</div>
                  </td>
                  <td className={`num strong ${s.urgent ? "bad" : ""}`}>{s.on_shelf}</td>
                  <td className="num">
                    {s.min_qty} · {s.par_qty}
                  </td>
                  <td className="num">{s.incoming || "-"}</td>
                  <td>
                    <span className="qty-input">
                      <input type="number" min={0} value={qty[key(s)] ?? String(s.qty)}
                        onChange={(e) => setQty((q) => ({ ...q, [key(s)]: e.target.value }))} />
                      <span className="muted small">{s.unit}</span>
                    </span>
                    {s.store_short && <div className="sub warn">Store can't send it all</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Reorders() {
  const suggestions = useApi<ReorderSuggestion[]>("/purchase-orders/suggestions");
  const { post, busy, error, clearError } = useAction();
  const [done, setDone] = useState<string | null>(null);

  const bySupplier = useMemo(() => {
    const groups = new Map<number, ReorderSuggestion[]>();
    for (const s of suggestions.data ?? []) {
      if (s.supplier_id == null) continue;
      groups.set(s.supplier_id, [...(groups.get(s.supplier_id) ?? []), s]);
    }
    return [...groups.values()];
  }, [suggestions.data]);

  const draft = async (lines: ReorderSuggestion[]) => {
    setDone(null);
    const po = await post<PurchaseOrder>("/purchase-orders", {
      supplier_id: lines[0].supplier_id,
      lines: lines.map((l) => ({ item_id: l.item_id, qty: l.qty })),
      note: "From reorder suggestions",
    });
    if (po) setDone(`${po.number} drafted for ${po.supplier_name} (${rm(po.value_rm)}). Check it, then send.`);
  };

  return (
    <section className="panel">
      <h2>Store reorders</h2>
      <p className="muted">
        Items the central store will run short of before a new delivery could arrive (supplier lead time + 7 days of
        safety stock). Orders cover 30 days.
      </p>
      {error && <Notice kind="error" onClose={clearError}>{error}</Notice>}
      {done && <Notice kind="ok" onClose={() => setDone(null)}>{done}</Notice>}
      {suggestions.data === null ? (
        <p className="muted">{suggestions.error ?? "Loading…"}</p>
      ) : bySupplier.length === 0 ? (
        <p className="muted">Nothing to reorder: the store has enough, counting what is already on order.</p>
      ) : (
        bySupplier.map((lines) => (
          <div key={lines[0].supplier_id} className="supplier-block">
            <div className="panel-head">
              <h3>
                {lines[0].supplier_name} <span className="muted small">· delivers in {lines[0].lead_time_days} days</span>
              </h3>
              <button disabled={busy} onClick={() => draft(lines)}>
                <FilePlus2 size={16} /> Draft PO ({rm(lines.reduce((s, l) => s + l.value_rm, 0))})
              </button>
            </div>
            <table className="stock">
              <thead>
                <tr>
                  <th>Item</th>
                  <th className="num">In store</th>
                  <th className="num">On order</th>
                  <th className="num">Use / day</th>
                  <th className="num">Lasts</th>
                  <th className="num">Order</th>
                </tr>
              </thead>
              <tbody>
                {lines.map((l) => (
                  <tr key={l.item_id}>
                    <td>
                      <span className="strong">{l.item_name}</span>
                      <div className="sku">{l.sku}</div>
                    </td>
                    <td className="num">{l.in_store}</td>
                    <td className="num">{l.on_order || "-"}</td>
                    <td className="num">{l.daily_use}</td>
                    <td className="num bad strong">{l.days_covered} d</td>
                    <td className="num strong">
                      {l.qty} {l.unit}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))
      )}
    </section>
  );
}

const PO_LABEL = { draft: "Draft", sent: "Sent", partly_received: "Partly received", received: "Received", cancelled: "Cancelled" };

function PurchaseOrders() {
  const pos = useApi<PurchaseOrder[]>("/purchase-orders");
  const { post, busy, error, clearError } = useAction();

  return (
    <section className="panel">
      <h2>Purchase orders</h2>
      {error && <Notice kind="error" onClose={clearError}>{error}</Notice>}
      {pos.data?.length === 0 ? (
        <p className="muted">No purchase orders yet.</p>
      ) : (
        <div className="table-wrap">
          <table className="stock">
            <thead>
              <tr>
                <th>PO</th>
                <th>Supplier</th>
                <th>Lines (received / ordered)</th>
                <th className="num">Value</th>
                <th>Status</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {pos.data?.map((po) => (
                <tr key={po.id}>
                  <td className="strong">
                    {po.number}
                    <div className="sku">{po.created_by}</div>
                  </td>
                  <td>
                    {po.supplier_name}
                    {po.expected_on && <div className="sub muted">expected {date(po.expected_on)}</div>}
                  </td>
                  <td>
                    {po.lines.map((l) => (
                      <div key={l.id}>
                        {l.item_name}: {l.qty_received} / {l.qty_ordered} {l.unit}
                      </div>
                    ))}
                  </td>
                  <td className="num">{rm(po.value_rm)}</td>
                  <td>
                    <span className={`pill po-${po.status}`}>{PO_LABEL[po.status]}</span>
                  </td>
                  <td>
                    <div className="decide">
                      {po.status === "draft" && (
                        <button className="primary" disabled={busy} onClick={() => post(`/purchase-orders/${po.id}/send`, {})}>
                          <Send size={14} /> Send
                        </button>
                      )}
                      {(po.status === "sent" || po.status === "partly_received") && (
                        <Link className="link" href={`/receiving?po=${po.id}`}>
                          <PackagePlus size={14} /> Receive
                        </Link>
                      )}
                      {(po.status === "draft" || po.status === "sent") && (
                        <button disabled={busy} onClick={() => post(`/purchase-orders/${po.id}/cancel`, {})}>
                          <X size={14} /> Cancel
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
