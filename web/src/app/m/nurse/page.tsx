"use client";

import { Send } from "lucide-react";
import { useState } from "react";
import { MobileFrame } from "@/components/MobileFrame";
import { StatusPill } from "@/components/StatusPill";
import { TransferPill } from "@/components/TransferBits";
import { FixedRole, ROLES } from "@/lib/role";
import type { Location, StockRow, Transfer } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

const WARD = "WARD-B"; // Aina's ward

export default function NursePhone() {
  return (
    <FixedRole role="nurse">
      <Nurse />
    </FixedRole>
  );
}

function Nurse() {
  const locations = useApi<Location[]>("/locations");
  const ward = locations.data?.find((l) => l.code === WARD);
  const store = locations.data?.find((l) => l.kind === "store");
  const stock = useApi<StockRow[]>(ward ? `/stock?location_id=${ward.id}` : null);
  const transfers = useApi<Transfer[]>("/transfers");
  const { post, busy, error, clearError } = useAction();
  const [itemId, setItemId] = useState("");
  const [qty, setQty] = useState("");
  const [sent, setSent] = useState<string | null>(null);

  const rows = (stock.data ?? []).filter((r) => r.par_qty !== null);
  const low = rows.filter((r) => r.status === "low" || r.status === "out");
  const coming = (transfers.data ?? []).filter((t) => t.to_code === WARD && !["received", "rejected", "cancelled"].includes(t.status));
  const recent = (transfers.data ?? []).filter((t) => t.to_code === WARD && ["received", "rejected"].includes(t.status)).slice(0, 4);
  const chosen = rows.find((r) => String(r.item_id) === itemId);

  const ask = async () => {
    if (!ward || !store) return;
    setSent(null);
    const t = await post<Transfer>("/transfers", {
      from_location_id: store.id, to_location_id: ward.id, item_id: Number(itemId), qty: Number(qty), reason: "Requested from Ward B phone",
    });
    if (t) {
      setSent(`Asked for ${t.qty} ${t.unit} of ${t.item_name} (${t.number}).`);
      setQty("");
    }
  };

  return (
    <MobileFrame title={ward?.name ?? "My ward"} subtitle={`Nurse · ${ROLES.nurse.person}`} back="/m">
      {low.length > 0 && (
        <section className="phone-section">
          <h2>Running low</h2>
          {low.map((r) => (
            <button key={r.item_id} className="task-card as-button" onClick={() => { setItemId(String(r.item_id)); setQty(String(Math.max((r.par_qty ?? 0) - r.qty, 1))); }}>
              <div>
                <strong>{r.item_name}</strong>
                <span>
                  {r.qty} left · min {r.min_qty}
                </span>
              </div>
              <StatusPill status={r.status} />
            </button>
          ))}
        </section>
      )}

      <section className="phone-section">
        <h2>Ask the store for stock</h2>
        <select className="phone-input" value={itemId} onChange={(e) => setItemId(e.target.value)}>
          <option value="">Choose item…</option>
          {rows.map((r) => (
            <option key={r.item_id} value={r.item_id}>
              {r.item_name} ({r.qty} on shelf)
            </option>
          ))}
        </select>
        <input className="phone-input" type="number" min={1} placeholder="How many" value={qty} onChange={(e) => setQty(e.target.value)} />
        {chosen?.par_qty != null && <p className="muted small">Par for this ward is {chosen.par_qty}.</p>}
        <button className="big primary" disabled={!itemId || !(Number(qty) > 0) || busy} onClick={ask}>
          <Send size={18} /> Send request
        </button>
        {error && (
          <div className="notice error" onClick={clearError}>
            {error}
          </div>
        )}
        {sent && <div className="notice ok">{sent}</div>}
      </section>

      <section className="phone-section">
        <h2>Coming to {ward?.name ?? "my ward"}</h2>
        {coming.length === 0 ? (
          <p className="muted">Nothing on the way.</p>
        ) : (
          coming.map((t) => (
            <div key={t.id} className="task-card">
              <div>
                <strong>
                  {t.qty} {t.unit} · {t.item_name}
                </strong>
                <span>{t.state_detail}</span>
                <TransferPill state={t.state} />
              </div>
            </div>
          ))
        )}
        {recent.map((t) => (
          <div key={t.id} className="task-card faded">
            <div>
              <strong>
                {t.qty} {t.unit} · {t.item_name}
              </strong>
              <TransferPill state={t.state} />
            </div>
          </div>
        ))}
      </section>
    </MobileFrame>
  );
}
