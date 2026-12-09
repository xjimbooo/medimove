"use client";

import { Check, Droplet, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { actorHeaders, useRole } from "@/lib/role";
import type { DemoState, StockRow } from "@/lib/types";
import { useApi } from "@/lib/useApi";

/*
 * Dripometer monitoring (simulated). Each ward's IV drips are simulated on this screen: one interval,
 * every 2 seconds, each tick = 1 simulated minute. The stock is real: IV drip sets and IV fluid bags come
 * from the stock ledger. When a bed's bag runs low a task is raised; when the nurse marks it done, one
 * drip set and one bag of that fluid are used through the ledger (POST /drip/change, once per key).
 *
 * Changing the situation, or restarting the demo story, remounts the simulation (a new React key):
 * the old interval is cleared and every bed, alert and task starts fresh.
 */

const TICK_MS = 2000;
const SIM_MIN_PER_TICK = 1;
const DROP_FACTOR = 20; // drops per mL (standard adult giving set)
const LOW = 0.1; // change the drip set below 10% left
const DRIP_SET = "IV-001";

type Situation = "quiet" | "busy" | "occlusion";
const SITUATIONS: Record<Situation, string> = {
  quiet: "Quiet night",
  busy: "Busy Ward B",
  occlusion: "Occlusion in Ward C",
};
/** The IV fluid bags in the catalogue (api/app/seed_data.py, category "IV fluids"). */
type Fluid = { sku: string; name: string; ml: number };
const FLUIDS: Fluid[] = [
  { sku: "FL-001", name: "Normal saline 0.9%", ml: 500 },
  { sku: "FL-002", name: "Normal saline 0.9%", ml: 1000 },
  { sku: "FL-003", name: "Hartmann's solution", ml: 1000 },
  { sku: "FL-004", name: "Dextrose 5%", ml: 500 },
  { sku: "FL-005", name: "Dextrose saline", ml: 1000 },
];

type Status = "ok" | "warn" | "bad";
type Bed = {
  bed: string;
  sku: string; // the fluid bag in the catalogue
  fluid: string;
  bagMl: number;
  leftMl: number;
  target: number; // drops per minute
  rate: number;
  occludedFor: number; // ticks left; 0 = flowing
  alerted: boolean;
  episode: number;
};
type Task = {
  id: string;
  wardId: number;
  ward: string;
  bed: string;
  sku: string;
  text: string;
  detail: string;
  note: string | null;
  busy: boolean;
};
type Sim = Record<number, Bed[]>;

// ---------------------------------------------------------------- helpers

/** Small seeded random numbers, so a situation starts the same way every time. */
function rng(seed: string) {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h = Math.imul(h ^ (h >>> 13), 3266489909);
    return ((h ^= h >>> 16) >>> 0) / 4294967296;
  };
}

function shortHash(s: string) {
  let h = 5381;
  for (let i = 0; i < s.length; i++) h = (Math.imul(h, 33) ^ s.charCodeAt(i)) >>> 0;
  return h.toString(36);
}

function wardName(row: StockRow) {
  return row.location_name.replace(/ \(.*\)/, "");
}

function bedStatus(b: Bed): Status {
  if (b.occludedFor > 0 || b.leftMl / b.bagMl < LOW) return "bad";
  return Math.abs(b.rate - b.target) / b.target > 0.15 ? "warn" : "ok";
}

function bedLabel(b: Bed) {
  if (b.leftMl <= 0) return "Empty";
  if (b.occludedFor > 0) return "Occlusion";
  if (b.leftMl / b.bagMl < LOW) return "Nearly empty";
  const off = (b.rate - b.target) / b.target;
  return off > 0.15 ? "Fast" : off < -0.15 ? "Slow" : "Normal";
}

const worst = (a: Status, b: Status): Status => (a === "bad" || b === "bad" ? "bad" : a === "warn" || b === "warn" ? "warn" : "ok");

