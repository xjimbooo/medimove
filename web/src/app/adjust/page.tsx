"use client";

import { Trash2, Wrench } from "lucide-react";
import { useState } from "react";
import { Notice } from "@/components/Notice";
import { date, expiryText, rm } from "@/lib/format";
import type { CatalogueItem, ItemDetail, Location, MovementBrief, StockRow } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

type Mode = "found" | "missing" | "dispose";

const MODES: { id: Mode; label: string; hint: string; reasons: string[] }[] = [
  { id: "missing", label: "Missing or damaged (−)", hint: "Takes stock off the balance.", reasons: ["Damaged packaging", "Not found on shelf", "Contaminated"] },
  { id: "found", label: "Found (+)", hint: "Adds stock that was on the shelf but not on record.", reasons: ["Found on shelf", "Returned unused", "Recording error"] },
  { id: "dispose", label: "Dispose of", hint: "Throws stock away (expired or unsafe). Leave quantity empty for the whole lot.", reasons: ["Expired", "Damaged, unsafe to use", "Recalled by supplier"] },
];

export default function AdjustPage() {
  const locations = useApi<Location[]>("/locations");
  const items = useApi<CatalogueItem[]>("/items");
  const expired = useApi<StockRow[]>("/stock?status=expired");
  const { post, busy, error, clearError } = useAction();

  const [locationId, setLocationId] = useState("");
  const [itemId, setItemId] = useState("");
  const [batchId, setBatchId] = useState("");
  const [mode, setMode] = useState<Mode>("missing");
  const [qty, setQty] = useState("");
  const [reason, setReason] = useState("");
  const [done, setDone] = useState<string | null>(null);

  const detail = useApi<ItemDetail>(itemId ? `/items/${itemId}` : null);
  const here = detail.data?.locations.find((l) => String(l.location_id) === locationId);
  const batches = here?.batches ?? [];
  const m = MODES.find((x) => x.id === mode)!;

  const after = () => {
    detail.reload();
    expired.reload();
  };

  const submit = async () => {
    setDone(null);
    const n = Number(qty);
    const res =
      mode === "dispose"
        ? await post<{ movements: MovementBrief[] }>("/disposals", {
            location_id: Number(locationId), batch_id: Number(batchId), qty: n > 0 ? n : null, reason,
          })
        : await post<{ movements: MovementBrief[] }>("/adjustments", {
            location_id: Number(locationId), batch_id: Number(batchId), delta: mode === "found" ? n : -n, reason,
          });
    if (res) {
      setDone(`${mode === "dispose" ? "Disposed of" : mode === "found" ? "Added" : "Removed"} ${res.movements[0].qty} ${detail.data?.unit} (${reason}).`);
      setQty("");
      setReason("");
      after();
    }
  };

  const disposeExpired = async (r: StockRow) => {
    setDone(null);
    let count = 0;
    for (const b of r.batches.filter((x) => x.days_to_expiry < 0)) {
      const res = await post<{ movements: MovementBrief[] }>("/disposals", {
        location_id: r.location_id, batch_id: b.batch_id, qty: null, reason: "Expired",
      });
      if (!res) return;
      count += res.movements[0].qty;
    }
    setDone(`Disposed of ${count} expired ${r.unit} of ${r.item_name} at ${r.location_name}.`);
    after();
  };

  const ready = locationId && batchId && reason.trim().length >= 3 && (mode === "dispose" || Number(qty) > 0);

  return (
    <div className="row two">
      <section className="panel">
        <h2>Adjust or dispose</h2>
        <p className="muted">Every correction is a ledger movement with your name and a reason.</p>

        <div className="form-grid one">
          <label>
            Location
            <select value={locationId} onChange={(e) => { setLocationId(e.target.value); setBatchId(""); }}>
              <option value="">Choose…</option>
              {locations.data?.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Item
            <select value={itemId} onChange={(e) => { setItemId(e.target.value); setBatchId(""); }}>
              <option value="">Choose item…</option>
              {items.data?.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name} ({i.sku})
                </option>
              ))}
            </select>
          </label>
          <label>
            Lot
            <select value={batchId} onChange={(e) => setBatchId(e.target.value)} disabled={!locationId || !itemId}>
              <option value="">{batches.length ? "Choose lot…" : "No stock of this item here"}</option>
              {batches.map((b) => (
                <option key={b.batch_id} value={b.batch_id}>
                  {b.lot_number}: {b.qty} on record, exp. {date(b.expires_on)} ({expiryText(b.days_to_expiry)})
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="mode-picker" role="radiogroup">
          {MODES.map((x) => (
            <button key={x.id} role="radio" aria-checked={mode === x.id} className={mode === x.id ? "chosen" : undefined} onClick={() => setMode(x.id)}>
              {x.label}
            </button>
          ))}
        </div>
        <p className="muted small">{m.hint}</p>

        <div className="form-grid one">
          <label>
            Quantity {mode === "dispose" && <span className="muted small">(empty = whole lot)</span>}
            <input type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} />
          </label>
          <label>
            Reason
            <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why the record changes" />
          </label>
        </div>
        <div className="chips">
          {m.reasons.map((r) => (
            <button key={r} className="chip" onClick={() => setReason(r)}>
              {r}
            </button>
          ))}
        </div>

        <div className="actions">
          <button className="primary" disabled={!ready || busy} onClick={submit}>
            <Wrench size={16} /> {busy ? "Saving…" : "Save"}
          </button>
        </div>
        {error && (
          <Notice kind="error" onClose={clearError}>
            {error}
          </Notice>
        )}
        {done && (
          <Notice kind="ok" onClose={() => setDone(null)}>
            {done}
          </Notice>
        )}
      </section>

      <section className="panel">
        <h2>Expired stock on shelves</h2>
        <p className="muted">Expired lots are never issued or used. Dispose of them so the shelf matches the record.</p>
        {expired.data?.length === 0 ? (
          <p className="muted">No expired stock on any shelf.</p>
        ) : (
          <ul className="attention">
            {expired.data?.map((r) => (
              <li key={`${r.location_id}-${r.item_id}`}>
                <div>
                  <span className="strong">{r.item_name}</span>
                  <div className="where">
                    {r.location_name} · {r.expired_qty} {r.unit} expired ·{" "}
                    {rm(r.expired_qty * (items.data?.find((i) => i.id === r.item_id)?.unit_cost ?? 0))}
                  </div>
                </div>
                <button disabled={busy} onClick={() => disposeExpired(r)}>
                  <Trash2 size={14} /> Dispose
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
