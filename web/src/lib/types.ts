// Shared shapes between the phone UI and the FastAPI backend.
// The real backend should return these field names (see web/README.md, "API contract").

export type WardId = string; // "WARD-A", "WARD-B", "WARD-C", "STORE"

export interface Ward {
  id: WardId;
  name: string; // "Ward B"
  item: string; // "IV drip sets"
  onHand: number; // sets on the shelf right now
  usagePerHour: number; // forecast burn rate
  hoursToDelivery: number; // hours until the next scheduled delivery
  nextDeliveryLabel: string; // "7:00 AM"
  safeLevel: number; // donor wards never go below this
  expiringQty: number; // sets in batches expiring soon
  expiringInDays: number; // days until that batch expires
  lastCountedAt: string | null; // ISO time
  lastCountSource: "ai" | "manual" | null;

  // Optional figures computed by the backend's decision engine. When present the
  // phone shows these instead of its own simple rule (see derive.ts).
  shortBeforeDelivery?: number;
  expiringUnusedQty?: number;
  runsOutLabel?: string; // "5:54 AM", "60 days"
  place?: string; // "Level 4 · Acute"
  /** A nurse count that differs from the record, waiting for a recount. */
  pendingCount?: number | null;
  /** Unusual-usage flag from the backend. */
  unusualUsage?: boolean;
  forecastNote?: string; // "AI forecast 6:42 AM · simple rule 4:00 AM"
}

export type WardStatus = "ok" | "low" | "expiring";

export interface Alert {
  id: string;
  wardId: WardId;
  channel: "sms";
  simulated: true; // SMS is never really sent in the prototype
  to: string; // "Charge nurse, Ward B"
  text: string;
  ts: string;
}

/** proposed: waiting for the supervisor. Runners only see tasks from "assigned" on. */
export type TaskStatus = "proposed" | "assigned" | "in_transit" | "delivered";

export interface TransferTask {
  id: string;
  item: string;
  qty: number;
  fromWardId: WardId;
  toWardId: WardId;
  fromName: string;
  toName: string;
  reason: string; // plain-language reason from the AI explainer
  status: TaskStatus;
  priority: "urgent" | "normal";
  assignee: string;
  approvedBy: string | null;
  approvedAt?: string | null;
  createdAt: string;
  pickedUpAt: string | null;
  deliveredAt: string | null;
  impact?: {
    shortBefore: number;
    shortAfter: number;
    setsSaved: number;
    // Backend-supplied before/after figures (when present the dashboard uses them as is).
    lastsBefore?: string;
    lastsAfter?: string;
    expiringBefore?: number;
    expiringAfter?: number;
  };
  /** Where the runner was last scanned (pick-up, lift checkpoint, delivery). */
  lastSeen?: string | null;
  lastSeenAt?: string | null;
  /** True when the backend says the run is past its time limit. */
  delayed?: boolean;
  /** Name of the optional mid-route checkpoint, e.g. "Level 3 lift". */
  checkpointName?: string | null;
  /** Decision checks and refused donors, shown with the recommendation. */
  checks?: { label: string; ok: boolean; detail: string }[];
  refused?: string[];
}

export interface VisionResult {
  count: number;
  confidence?: number; // 0..1, when the backend gives one
  expiry?: string; // expiry label read from the box, when the backend gives one
  model: string; // "claude-haiku-..." or "mock"
  note?: string;
}

export interface CountInput {
  id: string; // client-generated, makes retries idempotent
  wardId: WardId;
  qty: number;
  source: "ai" | "manual";
  aiCount: number | null;
  ts: string;
  deviceId: string;
}

export interface TaskEventInput {
  id: string; // client-generated, makes retries idempotent
  taskId: string;
  type: "pickup" | "checkpoint" | "deliver";
  ts: string; // original time on the phone, kept when synced late
  deviceId: string;
  scanSimulated: true;
  /** Real phone time when the scan was saved without signal, e.g. "11:14 PM". */
  offlineTime?: string;
}

export interface AuditEvent {
  ts: string;
  actor: string;
  text: string;
}

export interface ApproveInput {
  id: string; // client-generated, makes retries idempotent
  taskId: string;
  approvedBy: string;
  ts: string;
}

export type LiveMessage =
  | { type: "task.updated"; task: TransferTask }
  | { type: "ward.updated"; ward: Ward }
  | { type: "alert.created"; alert: Alert }
  | { type: "reset" };