function newBeds(seed: string, ward: StockRow, situation: Situation, stocked: Fluid[]): Bed[] {
  const r = rng(seed);
  const fluids = stocked.length ? stocked : FLUIDS;
  const code = ward.location_code;
  const busy = situation === "busy" && code === "WARD-B";
  const n = busy ? 7 : 3 + Math.floor(r() * 3);
  return Array.from({ length: n }, (_, i) => {
    const fluid = fluids[Math.floor(r() * fluids.length)];
    const bagMl = fluid.ml;
    const target = 20 + Math.round(r() * 5) * 5; // 20-45 drops/min
    // Each situation has a bed or two close to the end, so a change comes up within a minute or two.
    let left = 0.3 + r() * 0.65;
    if (i === 0 && (busy || (situation === "quiet" && code === "WARD-A"))) left = 0.115 + r() * 0.03;
    if (busy && i < 3) left = Math.min(left, 0.13 + r() * 0.08);
    const occluded = situation === "occlusion" && code === "WARD-C" && i === 1;
    return {
      bed: String(i + 1).padStart(2, "0"),
      sku: fluid.sku,
      fluid: fluid.name,
      bagMl,
      leftMl: Math.round(bagMl * left),
      target,
      rate: occluded ? 0 : busy ? target * (1.1 + r() * 0.2) : target * (0.92 + r() * 0.16),
      occludedFor: occluded ? 8 : 0,
      alerted: false,
      episode: 0,
    };
  });
}

/** One simulated minute for one bed. Returns true when the bed has just dropped below 10%. */
function step(b: Bed, r: () => number, situation: Situation, wardCode: string): boolean {
  if (b.occludedFor > 0) {
    b.occludedFor -= 1;
    b.rate = b.occludedFor > 0 ? 0 : b.target * 0.9; // cleared by the nurse: flowing again
    return false;
  }
  if (b.leftMl <= 0) {
    b.rate = 0;
    return false;
  }
  // Small drift, pulled back towards the prescribed rate; a busy ward runs a little fast.
  const aim = b.target * (situation === "busy" && wardCode === "WARD-B" ? 1.18 : 1);
  b.rate = Math.min(b.target * 1.35, Math.max(b.target * 0.65, b.rate + (aim - b.rate) * 0.15 + (r() - 0.5) * 2.2));
  // A rare kink in the line.
  if (r() < (situation === "occlusion" && wardCode === "WARD-C" ? 0.01 : 0.0003)) b.occludedFor = 5 + Math.floor(r() * 5);
  b.leftMl = Math.max(0, b.leftMl - (b.rate / DROP_FACTOR) * SIM_MIN_PER_TICK);
  if (!b.alerted && b.leftMl / b.bagMl < LOW) {
    b.alerted = true;
    return true;
  }
  return false;
}

function copy(sim: Sim): Sim {
  return Object.fromEntries(Object.entries(sim).map(([k, beds]) => [k, beds.map((b) => ({ ...b }))]));
}

function eta(b: Bed) {
  if (b.leftMl <= 0) return "Empty";
  if (b.rate <= 0) return "Stopped";
  const min = b.leftMl / (b.rate / DROP_FACTOR);
  return min >= 60 ? `${Math.floor(min / 60)} h ${Math.round(min % 60)} min` : `${Math.round(min)} min`;
}

/** A drop that falls at the drip rate. Durations are rounded so small changes don't restart it. */
function Drop({ rate }: { rate: number }) {
  if (rate <= 0) return <Droplet size={14} className="drop stopped" aria-hidden />;
  const secs = Math.min(4, Math.max(0.75, Math.round((60 / rate) * 4) / 4));
  return (
    <span className="drop-wrap" aria-hidden>
      <Droplet size={14} className="drop falling" style={{ animationDuration: `${secs}s` }} />
    </span>
  );
}

// ---------------------------------------------------------------- the section

export function DripMonitor() {
  const { role } = useRole();
  const demo = useApi<DemoState>("/demo");
  // Fetched here, not in the board, so switching situations never blanks the cards while it reloads.
  const stock = useApi<StockRow[]>("/stock");
  const [situation, setSituation] = useState<Situation>("quiet");
  const [run, setRun] = useState(0); // "Start over" without changing the situation
  if (role !== "supervisor" && role !== "admin") return null;
  // No simulation until we know which demo story is running (its changes are tied to it).
  if (!demo.data) return null;
  const story = demo.data.story_id;
  // A new key = a fresh simulation: old interval cleared, no old alerts left behind.
  const key = `${story}:${situation}:${run}`;
  // Wards with IV drip sets on their par list (the same wards the rest of the dashboard uses).
  const wards = (stock.data ?? []).filter((r) => r.sku === DRIP_SET && r.par_qty !== null && r.location_kind !== "store");
  return (
    <DripBoard
      key={key}
      simKey={key}
      story={story}
      wards={wards}
      stock={stock.data ?? []}
      situation={situation}
      onSituation={setSituation}
      onRestart={() => setRun((n) => n + 1)}
    />
  );
}

