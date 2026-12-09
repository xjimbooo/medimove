"use client";

import { Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Notice } from "@/components/Notice";
import { StatusPill } from "@/components/StatusPill";
import { useRole } from "@/lib/role";
import type { Location, MovementBrief, StockRow } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

export default function UsePage() {
  const { role } = useRole();
  const locations = useApi<Location[]>("/locations");
  const [locationId, setLocationId] = useState("");
  const [q, setQ] = useState("");
  const [amounts, setAmounts] = useState<Record<number, string>>({});
  const [done, setDone] = useState<string | null>(null);
  const { post, busy, error, clearError } = useAction();
  const stock = useApi<StockRow[]>(locationId ? `/stock?location_id=${locationId}` : null);

  // Nurse Aina works on Ward B; everyone else picks.
  useEffect(() => {
    if (locationId || !locations.data) return;
    const ward = locations.data.find((l) => l.code === (role === "nurse" ? "WARD-B" : "")) ?? locations.data.find((l) => l.kind === "ward");
    if (ward) setLocationId(String(ward.id));
  }, [locations.data, locationId, role]);

  const needle = q.trim().toLowerCase();
  const rows = (stock.data ?? []).filter(
    (r) => r.par_qty !== null && (!needle || `${r.item_name} ${r.sku}`.toLowerCase().includes(needle)),
  );

  const record = async (r: StockRow) => {
    const qty = Number(amounts[r.item_id] ?? "1");
    setDone(null);
    const res = await post<{ movements: MovementBrief[] }>("/usage", { location_id: r.location_id, item_id: r.item_id, qty });
    if (res) {
      setDone(`Recorded ${qty} ${r.unit} of ${r.item_name} used at ${r.location_name}.`);
      setAmounts((a) => ({ ...a, [r.item_id]: "1" }));
      stock.reload();
    }
  };

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Record use</h2>
          <p className="muted">What was used on patients. MediMove takes it from the lot that expires first.</p>
        </div>
        <div className="panel-tools">
          <label className="search small">
            <Search size={16} />
            <input placeholder="Search item" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
          <label className="select">
            <select value={locationId} onChange={(e) => setLocationId(e.target.value)}>
              {locations.data
                ?.filter((l) => l.kind !== "store")
                .map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
            </select>
          </label>
        </div>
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

      <div className="table-wrap">
        <table className="stock">
          <thead>
            <tr>
              <th>Item</th>
              <th className="num">On the shelf</th>
              <th>Status</th>
              <th>Used</th>
              <th aria-label="Record" />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.item_id}>
                <td>
                  <span className="strong">{r.item_name}</span>
                  <div className="sku">{r.sku}</div>
                </td>
                <td className="num strong">
                  {r.qty} {r.unit}
                </td>
                <td>
                  <StatusPill status={r.status} />
                </td>
                <td>
                  <span className="qty-input">
                    <input
                      type="number"
                      min={1}
                      value={amounts[r.item_id] ?? "1"}
                      onChange={(e) => setAmounts((a) => ({ ...a, [r.item_id]: e.target.value }))}
                    />
                    <span className="muted small">{r.unit}</span>
                  </span>
                </td>
                <td>
                  <button disabled={busy || r.qty === 0} onClick={() => record(r)}>
                    Record
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
