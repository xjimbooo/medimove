"use client";

import { PackagePlus, Plus, Printer, Trash2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Notice } from "@/components/Notice";
import { date, dateTime } from "@/lib/format";
import type { CatalogueItem, Location, PurchaseOrder, Receipt, Supplier } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

type Line = { key: number; item_id: string; lot_number: string; expires_on: string; qty: string; po_line_id?: number };

let nextKey = 1;
const blank = (): Line => ({ key: nextKey++, item_id: "", lot_number: "", expires_on: "", qty: "" });

export default function ReceivingPage() {
  // useSearchParams needs a Suspense boundary for static builds.
  return (
    <Suspense>
      <Receiving />
    </Suspense>
  );
}

function Receiving() {
  const params = useSearchParams();
  const suppliers = useApi<Supplier[]>("/suppliers");
  const locations = useApi<Location[]>("/locations");
  const items = useApi<CatalogueItem[]>("/items");
  const recent = useApi<Receipt[]>("/receipts?limit=10");
  const openPos = useApi<PurchaseOrder[]>("/purchase-orders");
  const { post, busy, error, clearError } = useAction();

  const [poId, setPoId] = useState(params.get("po") ?? "");
  const [supplierId, setSupplierId] = useState("");
  const [locationId, setLocationId] = useState("");
  const [reference, setReference] = useState("");
  const [lines, setLines] = useState<Line[]>([blank()]);
  const [done, setDone] = useState<Receipt | null>(null);
  const receivable = (openPos.data ?? []).filter((p) => p.status === "sent" || p.status === "partly_received");
  const po = receivable.find((p) => String(p.id) === poId);

  // Deliveries normally arrive at the central store.
  useEffect(() => {
    const store = locations.data?.find((l) => l.kind === "store");
    if (store && !locationId) setLocationId(String(store.id));
  }, [locations.data, locationId]);

  // Against a purchase order: its supplier, and a line for everything still to come.
  useEffect(() => {
    if (!po) return;
    setSupplierId(String(po.supplier_id));
    const left = po.lines.filter((l) => l.qty_ordered > l.qty_received);
    setLines(
      left.map((l) => ({
        key: nextKey++, item_id: String(l.item_id), lot_number: "", expires_on: "",
        qty: String(l.qty_ordered - l.qty_received), po_line_id: l.id,
      })),
    );
  }, [po?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const setLine = (key: number, patch: Partial<Line>) =>
    setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  const complete = supplierId && locationId && lines.every((l) => l.item_id && l.lot_number.trim() && l.expires_on && Number(l.qty) > 0);

  const submit = async () => {
    setDone(null);
    const receipt = await post<Receipt>("/receipts", {
      supplier_id: Number(supplierId),
      location_id: Number(locationId),
      reference: reference || null,
      po_id: po ? po.id : null,
      lines: lines.map((l) => ({
        item_id: Number(l.item_id),
        lot_number: l.lot_number.trim(),
        expires_on: l.expires_on,
        qty: Number(l.qty),
        po_line_id: l.po_line_id ?? null,
      })),
    });
    if (receipt) {
      setDone(receipt);
      setLines([blank()]);
      setReference("");
      setPoId("");
      recent.reload();
    }
  };

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Receive a delivery</h2>
            <p className="muted">Enter each lot from the boxes with its expiry date. Stock goes in through the ledger.</p>
          </div>
        </div>

        <div className="form-grid four">
          <label>
            Against purchase order <span className="muted small">(optional)</span>
            <select value={poId} onChange={(e) => { setPoId(e.target.value); if (!e.target.value) setLines([blank()]); }}>
              <option value="">No order</option>
              {receivable.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.number} · {p.supplier_name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Supplier
            <select value={supplierId} disabled={!!po} onChange={(e) => setSupplierId(e.target.value)}>
              <option value="">Choose…</option>
              {suppliers.data?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Received at
            <select value={locationId} onChange={(e) => setLocationId(e.target.value)}>
              {locations.data?.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Delivery note no. <span className="muted small">(optional)</span>
            <input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="e.g. DN-7781" />
          </label>
        </div>

        <div className="table-wrap">
          <table className="stock lines">
            <thead>
              <tr>
                <th>Item</th>
                <th>Lot number</th>
                <th>Expiry date</th>
                <th>Quantity</th>
                <th aria-label="Remove" />
              </tr>
            </thead>
            <tbody>
              {lines.map((l) => {
                const item = items.data?.find((i) => String(i.id) === l.item_id);
                return (
                  <tr key={l.key}>
                    <td>
                      <select value={l.item_id} onChange={(e) => setLine(l.key, { item_id: e.target.value })}>
                        <option value="">Choose item…</option>
                        {items.data?.map((i) => (
                          <option key={i.id} value={i.id}>
                            {i.name} ({i.sku})
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <input value={l.lot_number} onChange={(e) => setLine(l.key, { lot_number: e.target.value })} placeholder="from the box label" />
                    </td>
                    <td>
                      <input type="date" value={l.expires_on} onChange={(e) => setLine(l.key, { expires_on: e.target.value })} />
                    </td>
                    <td>
                      <span className="qty-input">
                        <input type="number" min={1} value={l.qty} onChange={(e) => setLine(l.key, { qty: e.target.value })} />
                        <span className="muted small">{item?.unit ?? ""}</span>
                      </span>
                    </td>
                    <td>
                      {lines.length > 1 && (
                        <button className="icon-btn" aria-label="Remove line" onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}>
                          <Trash2 size={16} />
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="actions">
          <button onClick={() => setLines((ls) => [...ls, blank()])}>
            <Plus size={16} /> Add line
          </button>
          <button className="primary" disabled={!complete || busy} onClick={submit}>
            <PackagePlus size={16} /> {busy ? "Saving…" : "Receive delivery"}
          </button>
        </div>

        {error && (
          <Notice kind="error" onClose={clearError}>
            {error}
          </Notice>
        )}
        {done && (
          <Notice kind="ok" onClose={() => setDone(null)}>
            <strong>{done.number}</strong> received: {done.lines.length} line(s) into {done.location}.{" "}
            <Link className="link" href={`/labels?receipt=${done.id}`}>
              <Printer size={14} /> Print QR labels
            </Link>
          </Notice>
        )}
        {done?.warnings?.map((w, i) => (
          // Two lines of the same lot give the same warning text: key by position too.
          <Notice key={`${i}-${w}`} kind="warn">
            {w}
          </Notice>
        ))}
      </section>

      <section className="panel">
        <h2>Recent deliveries</h2>
        <div className="table-wrap">
          <table className="stock">
            <thead>
              <tr>
                <th>GRN</th>
                <th>When</th>
                <th>Supplier</th>
                <th>Into</th>
                <th>Lines</th>
                <th>By</th>
                <th aria-label="Labels" />
              </tr>
            </thead>
            <tbody>
              {recent.data?.length === 0 && (
                <tr>
                  <td colSpan={7} className="empty">
                    No deliveries received yet.
                  </td>
                </tr>
              )}
              {recent.data?.map((r) => (
                <tr key={r.id}>
                  <td className="strong">
                    {r.number}
                    {r.reference && <div className="sku">{r.reference}</div>}
                  </td>
                  <td>{dateTime(r.received_at)}</td>
                  <td>{r.supplier}</td>
                  <td>{r.location}</td>
                  <td>
                    {r.lines.map((l) => (
                      <div key={l.batch_id}>
                        {l.qty} × {l.item_name} <span className="sku">lot {l.lot_number}, exp. {date(l.expires_on)}</span>
                      </div>
                    ))}
                  </td>
                  <td>{r.received_by}</td>
                  <td>
                    <Link className="link" href={`/labels?receipt=${r.id}`}>
                      <Printer size={14} /> Labels
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