function DripBoard({
  simKey,
  story,
  wards,
  stock,
  situation,
  onSituation,
  onRestart,
}: {
  simKey: string;
  story: string;
  wards: StockRow[];
  stock: StockRow[];
  situation: Situation;
  onSituation: (s: Situation) => void;
  onRestart: () => void;
}) {
  const { role } = useRole();
  // Fluid bags each ward stocks, from the ledger: a bed only gets a fluid its ward keeps.
  const qtyAt = (wardId: number, sku: string) =>
    stock.find((r) => r.location_id === wardId && r.sku === sku)?.qty ?? 0;
  const fluidRows = (wardId: number) => stock.filter((r) => r.location_id === wardId && r.sku.startsWith("FL-"));
  const stockedAt = (wardId: number) => FLUIDS.filter((f) => fluidRows(wardId).some((r) => r.sku === f.sku && r.par_qty !== null));
  const stockedRef = useRef(stockedAt);
  stockedRef.current = stockedAt;
  const [onlyAlerts, setOnlyAlerts] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  // Beds are built before the first paint, so a new situation never flashes empty cards.
  const simRef = useRef<Sim>({});
  const [sim, setSim] = useState<Sim>(() => {
    const first: Sim = {};
    for (const w of wards) first[w.location_id] = newBeds(`${simKey}:${w.location_code}`, w, situation, stockedAt(w.location_id));
    simRef.current = first;
    return copy(first);
  });
  const [tasks, setTasks] = useState<Task[]>([]);
  const [alert, setAlert] = useState<string | null>(null);

  const wardsRef = useRef<StockRow[]>([]);
  const roleRef = useRef(role);
  roleRef.current = role;

  wardsRef.current = wards;

  // A bed is nearly empty: raise the task. Stock is only used when the nurse marks it done.
  const raiseTask = useCallback(
    (wardId: number, ward: string, b: Bed) => {
      const id = `${shortHash(simKey)}-${wardId}-${b.bed}-${b.episode}`;
      const text = `Change IV drip set – ${ward}, Bed ${b.bed}`;
      const detail = `1 drip set + 1 × ${b.fluid} ${b.bagMl >= 1000 ? `${b.bagMl / 1000} L` : `${b.bagMl} mL`}`;
      setTasks((t) => [...t, { id, wardId, ward, bed: b.bed, sku: b.sku, text, detail, note: null, busy: false }]);
      setAlert(text);
    },
    [simKey],
  );

  // The one interval. Side effects happen here, never inside a state updater.
  useEffect(() => {
    const r = rng(`${simKey}:tick`);
    const id = setInterval(() => {
      const current = simRef.current;
      for (const w of wardsRef.current) {
        if (!current[w.location_id])
          current[w.location_id] = newBeds(`${simKey}:${w.location_code}`, w, situation, stockedRef.current(w.location_id));
        for (const b of current[w.location_id]) {
          if (step(b, r, situation, w.location_code)) raiseTask(w.location_id, wardName(w), b);
        }
      }
      setSim(copy(current));
    }, TICK_MS);
    return () => clearInterval(id);
  }, [simKey, situation, raiseTask]);

  // Wards that only arrive after the first paint (first page load) get their beds straight away.
  const wardIds = wards.map((w) => w.location_id).join(",");
  useEffect(() => {
    let added = false;
    for (const w of wardsRef.current) {
      if (!simRef.current[w.location_id]) {
        simRef.current[w.location_id] = newBeds(`${simKey}:${w.location_code}`, w, situation, stockedRef.current(w.location_id));
        added = true;
      }
    }
    if (added) setSim(copy(simRef.current));
  }, [wardIds, simKey, situation]);

  // Alert banner fades after a few seconds.
  useEffect(() => {
    if (!alert) return;
    const t = setTimeout(() => setAlert(null), 6000);
    return () => clearTimeout(t);
  }, [alert]);

  const done = async (task: Task) => {
    setTasks((t) => t.map((x) => (x.id === task.id ? { ...x, busy: true, note: null } : x)));
    try {
      // One drip set and one bag of the patient's fluid, used from the ward's stock through the ledger.
      // The story id: the API refuses a change from a story that has restarted.
      await api("/drip/change", {
        method: "POST",
        body: JSON.stringify({ location_id: task.wardId, bed: task.bed, key: task.id, story_id: story, fluid_sku: task.sku }),
        headers: actorHeaders(roleRef.current),
      });
    } catch (e) {
      const msg = (e as Error).message;
      setTasks((t) =>
        msg.includes("story has restarted")
          ? t.filter((x) => x.id !== task.id) // about to be replaced by the new story's simulation
          : t.map((x) => (x.id === task.id ? { ...x, busy: false, note: `Can't change: ${msg}` } : x)),
      );
      return; // no stock, no new bag: the bed stays as it is
    }
    // New set and bag fitted: the bed starts a fresh bag.
    const b = simRef.current[task.wardId]?.find((x) => x.bed === task.bed);
    if (b) {
      b.leftMl = b.bagMl;
      b.alerted = false;
      b.episode += 1;
      b.rate = b.target;
      b.occludedFor = 0;
      setSim(copy(simRef.current));
    }
    setTasks((t) => t.filter((x) => x.id !== task.id));
  };

  const cards = wards.map((w) => {
    const beds = sim[w.location_id] ?? [];
    const bags = fluidRows(w.location_id);
    const lowBags = bags.some((r) => r.min_qty !== null && r.qty < r.min_qty);
    const lowStock = (w.min_qty !== null && w.qty < w.min_qty) || lowBags;
    let status: Status = lowStock ? "bad" : "ok";
    const counts = { ok: 0, warn: 0, bad: 0 };
    for (const b of beds) {
      const s = bedStatus(b);
      counts[s] += 1;
      status = worst(status, s);
    }
    const flowing = beds.filter((b) => b.leftMl > 0);
    const avg = (f: (b: Bed) => number) => (flowing.length ? flowing.reduce((s, b) => s + f(b), 0) / flowing.length : 0);
    const openTasks = tasks.filter((t) => t.wardId === w.location_id).length;
    const bagCount = bags.reduce((n, r) => n + r.qty, 0);
    return { w, beds, status, counts, lowStock, lowBags, bagCount, openTasks, avgRate: avg((b) => b.rate), avgTarget: avg((b) => b.target), avgLeft: avg((b) => b.leftMl / b.bagMl) };
  });
  const shown = onlyAlerts ? cards.filter((c) => c.status === "bad" || c.openTasks > 0) : cards;
  const picked = cards.find((c) => c.w.location_id === open);

  return (
    <section className="panel drip" aria-label="Dripometer monitoring">
      <div className="panel-head">
        <div>
          <h2>
            <Droplet size={20} /> Dripometer monitoring
          </h2>
          <p className="muted">
            IV drips are <strong>simulated</strong> (1 minute every 2 seconds). Drip-set stock is real and comes from the
            ledger.
          </p>
        </div>
        <div className="panel-tools">
          <div className="seg" role="group" aria-label="Show">
            <button className={!onlyAlerts ? "active" : undefined} onClick={() => setOnlyAlerts(false)}>
              All wards
            </button>
            <button className={onlyAlerts ? "active" : undefined} onClick={() => setOnlyAlerts(true)}>
              With alerts
            </button>
          </div>
          <select
            aria-label="Situation"
            value={situation}
            onChange={(e) => onSituation(e.target.value as Situation)}
          >
            {Object.entries(SITUATIONS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <button onClick={onRestart}>Start over</button>
        </div>
      </div>

      <div className="drip-alert-slot" aria-live="polite">
        {alert && (
          <div className="drip-alert" key={alert}>
            <Droplet size={16} /> {alert}
          </div>
        )}
      </div>

      {wards.length === 0 ? (
        <p className="muted">Loading wards…</p>
      ) : shown.length === 0 ? (
        <p className="muted">No ward has an alert right now.</p>
      ) : (
        <div className="drip-grid">
          {shown.map((c) => (
            <button
              key={c.w.location_id}
              className={`drip-card ${c.status}${open === c.w.location_id ? " open" : ""}`}
              aria-expanded={open === c.w.location_id}
              onClick={() => setOpen((o) => (o === c.w.location_id ? null : c.w.location_id))}
            >
              <div className="drip-card-head">
                <strong>{wardName(c.w)}</strong>
                <span className={`drip-badge ${c.status}`}>{c.status === "bad" ? "Act now" : c.status === "warn" ? "Check" : "Normal"}</span>
              </div>
              <div className="muted small">{c.beds.length} patients on IV drip</div>
              <div className="drip-rate">
                <span className="num">{Math.round(c.avgRate)}</span>
                <span className="muted small"> / {Math.round(c.avgTarget)} drops/min target</span>
              </div>
              <div className="drip-counts">
                <span className="chip ok">{c.counts.ok} normal</span>
                <span className="chip warn">{c.counts.warn} slow/fast</span>
                <span className="chip bad">{c.counts.bad} low/occluded</span>
              </div>
              <div className="drip-bar" aria-label={`Average left ${Math.round(c.avgLeft * 100)}%`}>
                <span style={{ width: `${Math.round(c.avgLeft * 100)}%` }} />
              </div>
              <div className="drip-foot small">
                <span>Avg left {Math.round(c.avgLeft * 100)}%</span>
                <span className={c.w.min_qty !== null && c.w.qty < c.w.min_qty ? "bad strong" : undefined}>
                  Drip sets {c.w.qty}
                  {c.w.min_qty !== null && ` (min ${c.w.min_qty})`}
                </span>
                <span className={c.lowBags ? "bad strong" : undefined}>
                  Fluid bags {c.bagCount}
                  {c.lowBags && " (low)"}
                </span>
              </div>
            </button>
          ))}
        </div>
      )}

      {picked && (
        <div className="drip-drawer" key={picked.w.location_id}>
          <div className="map-detail-head">
            <div>
              <strong>{picked.w.location_name}</strong>
              <span className={`drip-badge ${picked.status}`}>{picked.beds.length} beds</span>
              {picked.lowStock && <span className="drip-badge bad">Drip-set or fluid stock below minimum</span>}
            </div>
            <button className="icon-btn plain" aria-label="Close beds" onClick={() => setOpen(null)}>
              <X size={16} />
            </button>
          </div>
          <div className="table-wrap">
            <table className="drip-table">
              <thead>
                <tr>
                  <th>Bed</th>
                  <th>Fluid</th>
                  <th>Drip rate</th>
                  <th className="num">Left</th>
                  <th>Runs out in</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {picked.beds.map((b) => (
                  <tr key={b.bed}>
                    <td className="strong">{b.bed}</td>
                    <td>
                      {b.fluid} <span className="muted small">{b.bagMl} mL · {qtyAt(picked.w.location_id, b.sku)} in ward</span>
                    </td>
                    <td>
                      <span className="drip-live">
                        <Drop rate={b.rate} />
                        <span className="num">{Math.round(b.rate)}</span>
                        <span className="muted small">/ {b.target}</span>
                      </span>
                    </td>
                    <td className="num">
                      {Math.round(b.leftMl)} mL <span className="muted small">({Math.round((b.leftMl / b.bagMl) * 100)}%)</span>
                    </td>
                    <td>{eta(b)}</td>
                    <td>
                      <span className={`drip-badge ${bedStatus(b)}`}>{bedLabel(b)}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="drip-tasks">
        <div className="map-sub">Tasks ({tasks.length})</div>
        {tasks.length === 0 ? (
          <p className="muted small">No drip changes waiting. Stock is used when a change is marked done.</p>
        ) : (
          <ul className="map-list">
            {tasks.map((t) => (
              <li key={t.id}>
                <span>
                  {t.text} <span className="muted small">· {t.detail}</span>
                  {t.note && <span className="bad small"> · {t.note}</span>}
                </span>
                <button className="small-btn" disabled={t.busy} onClick={() => done(t)}>
                  <Check size={14} /> {t.busy ? "Changing…" : "Done"}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
