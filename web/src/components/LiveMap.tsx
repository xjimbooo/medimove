"use client";

import type { Insights, Location, StockRow, Transfer } from "@/lib/types";
import { useApi } from "@/lib/useApi";

type Health = "short" | "out" | "warn" | "ok" | "store";

const W = 120;
const H = 56;
const CORRIDOR_Y = 220;

/**
 * Floor map: every location coloured by its worst problem, and runners on their way.
 * A run that has gone quiet is drawn grey at its last known place ("last seen"), never as lost.
 */
export function LiveMap() {
  const locations = useApi<Location[]>("/locations");
  const stock = useApi<StockRow[]>("/stock");
  const insights = useApi<Insights>("/insights");
  const transfers = useApi<Transfer[]>("/transfers");
  if (!locations.data) return <p className="muted">Loading map…</p>;

  const health = (loc: Location): Health => {
    if (loc.kind === "store") return "store";
    const rows = (stock.data ?? []).filter((r) => r.location_id === loc.id);
    if (rows.some((r) => r.status === "out")) return "out";
    if ((insights.data?.rows ?? []).some((r) => r.location_id === loc.id && r.shortfall > 0)) return "short";
    if (rows.some((r) => ["low", "expired", "expiring"].includes(r.status))) return "warn";
    return "ok";
  };

  const byId = Object.fromEntries(locations.data.map((l) => [l.id, l]));
  const moving = (transfers.data ?? []).filter((t) => t.status === "in_transit");

  return (
    <div className="live-map">
      <svg viewBox="0 0 720 440" role="img" aria-label="Floor map of the hospital's stock locations">
        <line x1={60} y1={CORRIDOR_Y} x2={680} y2={CORRIDOR_Y} className="corridor" />
        {locations.data.map((l) => (
          <line key={`c-${l.id}`} x1={l.map_x} y1={l.map_y} x2={l.map_x} y2={CORRIDOR_Y} className="corridor" />
        ))}
        {locations.data.map((l) => {
          const h = health(l);
          return (
            <g key={l.id}>
              <rect x={l.map_x - W / 2} y={l.map_y - H / 2} width={W} height={H} rx={10} className={`room ${h}`} />
              <text x={l.map_x} y={l.map_y - 4} textAnchor="middle" className="room-name">
                {l.name.replace(/ \(.*\)/, "")}
              </text>
              <text x={l.map_x} y={l.map_y + 14} textAnchor="middle" className="room-note">
                {{ out: "Out of stock", short: "Will run short", warn: "Check stock", ok: "Covered", store: "Central store" }[h]}
              </text>
            </g>
          );
        })}
        {moving.map((t, i) => {
          const a = byId[t.from_id];
          const b = byId[t.to_id];
          if (!a || !b) return null;
          // Halfway along the corridor between the two; quiet runs stay where they were last seen.
          const x = (a.map_x + b.map_x) / 2 + i * 14;
          const y = CORRIDOR_Y;
          return (
            <g key={t.id} className={`runner ${t.state}`}>
              <circle cx={x} cy={y} r={15} className="runner-ring" />
              <circle cx={x} cy={y} r={7} className="runner-dot" />
              <text x={x} y={y - 22} textAnchor="middle" className="runner-label">
                {t.number} · {t.state === "last_seen" ? `last seen ${t.last_seen_zone}` : t.state === "delayed" ? "delayed" : `${t.qty} ${t.unit}`}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="legend">
        <span className="dot ok" /> Covered <span className="dot warn" /> Check stock <span className="dot short" /> Will run short
        <span className="dot out" /> Out <span className="dot runner" /> Runner
      </div>
    </div>
  );
}
