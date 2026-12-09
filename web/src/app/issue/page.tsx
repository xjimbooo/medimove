"use client";

import { Send } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Notice } from "@/components/Notice";
import { StatusPill } from "@/components/StatusPill";
import { date } from "@/lib/format";
import type { CatalogueItem, ItemDetail, Location, MovementBrief, StockRow } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

export default function IssuePage() {
  const locations = useApi<Location[]>("/locations");
  const items = useApi<CatalogueItem[]>("/items");
  const { post, busy, error, clearError } = useAction();

  const store = locations.data?.find((l) => l.kind === "store");
  const [toId, setToId] = useState("");
  const [itemId, setItemId] = useState("");
  const [qty, setQty] = useState("");
  const [done, setDone] = useState<string | null>(null);

  const detail = useApi<ItemDetail>(itemId ? `/items/${itemId}` : null);
  const wardStock = useApi<StockRow[]>(toId ? `/stock?location_id=${toId}` : null);

  const storeRow = detail.data?.locations.find((l) => l.location_kind === "store");
  const destRow = detail.data?.locations.find((l) => String(l.location_id) === toId);
  const suggested = destRow?.par_qty != null ? Math.max(destRow.par_qty - destRow.qty, 0) : null;

  // Prefill the top-up to par when a ward and item are chosen.
  useEffect(() => {
    if (suggested !== null) setQty(suggested > 0 ? String(suggested) : "");
  }, [suggested, toId, itemId]);

  // Which store lots this issue will take: earliest expiry first, never expired.
  const preview = useMemo(() => {
    const want = Number(qty);
    if (!storeRow || !(want > 0)) return [];
    let left = want;
    const out: { lot: string; expires: string; take: number }[] = [];
    for (const b of storeRow.batches.filter((x) => x.days_to_expiry >= 0)) {
      if (left <= 0) break;
      const take = Math.min(b.qty, left);
      out.push({ lot: b.lot_number, expires: b.expires_on, take });
      left -= take;
    }
    return out;
  }, [storeRow, qty]);

  const belowPar = (wardStock.data ?? []).filter((r) => r.par_qty !== null && r.qty < r.par_qty);
  const unit = detail.data?.unit ?? "";

  const submit = async () => {
    if (!store) return;
    setDone(null);
    const res = await post<{ movements: MovementBrief[] }>("/issues", {
      from_location_id: store.id,
      to_location_id: Number(toId),
      item_id: Number(itemId),
      qty: Number(qty),
    });
    if (res) {
      const name = detail.data?.name;
      const ward = locations.data?.find((l) => String(l.id) === toId)?.name;
      setDone(`Issued ${qty} ${unit} of ${name} to ${ward} (${res.movements.length} lot${res.movements.length > 1 ? "s" : ""}).`);
      detail.reload();
      wardStock.reload();
    }
  };

  return (
    <div className="row two">
      <section className="panel">
        <h2>Issue from {store?.name ?? "the store"}</h2>
        <p className="muted">Send stock to a ward. MediMove picks the lots that expire first and never sends expired stock.</p>

        <div className="form-grid one">
          <label>
            To
            <select value={toId} onChange={(e) => setToId(e.target.value)}>
              <option value="">Choose a ward or unit…</option>
              {locations.data
                ?.filter((l) => l.kind !== "store")
                .map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
            </select>
          </label>
          <label>
            Item
            <select value={itemId} onChange={(e) => setItemId(e.target.value)}>
              <option value="">Choose item…</option>
              {items.data?.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name} ({i.sku})
                </option>
              ))}
            </select>
          </label>
          <label>
            Quantity
            <span className="qty-input">
              <input type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} />
              <span className="muted small">{unit}</span>
            </span>
          </label>
        </div>

        {detail.data && (
          <dl className="facts-list">
            <dt>Usable in store</dt>
            <dd>
              {storeRow?.qty ?? 0} {unit}
            </dd>
            {destRow && (
              <>
                <dt>On the ward now</dt>
                <dd>
                  {destRow.qty} {unit}
                  {destRow.par_qty !== null && ` (min ${destRow.min_qty}, par ${destRow.par_qty})`}
                </dd>
              </>
            )}
            {suggested !== null && (
              <>
                <dt>To reach par</dt>
                <dd>{suggested > 0 ? `${suggested} ${unit}` : "Already at par"}</dd>
              </>
            )}
          </dl>
        )}

        {preview.length > 0 && (
          <div className="preview">
            <div className="ruled-out-title">Will take (earliest expiry first)</div>
            {preview.map((p) => (
              <div key={p.lot}>
                {p.take} {unit} from lot {p.lot} <span className="muted">(exp. {date(p.expires)})</span>
              </div>
            ))}
          </div>
        )}

        <div className="actions">
          <button className="primary" disabled={!toId || !itemId || !(Number(qty) > 0) || busy} onClick={submit}>
            <Send size={16} /> {busy ? "Issuing…" : "Issue stock"}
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
        <h2>Below par on this ward</h2>
        {!toId ? (
          <p className="muted">Choose a ward to see what it needs.</p>
        ) : belowPar.length === 0 ? (
          <p className="muted">Everything is at or above par.</p>
        ) : (
          <ul className="attention">
            {belowPar
              .sort((a, b) => a.qty / (a.par_qty ?? 1) - b.qty / (b.par_qty ?? 1))
              .map((r) => (
                <li key={r.item_id}>
                  <div>
                    <button className="link-btn" onClick={() => setItemId(String(r.item_id))}>
                      {r.item_name}
                    </button>
                    <div className="where">
                      {r.qty} of par {r.par_qty} · needs {Math.max((r.par_qty ?? 0) - r.qty, 0)} {r.unit}
                    </div>
                  </div>
                  <StatusPill status={r.status} />
                </li>
              ))}
          </ul>
        )}
      </section>
    </div>
  );
}
