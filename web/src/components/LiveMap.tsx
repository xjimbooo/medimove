"use client";

import { ArrowRight, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { StatusPill } from "@/components/StatusPill";
import type { DemoState, Insights, Location, StockRow, Transfer } from "@/lib/types";
import { useApi } from "@/lib/useApi";

type Health = "short" | "out" | "warn" | "ok" | "store";
type Point = [number, number];
type Selected = { kind: "room"; id: number } | { kind: "run"; id: number } | null;

const W = 136;
const H = 60;
const CORRIDOR_Y = 220;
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

function pointAlong(pts: Point[], t: number): Point {
  const seg = pts.slice(1).map((p, i) => Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]));
  let d = Math.max(0, Math.min(1, t)) * seg.reduce((s, x) => s + x, 0);
  for (let i = 0; i < seg.length; i++) {
    if (d <= seg[i] || i === seg.length - 1) {
      const f = seg[i] ? d / seg[i] : 0;
      return [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f];
    }
    d -= seg[i];
  }
  return pts[pts.length - 1];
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

const svgPath = (pts: Point[]) => pts.map((p, i) => `${i ? "L" : "M"}${p[0]},${p[1]}`).join(" ");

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

  const all = transfers.data ?? [];
  const moving = all.filter((t) => t.status === "in_transit");
  const waiting = all.filter((t) => t.status === "approved");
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

        <line x1={40} y1={CORRIDOR_Y} x2={680} y2={CORRIDOR_Y} className="corridor" />
        {locations.data.map((l) => (
          <line key={`c-${l.id}`} x1={l.map_x} y1={l.map_y} x2={l.map_x} y2={CORRIDOR_Y} className="corridor" />
        ))}

        {/* Approved and waiting for a runner: a faint dotted route. */}
        {waiting.map((t) => {
          const a = byId[t.from_id];
          const b = byId[t.to_id];
          return a && b ? <path key={`w-${t.id}`} d={svgPath(route(a, b))} className="route waiting" /> : null;
        })}
        {/* On the way: a moving dashed route. */}
        {moving.map((t) => {
          const a = byId[t.from_id];
          const b = byId[t.to_id];
          return a && b ? <path key={`r-${t.id}`} d={svgPath(route(a, b))} className={`route ${t.state}`} /> : null;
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

        {moving.map((t) => {
          const a = byId[t.from_id];
          const b = byId[t.to_id];
          if (!a || !b) return null;
          const [x, y] = pointAlong(route(a, b), progress(t, nowMs));
          const label =
            t.state === "last_seen"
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
