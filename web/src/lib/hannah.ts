// Adapter for the team's FastAPI backend (github.com/hannahsoo12/eip-hackathon-inventory).
// It turns that backend's single /api/state snapshot into the shapes the screens use
// (types.ts), and sends actions to its endpoints. The backend is not changed in any way.
//
// Her API in short:
//   GET  /api/state              everything (wards, recommendation, latest task, sms, events, esg)
//   POST /api/approve            {rec_id}
//   POST /api/scan               {step: pickup|checkpoint|deliver, client_id, offline_time?}
//   POST /api/count              {ward: A|B|C, qty, source: "typed" | "AI photo, nurse checked"}
//   POST /api/count/{ward}/accept
//   POST /api/photo              {data_url}  -> {count, expiry}
//   POST /api/explain            -> {text, source: ai|template}
//   POST /api/demo               {action: reset|advance|delay|planned|c_busy|c_normal|forecast_ai|forecast_rule}
//   WS   /ws                     sends "changed" after every change
// Times are story minutes after 11:00 PM; the backend also sends ready-made clock labels.

import type { Backend, DemoControl, LinkState } from "./api";
import { NetworkError, RejectedError } from "./errors";
import type { Alert, AuditEvent, TransferTask, VisionResult, Ward, WardId } from "./types";

const RUNNER = "Ravi (runner)";
const SUPERVISOR_FALLBACK = "Supervisor";

// ---------- raw shapes (only the fields we read) ----------
interface RawWard {
  id: string;
  name: string;
  place: string;
  safety_stock: number;
  pending_count: number | null;
  stock: number;
  counted_at: string; // "11:00 PM"
  shortfall?: number;
  empties_clock?: string | null;
  hours_left?: number | null;
  hours_to_delivery?: number;
  rate_per_hour?: number;
  expiry?: { qty: number; batches: { qty: number; days: number }[] };
  likely_clock?: string | null;
  rule_clock?: string | null;
  anomaly?: { unusual: boolean };
}
interface RawRec {
  id: string;
  from: string;
  to: string;
  qty: number;
  shortfall: number;
  rescued: number;
  expires_in_days: number | null;
  explanation: string;
  lasts_clock: string;
  checks: { label: string; ok: boolean; detail: string }[];
  rejected: { ward: string; reason: string }[];
}
interface RawTask {
  id: number;
  src: string;
  dst: string;
  qty: number;
  rescued: number;
  shortfall: number;
  status: "approved" | "in_transit" | "delivered";
  approved_at: number | null;
  picked_up_at: number | null;
  delivered_at: number | null;
  last_seen: string | null;
  last_seen_at: number | null;
  state: string;
  checkpoint: string;
}
interface RawState {
  now: number;
  clock: string;
  delivery_clock: string;
  wards: RawWard[];
  recommendation: RawRec | null;
  task: RawTask | null;
  sms: { id: number; minute: number; recipient: string; text: string }[];
  events: { id: number; minute: number; actor: string; text: string }[];
  c_busy: boolean;
  ai_forecast: boolean;
  ai: { explain: boolean; vision: boolean; name: string };
}

// ---------- ids and clock ----------
const toWardId = (raw: string): WardId => (raw === "store" ? "STORE" : `WARD-${raw}`);
const fromWardId = (id: WardId): string => (id === "STORE" ? "store" : id.replace(/^WARD-/, ""));

/** 11:00 PM on the demo night, in this browser's time zone. */
function storyBase(): number {
  const d = new Date();
  d.setHours(23, 0, 0, 0);
  return d.getTime();
}
const minuteToIso = (m: number | null | undefined) => (m == null ? null : new Date(storyBase() + m * 60_000).toISOString());

/** "5:54 AM" → ISO time on the story night (times before 11 PM are the next morning). */
function clockToIso(label: string | null | undefined): string | null {
  const m = label?.match(/^(\d{1,2}):(\d{2})\s*(AM|PM)$/i);
  if (!m) return null;
  let h = Number(m[1]) % 12;
  if (m[3].toUpperCase() === "PM") h += 12;
  const minuteOfDay = h * 60 + Number(m[2]);
  return minuteToIso((minuteOfDay - 23 * 60 + 1440) % 1440);
}

// ---------- remember each recommendation, so a finished run still has its "before" figures ----------
interface RecMemo {
  shortBefore: number;
  lastsBefore?: string;
  lastsAfter: string;
  expiringBefore: number;
  setsSaved: number;
  reason: string;
  checks: RawRec["checks"];
  refused: string[];
}
const MEMO_KEY = "medimove-hannah-recs";
function readMemo(): Record<string, RecMemo> {
  try {
    return JSON.parse(localStorage.getItem(MEMO_KEY) ?? "{}");
  } catch {
    return {};
  }
}
function writeMemo(id: string, memo: RecMemo) {
  try {
    localStorage.setItem(MEMO_KEY, JSON.stringify({ ...readMemo(), [id]: memo }));
  } catch {
    /* storage blocked */
  }
}

