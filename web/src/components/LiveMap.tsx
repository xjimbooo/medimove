"use client";

import { ArrowRight, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { StatusPill } from "@/components/StatusPill";
import type { DemoState, Insights, Location, StockRow, Transfer } from "@/lib/types";
import { useApi } from "@/lib/useApi";

type Health = "short" | "out" | "warn" | "ok" | "store";
type Point = [number, number];
type Selected = { kind: "room"; id: number } | { kind: "run"; id: number } | null;

const W = 136;
const H = 60;
const CORRIDOR_Y = 220;
/** How long a delivered run stays on the map: it walks into the room, then fades. */
const ARRIVAL_MS = 7000;
const OPEN = ["requested", "proposed", "approved", "in_transit"];
const NOTE: Record<Health, string> = {
  out: "Out of stock",
  short: "Will run short",
  warn: "Check stock",
  ok: "Covered",
  store: "Central store",
};
const SHORT_NAME: Record<string, string> = {
  "Intensive Care Unit": "ICU",
  "Emergency Department": "Emergency",
  "Operating Theatre": "Theatre",
};

function shortName(l: Location) {
  return SHORT_NAME[l.name] ?? l.name.replace(/ \(.*\)/, "");
}

/** The edge of a room's box on the corridor side, where a runner leaves or arrives. */
function door(l: Location): Point {
  if (l.map_y === CORRIDOR_Y) return [l.map_x, l.map_y];
  return [l.map_x, l.map_y + (l.map_y < CORRIDOR_Y ? H / 2 : -H / 2)];
}

/** The way a runner walks: out of the room to the corridor, along it, into the other room. */
function route(a: Location, b: Location): Point[] {
  const pts: Point[] = [
    door(a),
    [a.map_x, CORRIDOR_Y],
    [b.map_x, CORRIDOR_Y],
    door(b),
  ];
  return pts.filter((p, i) => i === 0 || p[0] !== pts[i - 1][0] || p[1] !== pts[i - 1][1]);
}

// ---------------------------------------------------------------- rounded routes
// Routes are drawn like a circuit: straight runs joined by quarter-circle corners. The same geometry
// gives the SVG path and the runner's position, so the dot follows the curve exactly.

const CORNER = 14;
type Piece =
  | { kind: "line"; a: Point; b: Point; len: number }
  | { kind: "arc"; c: Point; s: Point; e: Point; len: number; to: Point; sweep: 0 | 1 };
type Geom = { d: string; pieces: Piece[]; len: number };

const sub = (p: Point, q: Point): Point => [p[0] - q[0], p[1] - q[1]];
const unit = (v: Point): Point => {
  const l = Math.hypot(v[0], v[1]) || 1;
  return [v[0] / l, v[1] / l];
};

function rounded(raw: Point[], r = CORNER): Geom {
  // Drop repeated points and points in the middle of a straight run.
  const pts: Point[] = [];
  for (const p of raw) {
    const last = pts[pts.length - 1];
    if (last && last[0] === p[0] && last[1] === p[1]) continue;
    if (pts.length >= 2) {
      const u = unit(sub(last, pts[pts.length - 2]));
      const v = unit(sub(p, last));
      if (Math.abs(u[0] - v[0]) < 1e-6 && Math.abs(u[1] - v[1]) < 1e-6) pts.pop();
    }
    pts.push(p);
  }
  const pieces: Piece[] = [];
  let cur = pts[0];
  let d = `M${cur[0]},${cur[1]}`;
  for (let i = 1; i < pts.length; i++) {
    const p = pts[i];
    const next = pts[i + 1];
    const u = unit(sub(p, pts[i - 1]));
    const v = next ? unit(sub(next, p)) : null;
    const perpendicular = v && Math.abs(u[0] * v[0] + u[1] * v[1]) < 1e-6;
    const room = v ? Math.min(r, Math.hypot(...sub(p, cur)) , Math.hypot(...sub(next!, p)) / 2) : 0;
    if (v && perpendicular && room > 1) {
      const start: Point = [p[0] - u[0] * room, p[1] - u[1] * room];
      const end: Point = [p[0] + v[0] * room, p[1] + v[1] * room];
      const c: Point = [start[0] + v[0] * room, start[1] + v[1] * room];
      pieces.push({ kind: "line", a: cur, b: start, len: Math.hypot(...sub(start, cur)) });
      const sweep = u[0] * v[1] - u[1] * v[0] > 0 ? 1 : 0;
      pieces.push({ kind: "arc", c, s: sub(start, c), e: sub(end, c), len: (Math.PI * room) / 2, to: end, sweep });
      d += ` L${start[0]},${start[1]} A${room},${room} 0 0 ${sweep} ${end[0]},${end[1]}`;
      cur = end;
    } else {
      pieces.push({ kind: "line", a: cur, b: p, len: Math.hypot(...sub(p, cur)) });
      d += ` L${p[0]},${p[1]}`;
      cur = p;
    }
  }
  return { d, pieces, len: pieces.reduce((t, x) => t + x.len, 0) };
}

function pointOn(g: Geom, t: number): Point {
  let d = Math.max(0, Math.min(1, t)) * g.len;
  for (const piece of g.pieces) {
    if (d <= piece.len || piece === g.pieces[g.pieces.length - 1]) {
      const f = piece.len ? Math.min(1, d / piece.len) : 0;
      if (piece.kind === "line") return [piece.a[0] + (piece.b[0] - piece.a[0]) * f, piece.a[1] + (piece.b[1] - piece.a[1]) * f];
      const th = (f * Math.PI) / 2;
      return [
        piece.c[0] + piece.s[0] * Math.cos(th) + piece.e[0] * Math.sin(th),
        piece.c[1] + piece.s[1] * Math.cos(th) + piece.e[1] * Math.sin(th),
      ];
    }
    d -= piece.len;
  }
  return [0, 0];
}

/** A room's link to the main line: down (or up) to it, then a rounded split along it. */
function link(l: Location, minX: number, maxX: number): string[] {
  const [x, y] = door(l);
  const dir = y < CORRIDOR_Y ? 1 : -1;
  const r = CORNER;
  const stem = `M${x},${y} L${x},${CORRIDOR_Y - dir * r}`;
  const sides: string[] = [];
  if (x > minX) sides.push(`${stem} A${r},${r} 0 0 ${dir > 0 ? 1 : 0} ${x - r},${CORRIDOR_Y}`);
  if (x < maxX) sides.push(`${stem} A${r},${r} 0 0 ${dir > 0 ? 0 : 1} ${x + r},${CORRIDOR_Y}`);
  return sides;
}

/** How far along the run is, by the demo clock. A quiet run stays where it was last heard from. */
function progress(t: Transfer, nowMs: number): number {
  if (!t.scanned_out_at) return 0;
  const start = Date.parse(t.scanned_out_at);
  const at = t.state === "last_seen" && t.last_seen_at ? Date.parse(t.last_seen_at) : nowMs;
  const p = (at - start) / (Math.max(1, t.expected_minutes) * 60_000);
  // Never drawn as arrived until it is scanned in.
  return Math.max(0.06, Math.min(t.state === "delayed" ? 0.9 : 0.94, p));
}

/**
 * Floor map: every location coloured by its worst problem, runners moving along their route by the
 * demo clock. A run that has gone quiet is drawn grey where it was last seen, never as lost.
 * Hover to highlight; click a room or a runner for details.
 */
export function LiveMap() {
  const locations = useApi<Location[]>("/locations");
  const stock = useApi<StockRow[]>("/stock");
  const insights = useApi<Insights>("/insights");
  const transfers = useApi<Transfer[]>("/transfers");
  const demo = useApi<DemoState>("/demo");
  const [selected, setSelected] = useState<Selected>(null);
  const [hover, setHover] = useState<number | null>(null);

  // Demo time, ticking each second: the server's clock may run ahead of real time.
  const [skew, setSkew] = useState(0);
  const [tick, setTick] = useState(() => Date.now());
  useEffect(() => {
    if (demo.data) setSkew(Date.parse(demo.data.now) - Date.now());
  }, [demo.data]);
  useEffect(() => {
    const id = setInterval(() => setTick(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  const nowMs = tick + skew;

  // Runs that have just been scanned in stay a few seconds: the runner walks into the room and it
  // lights up. Caught live (it was on the way a moment ago) or on load if it arrived minutes ago.
  const wasMoving = useRef<Set<number>>(new Set());
  const handled = useRef<Set<string>>(new Set());
  const [arrivals, setArrivals] = useState<Record<number, number>>({});
  useEffect(() => {
    if (!transfers.data || !demo.data) return;
    const demoNow = Date.parse(demo.data.now);
    const fresh: number[] = [];
    for (const t of transfers.data) {
      if (t.status !== "received" || !t.received_at) continue;
      const key = `${t.id}:${t.received_at}`;
      if (handled.current.has(key)) continue;
      handled.current.add(key);
      const recent = Math.abs(demoNow - Date.parse(t.received_at)) < 3 * 60_000;
      if (wasMoving.current.has(t.id) || recent) fresh.push(t.id);
    }
    wasMoving.current = new Set(transfers.data.filter((t) => t.status === "in_transit").map((t) => t.id));
    if (fresh.length) {
      const at = Date.now();
      setArrivals((a) => ({ ...a, ...Object.fromEntries(fresh.map((id) => [id, at])) }));
    }
  }, [transfers.data, demo.data]);

  // A runner who has just scanned out starts at the door and walks to where the clock says.
  const [entered, setEntered] = useState<Set<number>>(new Set());
  useEffect(() => {
    const ids = (transfers.data ?? []).filter((t) => t.status === "in_transit" && !entered.has(t.id)).map((t) => t.id);
    if (!ids.length) return;
    const id = setTimeout(() => setEntered((s) => new Set([...s, ...ids])), 80);
    return () => clearTimeout(id);
  }, [transfers.data, entered]);

  const byId = useMemo(
    () => Object.fromEntries((locations.data ?? []).map((l) => [l.id, l])) as Record<number, Location>,
    [locations.data],
  );
  if (!locations.data) return <p className="muted">Loading map…</p>;

  const rowsAt = (id: number) => (stock.data ?? []).filter((r) => r.location_id === id);
  const outlookAt = (id: number) => (insights.data?.rows ?? []).filter((r) => r.location_id === id);
  const problems = (id: number) => rowsAt(id).filter((r) => ["out", "low", "expired", "expiring"].includes(r.status));
  const health = (loc: Location): Health => {
    if (loc.kind === "store") return "store";
    const rows = rowsAt(loc.id);
    if (rows.some((r) => r.status === "out")) return "out";
    if (outlookAt(loc.id).some((r) => r.shortfall > 0)) return "short";
    if (rows.some((r) => ["low", "expired", "expiring"].includes(r.status))) return "warn";
    return "ok";
  };

  const xs = locations.data.map((l) => l.map_x);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);

  const all = transfers.data ?? [];
  const moving = all.filter((t) => t.status === "in_transit");
  const waiting = all.filter((t) => t.status === "approved");
  const arriving = all.filter((t) => t.status === "received" && arrivals[t.id] && tick - arrivals[t.id] < ARRIVAL_MS);
  const runners = [...moving, ...arriving];
  const where = (t: Transfer) => (t.status === "received" ? 1 : entered.has(t.id) ? progress(t, nowMs) : 0);
  const room = selected?.kind === "room" ? byId[selected.id] : null;
  const run = selected?.kind === "run" ? all.find((t) => t.id === selected.id) : null;
  const toggle = (s: NonNullable<Selected>) =>
    setSelected((cur) => (cur && cur.kind === s.kind && cur.id === s.id ? null : s));
  const activate = (s: NonNullable<Selected>) => ({
    role: "button",
    tabIndex: 0,
    onClick: () => toggle(s),
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggle(s);
      }
    },
  });

  const roomOutlook = room ? outlookAt(room.id).filter((r) => r.shortfall > 0 || r.expiring_unused > 0) : [];
  const roomTransfers = room ? all.filter((t) => OPEN.includes(t.status) && (t.to_id === room.id || t.from_id === room.id)) : [];

  return (
    <div className="live-map">
      <svg viewBox="0 0 720 440" aria-label="Live floor map of the hospital's stock locations">
        <defs>
          <filter id="lm-shadow" x="-20%" y="-20%" width="140%" height="160%">
            <feDropShadow dx="0" dy="2" stdDeviation="3" floodOpacity="0.12" />
          </filter>
        </defs>

        {/* The network: a main line, and each room's link in its status colour with dots flowing to it. */}
        <path d={`M${minX},${CORRIDOR_Y} L${maxX},${CORRIDOR_Y}`} className="net-bus" />
        <path d={`M${minX},${CORRIDOR_Y} L${maxX},${CORRIDOR_Y}`} className="net-bus-flow" />
        {locations.data
          .filter((l) => l.map_y !== CORRIDOR_Y)
          .map((l) => {
            const h = health(l);
            const [x, y] = door(l);
            const mid = (y + CORRIDOR_Y) / 2;
            const lit = hover === l.id || room?.id === l.id;
            return (
              <g key={`n-${l.id}`} className={`net ${h}${lit ? " lit" : ""}`}>
                {link(l, minX, maxX).map((d, i) => (
                  <g key={i}>
                    <path d={d} className="net-line" />
                    <path d={d} className="net-flow" />
                  </g>
                ))}
                <rect x={x - 6} y={mid - 4} width={12} height={8} rx={2} className="net-chip" />
                <circle cx={x} cy={y} r={3.5} className="net-node" />
              </g>
            );
          })}
        {locations.data.map((l) => (
          <circle key={`j-${l.id}`} cx={l.map_x} cy={CORRIDOR_Y} r={4} className={`net-joint ${health(l)}`} />
        ))}

        {/* Approved and waiting for a runner: a faint dotted route. */}
        {waiting.map((t) => {
          const a = byId[t.from_id];
          const b = byId[t.to_id];
          return a && b ? <path key={`w-${t.id}`} d={rounded(route(a, b)).d} className="route waiting" /> : null;
        })}
        {/* On the way: a bright route with packets moving along it. */}
        {moving.map((t) => {
          const a = byId[t.from_id];
          const b = byId[t.to_id];
          if (!a || !b) return null;
          const d = rounded(route(a, b)).d;
          return (
            <g key={`r-${t.id}`} className={`route-g ${t.state}`}>
              <path d={d} className="route-glow" />
              <path d={d} pathLength={1} className="route-done" style={{ strokeDasharray: `${where(t)} 1` }} />
              <path d={d} className={`route ${t.state}`} />
            </g>
          );
        })}
        {/* Just delivered: the whole route fills green and fades. */}
        {arriving.map((t) => {
          const a = byId[t.from_id];
          const b = byId[t.to_id];
          if (!a || !b) return null;
          const d = rounded(route(a, b)).d;
          return (
            <g key={`r-${t.id}`} className="route-g arrived">
              <path d={d} className="route-glow" />
              <path d={d} pathLength={1} className="route-done" style={{ strokeDasharray: "1 1" }} />
            </g>
          );
        })}

        {locations.data.map((l, i) => {
          const h = health(l);
          const n = l.kind === "store" ? 0 : problems(l.id).length;
          const classes = ["room-g", h, hover === l.id && "hover", room?.id === l.id && "picked"].filter(Boolean).join(" ");
          return (
            <g
              key={l.id}
              className={classes}
              style={{ animationDelay: `${i * 60}ms` }}
              aria-label={`${l.name}: ${NOTE[h]}`}
              onMouseEnter={() => setHover(l.id)}
              onMouseLeave={() => setHover(null)}
              {...activate({ kind: "room", id: l.id })}
            >
              <title>{`${l.name} · ${NOTE[h]}${n ? ` · ${n} item(s) to check` : ""}`}</title>
              {(h === "short" || h === "out") && (
                <rect x={l.map_x - W / 2} y={l.map_y - H / 2} width={W} height={H} rx={12} className="room-ring" />
              )}
              <rect
                x={l.map_x - W / 2}
                y={l.map_y - H / 2}
                width={W}
                height={H}
                rx={12}
                className="room"
                filter="url(#lm-shadow)"
              />
              <text x={l.map_x} y={l.map_y - 3} textAnchor="middle" className="room-name">
                {shortName(l)}
              </text>
              <text x={l.map_x} y={l.map_y + 15} textAnchor="middle" className="room-note">
                {NOTE[h]}
              </text>
              {n > 0 && (
                <g className="room-badge">
                  <circle cx={l.map_x + W / 2 - 4} cy={l.map_y - H / 2 + 4} r={10} />
                  <text x={l.map_x + W / 2 - 4} y={l.map_y - H / 2 + 8} textAnchor="middle">
                    {n}
                  </text>
                </g>
              )}
            </g>
          );
        })}

        {/* The room that has just received its delivery: a green ripple and the amount floating up. */}
        {arriving.map((t) => {
          const b = byId[t.to_id];
          if (!b) return null;
          return (
            <g key={`burst-${t.id}`} className="arrival" pointerEvents="none">
              <rect x={b.map_x - W / 2} y={b.map_y - H / 2} width={W} height={H} rx={12} className="arrival-ring" />
              <rect x={b.map_x - W / 2} y={b.map_y - H / 2} width={W} height={H} rx={12} className="arrival-ring late" />
              {/* On the side of the room away from its door, clear of the runner. */}
              <text
                x={b.map_x}
                y={b.map_y < CORRIDOR_Y ? b.map_y - H / 2 - 8 : b.map_y + H / 2 + 18}
                textAnchor="middle"
                className="arrival-qty"
              >
                +{t.qty} {t.unit}
              </text>
            </g>
          );
        })}

        {runners.map((t) => {
          const a = byId[t.from_id];
          const b = byId[t.to_id];
          if (!a || !b) return null;
          const [x, y] = pointOn(rounded(route(a, b)), where(t));
          const label =
            t.status === "received"
              ? "✓ delivered"
              : t.state === "last_seen"
              ? `last seen ${(t.last_seen_zone ?? "").replace(/ \(.*\)/, "")}`
              : t.state === "delayed"
                ? "delayed"
                : `${t.qty} ${t.unit}`;
          // Label beside the dot, on whichever side has room, sized to its text.
          const tag = `${t.number} · ${label}`;
          const tw = Math.round(tag.length * 6.4) + 20;
          const left = x + 24 + tw > 700;
          return (
            <g
              key={t.id}
              className={`runner ${t.state}${run?.id === t.id ? " picked" : ""}`}
              style={{ transform: `translate(${x}px, ${y}px)` }}
              aria-label={`${t.number}: ${t.state_detail}`}
              {...activate({ kind: "run", id: t.id })}
            >
              <title>{`${t.number} · ${t.runner ?? "runner"} · ${t.state_detail}`}</title>
              <circle r={18} className="runner-pulse" />
              <circle r={14} className="runner-ring" />
              <circle r={7} className="runner-dot" />
              <g className="runner-tag">
                <rect x={left ? -24 - tw : 24} y={-11} width={tw} height={22} rx={11} />
                <text x={left ? -24 - tw / 2 : 24 + tw / 2} y={4} textAnchor="middle">
                  {tag}
                </text>
              </g>
            </g>
          );
        })}
      </svg>

      <div className="legend">
        <span className="dot ok" /> Covered <span className="dot warn" /> Check stock <span className="dot short" /> Will run
        short <span className="dot out" /> Out <span className="dot runner" /> Runner on the way
        <span className="legend-hint">Click a room or runner for details</span>
      </div>

      {room && (
        <div className="map-detail" key={`room-${room.id}`}>
          <div className="map-detail-head">
            <div>
              <strong>{room.name}</strong>
              <span className={`map-chip ${health(room)}`}>{NOTE[health(room)]}</span>
            </div>
            <button className="icon-btn plain" aria-label="Close details" onClick={() => setSelected(null)}>
              <X size={16} />
            </button>
          </div>
          {roomOutlook.length > 0 && (
            <>
              <div className="map-sub">Before the 7 AM top-up</div>
              <ul className="map-list">
                {roomOutlook.map((r) => (
                  <li key={`o-${r.item_id}`}>
                    <span>{r.item_name}</span>
                    <span className="small">
                      {r.shortfall > 0 && <span className="bad">short {r.shortfall}</span>}
                      {r.shortfall > 0 && r.expiring_unused > 0 && " · "}
                      {r.expiring_unused > 0 && <span className="warn-text">{r.expiring_unused} expire unused</span>}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <div className="map-sub">Stock to check</div>
          {problems(room.id).length > 0 ? (
            <ul className="map-list">
              {problems(room.id)
                .slice(0, 6)
                .map((r) => (
                  <li key={r.item_id}>
                    <span>
                      {r.item_name}{" "}
                      <span className="muted small">
                        · {r.qty} {r.unit}
                      </span>
                    </span>
                    <StatusPill status={r.status} />
                  </li>
                ))}
            </ul>
          ) : (
            <p className="muted small">Nothing to check here.</p>
          )}
          {roomTransfers.length > 0 && (
            <>
              <div className="map-sub">Transfers</div>
              <ul className="map-list">
                {roomTransfers.map((t) => (
                  <li key={t.id}>
                    <span>
                      {t.number}: {t.qty} {t.item_name} {t.to_id === room.id ? `from ${t.from_name}` : `to ${t.to_name}`}
                    </span>
                    <span className="muted small">{t.state_detail}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <Link className="link small" href="/stock">
            Open Stock <ArrowRight size={14} />
          </Link>
        </div>
      )}

      {run && (
        <div className="map-detail" key={`run-${run.id}`}>
          <div className="map-detail-head">
            <div>
              <strong>{run.number}</strong>
              <span className={`map-chip run-${run.state}`}>{run.state_detail}</span>
            </div>
            <button className="icon-btn plain" aria-label="Close details" onClick={() => setSelected(null)}>
              <X size={16} />
            </button>
          </div>
          <p>
            {run.qty} {run.unit} {run.item_name}: {run.from_name} → {run.to_name}
            {run.runner && <span className="muted"> · carried by {run.runner}</span>}
          </p>
          {run.expiry_rescue > 0 && <p className="ok-text small">Rescues {run.expiry_rescue} from expiry.</p>}
          <Link className="link small" href="/transfers">
            Open Transfers <ArrowRight size={14} />
          </Link>
        </div>
      )}
    </div>
  );
}
