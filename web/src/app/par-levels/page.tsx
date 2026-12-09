"use client";

import { Save } from "lucide-react";
import { useEffect, useState } from "react";
import { Notice } from "@/components/Notice";
import type { Location, ParLevelRow } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

type Edit = { min: string; par: string; max: string };

export default function ParLevelsPage() {
  const locations = useApi<Location[]>("/locations");
  const [locationId, setLocationId] = useState("");
  const levels = useApi<ParLevelRow[]>(locationId ? `/par-levels?location_id=${locationId}` : null);
  const { put, busy, error, clearError } = useAction();
  const [edits, setEdits] = useState<Record<number, Edit>>({});
  const [done, setDone] = useState<string | null>(null);

  useEffect(() => {
    const ward = locations.data?.find((l) => l.kind === "ward");
    if (ward && !locationId) setLocationId(String(ward.id));
  }, [locations.data, locationId]);

  const value = (p: ParLevelRow): Edit => edits[p.id] ?? { min: String(p.min_qty), par: String(p.par_qty), max: String(p.max_qty) };
  const changed = (p: ParLevelRow) => {
    const e = value(p);
    return Number(e.min) !== p.min_qty || Number(e.par) !== p.par_qty || Number(e.max) !== p.max_qty;
  };

  const save = async (p: ParLevelRow) => {
    setDone(null);
    const e = value(p);
    const res = await put(`/par-levels/${p.id}`, { min_qty: Number(e.min), par_qty: Number(e.par), max_qty: Number(e.max) });
    if (res) {
      setDone(`${p.item_name} at ${p.location_name}: min ${e.min}, par ${e.par}, max ${e.max}.`);
      setEdits((x) => {
        const next = { ...x };
        delete next[p.id];
        return next;
      });
    }
  };

  const set = (p: ParLevelRow, field: keyof Edit, v: string) => setEdits((x) => ({ ...x, [p.id]: { ...value(p), [field]: v } }));

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Par levels</h2>
          <p className="muted">
            Min: below this the ward needs stock urgently. Par: what a top-up fills back to. Max: more than this is
            overstock. Use per day is from the ward&apos;s history.
          </p>
        </div>
        <label className="select">
          <select value={locationId} onChange={(e) => { setLocationId(e.target.value); setEdits({}); }}>
            {locations.data?.filter((l) => l.kind !== "store").map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <Notice kind="error" onClose={clearError}>{error}</Notice>}
      {done && <Notice kind="ok" onClose={() => setDone(null)}>{done}</Notice>}
      <div className="table-wrap">
        <table className="stock">
          <thead>
            <tr>
              <th>Item</th>
              <th className="num">Use / day</th>
              <th>Min</th>
              <th>Par</th>
              <th>Max</th>
              <th aria-label="Save" />
            </tr>
          </thead>
          <tbody>
            {levels.data?.map((p) => {
              const e = value(p);
              return (
                <tr key={p.id}>
                  <td>
                    <span className="strong">{p.item_name}</span>
                    <div className="sku">
                      {p.sku} · {p.unit}
                    </div>
                  </td>
                  <td className="num">{p.typical_daily_use}</td>
                  {(["min", "par", "max"] as const).map((f) => (
                    <td key={f}>
                      <span className="qty-input">
                        <input type="number" min={0} value={e[f]} onChange={(ev) => set(p, f, ev.target.value)} />
                      </span>
                    </td>
                  ))}
                  <td>
                    {changed(p) && (
                      <button className="primary" disabled={busy} onClick={() => save(p)}>
                        <Save size={14} /> Save
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