// ---------- mapping ----------
function mapWard(w: RawWard, deliveryClock: string): Ward {
  const isStore = w.id === "store";
  const batches = w.expiry?.batches ?? [];
  const runsOut =
    w.hours_left == null ? undefined : w.hours_left > 48 ? `${Math.round(w.hours_left / 24)} days` : w.empties_clock ?? undefined;
  return {
    id: toWardId(w.id),
    name: w.name,
    item: "IV drip sets",
    onHand: w.stock,
    usagePerHour: w.rate_per_hour ?? 0,
    hoursToDelivery: w.hours_to_delivery ?? 0,
    nextDeliveryLabel: deliveryClock,
    safeLevel: w.safety_stock,
    expiringQty: batches.reduce((n, b) => n + b.qty, 0),
    expiringInDays: batches[0]?.days ?? 0,
    lastCountedAt: clockToIso(w.counted_at),
    lastCountSource: null,
    shortBeforeDelivery: isStore ? 0 : w.shortfall ?? 0,
    expiringUnusedQty: isStore ? 0 : w.expiry?.qty ?? 0,
    runsOutLabel: runsOut,
    place: w.place,
    pendingCount: w.pending_count,
    unusualUsage: w.anomaly?.unusual ?? false,
    forecastNote: w.likely_clock && w.rule_clock ? `AI forecast: likely ${w.likely_clock}, simple rule ${w.rule_clock}` : undefined,
  };
}

function wardName(s: RawState, raw: string) {
  return s.wards.find((w) => w.id === raw)?.name ?? raw;
}

function mapRecommendation(s: RawState, rec: RawRec, explained?: string): TransferTask {
  const to = s.wards.find((w) => w.id === rec.to);
  const from = s.wards.find((w) => w.id === rec.from);
  const refused = rec.rejected.map((r) => r.reason);
  const reason = explained ?? rec.explanation;
  const memo: RecMemo = {
    shortBefore: rec.shortfall,
    lastsBefore: to?.empties_clock ?? undefined,
    lastsAfter: rec.lasts_clock,
    expiringBefore: from?.expiry?.qty ?? 0,
    setsSaved: rec.rescued,
    reason,
    checks: rec.checks,
    refused,
  };
  writeMemo(rec.id, memo);
  return {
    id: rec.id,
    item: "IV drip sets",
    qty: rec.qty,
    fromWardId: toWardId(rec.from),
    toWardId: toWardId(rec.to),
    fromName: wardName(s, rec.from),
    toName: wardName(s, rec.to),
    reason,
    status: "proposed",
    priority: rec.shortfall > 0 ? "urgent" : "normal",
    assignee: RUNNER,
    approvedBy: null,
    approvedAt: null,
    createdAt: minuteToIso(s.now)!,
    pickedUpAt: null,
    deliveredAt: null,
    impact: {
      shortBefore: rec.shortfall,
      shortAfter: 0,
      setsSaved: rec.rescued,
      lastsBefore: memo.lastsBefore,
      lastsAfter: rec.lasts_clock,
      expiringBefore: memo.expiringBefore,
      expiringAfter: Math.max(0, memo.expiringBefore - rec.rescued),
    },
    checks: rec.checks,
    refused,
  };
}

function mapTask(s: RawState, t: RawTask): TransferTask {
  const memo = readMemo()[`${t.src}-${t.dst}-${t.qty}`];
  const dst = s.wards.find((w) => w.id === t.dst);
  const src = s.wards.find((w) => w.id === t.src);
  const delivered = t.status === "delivered";
  const expiringBefore = memo?.expiringBefore ?? (src?.expiry?.qty ?? 0) + t.rescued;
  return {
    id: `T-${t.id}`,
    item: "IV drip sets",
    qty: t.qty,
    fromWardId: toWardId(t.src),
    toWardId: toWardId(t.dst),
    fromName: wardName(s, t.src),
    toName: wardName(s, t.dst),
    reason:
      memo?.reason ??
      `Move ${t.qty} sets from ${wardName(s, t.src)} to ${wardName(s, t.dst)}${t.shortfall ? `: it would be ${t.shortfall} short before the delivery` : ""}.`,
    status: t.status === "approved" ? "assigned" : t.status,
    priority: t.shortfall > 0 ? "urgent" : "normal",
    assignee: RUNNER,
    approvedBy: SUPERVISOR_FALLBACK,
    approvedAt: minuteToIso(t.approved_at),
    createdAt: minuteToIso(t.approved_at) ?? minuteToIso(s.now)!,
    pickedUpAt: minuteToIso(t.picked_up_at),
    deliveredAt: minuteToIso(t.delivered_at),
    impact: {
      shortBefore: memo?.shortBefore ?? t.shortfall,
      shortAfter: delivered ? dst?.shortfall ?? 0 : t.shortfall,
      setsSaved: t.rescued,
      lastsBefore: memo?.lastsBefore,
      lastsAfter: delivered ? (dst?.hours_left != null && dst.hours_left > 48 ? `${Math.round(dst.hours_left / 24)} days` : dst?.empties_clock ?? undefined) : memo?.lastsAfter,
      expiringBefore,
      expiringAfter: Math.max(0, expiringBefore - t.rescued),
    },
    lastSeen: t.last_seen,
    lastSeenAt: minuteToIso(t.last_seen_at),
    delayed: t.state === "delayed",
    checkpointName: t.checkpoint,
    checks: memo?.checks,
    refused: memo?.refused,
  };
}

