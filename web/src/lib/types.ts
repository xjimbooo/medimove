// Mirrors the JSON from GET /dashboard and the /ws "snapshot" messages (api/app/snapshot.py).
// Times are ISO strings in ward local time, without an offset.

export type Health = "ok" | "warn" | "critical";

export type Batch = { id: string; qty: number; expires_at: string; spare: number };

export type Ward = {
  id: string;
  name: string;
  kind: "store" | "ward" | "theatre";
  map_x: number;
  map_y: number;
  stock: number;
  usage_per_hour: number;
  usage_per_day: number;
  typical_per_hour: number;
  /** Average sets an hour the AI forecast expects until the next delivery; null with the simple rule. */
  forecast_per_hour: number | null;
  safe_min: number;
  counted_at: string;
  next_delivery_at: string;
  runs_out_at: string | null;
  hours_left: number | null;
  shortfall: number;
  expiring_unused: number;
  health: Health;
  batches: Batch[];
};

export type Alert = {
  id: string;
  kind: "shortage" | "expiry" | "delay";
  location_id: string;
  title: string;
  detail: string;
  action: string | null;
};

export type TransferStatus = "proposed" | "approved" | "rejected" | "withdrawn" | "in_transit" | "delivered";
export type TransferState =
  | "awaiting_approval"
  | "approved"
  | "rejected"
  | "withdrawn"
  | "in_transit"
  | "delayed"
  | "last_seen"
  | "confirmed"
  | "planned";

export type Transfer = {
  id: number;
  /** rescue: proposed by MediMove and approved by a supervisor. planned: a scheduled move (theatre). */
  kind: "rescue" | "planned";
  /** Why other wards couldn't give, e.g. "Ward C can't give 24: it needs about 122 of its 120 sets…". */
  ruled_out: string[];
  withdrawn_reason: string | null;
  from_id: string;
  from_name: string;
  to_id: string;
  to_name: string;
  batch_id: string | null;
  qty: number;
  status: TransferStatus;
  state: TransferState;
  state_label: string;
  state_detail: string;
  delayed: boolean;
  explanation: string;
  reasons: string[];
  donor_check: string;
  expiry_rescue: number;
  created_at: string;
  approved_at: string | null;
  scanned_out_at: string | null;
  scanned_in_at: string | null;
  last_seen_zone: string | null;
  last_seen_at: string | null;
};

export type Impact = {
  environmental: { sets_rescued: number; kg_saved: number; rm_saved: number };
  social: { wards_covered: number; wards_total: number };
  governance: { approved: number; handovers_scanned: number; handovers_expected: number };
  comparison: { measure: string; before: string; after: string }[];
  assumptions: string;
};

export type AuditEntry = { id: number; at: string; actor: string; action: string; detail: string };

/** Simulated SMS: stored and shown, never actually sent. */
export type Sms = { id: number; at: string; to_name: string; to_number: string; body: string };

export type ForecastMode = "ai" | "simple";

export type DemoState = {
  forecast_mode: ForecastMode;
  busy: string[];
  bulk_done: boolean;
  busy_options: Record<string, string>;
  /** Average error in sets per hour on held-out simulated days. */
  model: { model_mae: number; simple_mae: number; train_rows: number; history_days: number; test_days: number };
};

export type Snapshot = {
  /** Build time in microseconds; newer snapshots have a larger rev. */
  rev: number;
  now: string;
  item: string;
  wards: Ward[];
  alerts: Alert[];
  recommendation: Transfer | null;
  transfers: Transfer[];
  impact: Impact;
  audit: AuditEntry[];
  sms: Sms[];
  demo: DemoState;
};
