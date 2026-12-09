import { minutesBetween, time } from "@/lib/format";
import type { Transfer, Ward } from "@/lib/types";

const ROOM_W = 120;
const ROOM_H = 64;
// Corridor runs along y = 200; the lift sits where Ward B/C's branch meets it.
const CORRIDOR_Y = 200;
const LIFT = { x: 540, y: CORRIDOR_Y };

type Props = { wards: Ward[]; transfers: Transfer[]; now: string };

export function FloorMap({ wards, transfers, now }: Props) {
  const byId = Object.fromEntries(wards.map((w) => [w.id, w]));
  const moving = transfers.find((t) => t.status === "in_transit");

  return (
    <section className="card">
      <h2>Live map</h2>
      <svg viewBox="0 0 640 400" className="map" role="img" aria-label="Floor map of the store and wards">
        {/* corridors */}
        <line x1={80} y1={CORRIDOR_Y} x2={560} y2={CORRIDOR_Y} className="corridor" />
        {wards.map((w) => (
          <line key={`c-${w.id}`} x1={w.map_x} y1={w.map_y} x2={w.map_x} y2={CORRIDOR_Y} className="corridor" />
        ))}
        <g>
          <rect x={LIFT.x - 18} y={LIFT.y - 14} width={36} height={28} rx={4} className="lift" />
          <text x={LIFT.x} y={LIFT.y + 4} textAnchor="middle" className="lift-label">
            Lift
          </text>
        </g>

        {wards.map((w) => (
          <g key={w.id}>
            <rect
              x={w.map_x - ROOM_W / 2}
              y={w.map_y - ROOM_H / 2}
              width={ROOM_W}
              height={ROOM_H}
              rx={8}
              className={`room ${w.health}`}
            />
            <text x={w.map_x} y={w.map_y - 6} textAnchor="middle" className="room-name">
              {w.name}
            </text>
            <text x={w.map_x} y={w.map_y + 16} textAnchor="middle" className="room-stock">
              {w.stock} sets
            </text>
          </g>
        ))}

        {moving && byId[moving.from_id] && byId[moving.to_id] && (
          <Runner t={moving} from={byId[moving.from_id]} to={byId[moving.to_id]} now={now} />
        )}
      </svg>
      <div className="legend">
        <span className="dot ok" /> Covered <span className="dot warn" /> Expiry risk <span className="dot critical" /> Will
        run short <span className="dot runner" /> Runner
      </div>
    </section>
  );
}

/** Where the runner is drawn: along from → corridor → to, by elapsed time; at the lift when last seen there. */
function Runner({ t, from, to, now }: { t: Transfer; from: Ward; to: Ward; now: string }) {
  const path = [
    { x: from.map_x, y: from.map_y },
    { x: from.map_x, y: CORRIDOR_Y },
    { x: to.map_x, y: CORRIDOR_Y },
    { x: to.map_x, y: to.map_y },
  ];
  let p: { x: number; y: number };
  if (t.state === "last_seen" && t.last_seen_zone?.toLowerCase().includes("lift")) {
    p = LIFT;
  } else {
    const elapsed = t.scanned_out_at ? minutesBetween(t.scanned_out_at, now) : 0;
    p = pointAlong(path, Math.min(0.9, elapsed / 5));
  }
  const label = t.state === "last_seen" ? `Last seen ${time(t.last_seen_at)}` : t.state_label;
  return (
    <g className={`runner ${t.state}`}>
      <circle cx={p.x} cy={p.y} r={16} className="runner-ring" />
      <circle cx={p.x} cy={p.y} r={8} className="runner-dot" />
      {/* Label on whichever side has room inside the 640-wide map. */}
      <text
        x={p.x > 400 ? p.x - 24 : p.x + 24}
        y={p.y + 4}
        textAnchor={p.x > 400 ? "end" : "start"}
        className="runner-label"
      >
        {t.qty} sets · {label}
      </text>
    </g>
  );
}

function pointAlong(points: { x: number; y: number }[], f: number) {
  const segs = points.slice(1).map((b, i) => {
    const a = points[i];
    return { a, b, len: Math.hypot(b.x - a.x, b.y - a.y) };
  });
  let d = f * segs.reduce((s, x) => s + x.len, 0);
  for (const s of segs) {
    if (d <= s.len) {
      const k = s.len === 0 ? 0 : d / s.len;
      return { x: s.a.x + (s.b.x - s.a.x) * k, y: s.a.y + (s.b.y - s.a.y) * k };
    }
    d -= s.len;
  }
  return points[points.length - 1];
}