/** One message per text: the backend stores a copy for each recipient. */
function mapAlerts(s: RawState): Alert[] {
  const groups = new Map<string, Alert>();
  for (const m of s.sms) {
    const key = `${m.minute}|${m.text}`;
    const g = groups.get(key);
    if (g) {
      g.to = `${g.to}, ${m.recipient}`;
      continue;
    }
    // Which ward is it about? The first ward named in the recipient, else in the text.
    const ward =
      s.wards.find((w) => m.recipient.includes(w.name)) ??
      [...s.wards].sort((a, b) => m.text.indexOf(a.name) - m.text.indexOf(b.name)).find((w) => m.text.includes(w.name));
    groups.set(key, {
      id: String(m.id),
      wardId: ward ? toWardId(ward.id) : "STORE",
      channel: "sms",
      simulated: true,
      to: m.recipient,
      text: m.text,
      ts: minuteToIso(m.minute)!,
    });
  }
  return [...groups.values()];
}

const CONTROLS: Record<string, { label: string; hint: string }> = {
  forecast_rule: { label: "Use simple rule instead", hint: "Same night without the AI forecast" },
  forecast_ai: { label: "Use AI forecast", hint: "Back to the trained model" },
  c_busy: { label: "Make Ward C busy", hint: "Shows the AI refusing an unsafe donor" },
  c_normal: { label: "Ward C back to normal", hint: "" },
  planned: { label: "Planned bulk transfer", hint: "20 sets Ward A → OT, not counted as usage" },
  delay: { label: "Delay more than 15 min", hint: "Triggers the delay alert and SMS" },
  advance: { label: "Advance 5 minutes", hint: "" },
};

// ---------- backend ----------
export function createHannahBackend(base: string, wsOverride?: string): Backend {
  const url = (p: string) => `${base.replace(/\/$/, "")}${p}`;
  let last: RawState | null = null;
  let inflight: Promise<RawState> | null = null;
  let fetchedAt = 0;
  const explained = new Map<string, string>(); // rec id → AI-worded reason

  const headers = (): Record<string, string> => {
    const h: Record<string, string> = { "Content-Type": "application/json" };
    try {
      const key = localStorage.getItem("medimove-demo-key");
      if (key) h["X-Demo-Key"] = key; // needed only when the server sets DEMO_KEY
    } catch {
      /* ignore */
    }
    return h;
  };

  async function call<T>(path: string, body?: unknown): Promise<T> {
    let res: Response;
    try {
      res = await fetch(url(path), {
        method: body === undefined ? "GET" : "POST",
        headers: headers(),
        body: body === undefined ? undefined : JSON.stringify(body),
        cache: "no-store",
      });
    } catch (e) {
      throw new NetworkError(e instanceof Error ? e.message : "Network error");
    }
    if (res.status >= 500 && res.status !== 502 && res.status !== 503) throw new NetworkError(`Server error ${res.status}`);
    if (!res.ok) {
      let detail = res.statusText;
      try {
        detail = (await res.json()).detail ?? detail;
      } catch {
        /* not JSON */
      }
      throw new RejectedError(res.status, String(detail));
    }
    return (await res.json()) as T;
  }

  /** The three list calls of one refresh share a single /api/state request. */
  function state(fresh = false): Promise<RawState> {
    if (!fresh && last && Date.now() - fetchedAt < 300) return Promise.resolve(last);
    if (!fresh && inflight) return inflight;
    inflight = call<RawState>("/api/state")
      .then((s) => {
        last = s;
        fetchedAt = Date.now();
        void wordReason(s);
        return s;
      })
      .finally(() => {
        inflight = null;
      });
    return inflight;
  }

  /** Ask the backend's AI explainer (Claude) to word the reason once per recommendation. */
  async function wordReason(s: RawState) {
    const rec = s.recommendation;
    if (!rec || !s.ai.explain || explained.has(rec.id)) return;
    explained.set(rec.id, rec.explanation);
    try {
      const r = await call<{ text: string; source: string }>("/api/explain", {});
      if (r.source === "ai") explained.set(rec.id, r.text);
    } catch {
      /* keep the template */
    }
  }

  return {
    mode: "live",
    now: () => minuteToIso(last?.now ?? 0)!,
    async getWards() {
      const s = await state();
      return s.wards.map((w) => mapWard(w, s.delivery_clock));
    },
    async getAlerts(wardId) {
      const s = await state();
      return mapAlerts(s).filter((a) => !wardId || a.wardId === wardId);
    },
    async getTasks() {
      const s = await state();
      const out: TransferTask[] = [];
      if (s.recommendation) out.push(mapRecommendation(s, s.recommendation, explained.get(s.recommendation.id)));
      if (s.task) out.push(mapTask(s, s.task));
      return out;
    },
    async getEvents(): Promise<AuditEvent[]> {
      const s = await state();
      return s.events.map((e) => ({ ts: minuteToIso(e.minute)!, actor: e.actor, text: e.text }));
    },
    async visionCount(_wardId, photo): Promise<VisionResult> {
      const dataUrl = await new Promise<string>((res, rej) => {
        const r = new FileReader();
        r.onload = () => res(String(r.result));
        r.onerror = () => rej(new Error("Could not read the photo"));
        r.readAsDataURL(photo);
      });
      const out = await call<{ count: number; expiry: string }>("/api/photo", { data_url: dataUrl });
      return { count: out.count, expiry: out.expiry || undefined, model: last?.ai.name ?? "AI" };
    },
    async saveCount(input) {
      await call("/api/count", {
        ward: fromWardId(input.wardId),
        qty: input.qty,
        source: input.source === "ai" ? "AI photo, nurse checked" : "typed",
      });
      const s = await state(true);
      const w = s.wards.find((x) => x.id === fromWardId(input.wardId));
      if (!w) throw new RejectedError(404, "Unknown ward");
      return mapWard(w, s.delivery_clock);
    },
    async acceptCount(wardId) {
      await call(`/api/count/${encodeURIComponent(fromWardId(wardId))}/accept`, {});
    },
    async approveTask(input) {
      await call("/api/approve", { rec_id: input.taskId });
      const s = await state(true);
      if (!s.task) throw new RejectedError(409, "The run was not created.");
      return mapTask(s, s.task);
    },
    async postTaskEvent(input) {
      await call("/api/scan", {
        step: input.type,
        client_id: input.id,
        ...(input.offlineTime ? { offline_time: input.offlineTime.slice(0, 20) } : {}),
      });
      const s = await state(true);
      if (!s.task) throw new RejectedError(409, "There is no open run.");
      return mapTask(s, s.task);
    },
    async demoControls(): Promise<DemoControl[]> {
      const s = await state();
      const busyRun = !!s.task && s.task.status !== "delivered";
      const list: string[] = [s.ai_forecast ? "forecast_rule" : "forecast_ai"];
      if (!busyRun) list.push(s.c_busy ? "c_normal" : "c_busy", "planned");
      if (s.task?.status === "in_transit") list.push("delay");
      return list.map((action) => ({ action, ...CONTROLS[action] }));
    },
    async runDemoControl(action) {
      await call("/api/demo", { action });
    },
    async reset() {
      await call("/api/demo", { action: "reset" });
    },
    subscribe(onMessage, onState: (s: LinkState) => void) {
      let ws: WebSocket | null = null;
      let closed = false;
      let delay = 1000;
      let timer: ReturnType<typeof setTimeout> | undefined;
      const wsUrl =
        wsOverride ||
        (base
          ? url("/ws").replace(/^http/, "ws")
          : `${location.protocol === "https:" ? "wss" : "ws"}://${location.hostname}:8032/ws`);

      const connect = () => {
        if (closed) return;
        onState("connecting");
        ws = new WebSocket(wsUrl);
        ws.onopen = () => {
          delay = 1000;
          onState("open");
        };
        // The backend only says "changed": ask the app to reload the snapshot.
        ws.onmessage = () => {
          fetchedAt = 0;
          onMessage({ type: "reset" });
        };
        ws.onclose = () => {
          onState("closed");
          if (closed) return;
          timer = setTimeout(connect, delay);
          delay = Math.min(delay * 2, 10_000);
        };
        ws.onerror = () => ws?.close();
      };
      connect();
      return () => {
        closed = true;
        clearTimeout(timer);
        ws?.close();
      };
    },
  };
}
