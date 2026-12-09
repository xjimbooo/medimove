// Mirrors the JSON from GET /dashboard and the /ws "snapshot" messages (api/app/snapshot.py).
// Times are ISO strings in ward local time, without an offset.

export type Health = "ok" | "warn" | "critical";

export type Batch = { id: string; qty: number; expires_at: string; spare: number };

export type Ward = {
  id: string;
  name: string;
  kind: "store" | "ward";
  map_x: number;
  map_y: number;
  stock: number;
  usage_per_hour: number;
  usage_per_day: number;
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
  kind: "shortage" | "expiry";
  location_id: string;
  title: string;
  detail: string;
  action: string | null;
};

export type TransferStatus = "proposed" | "approved" | "rejected" | "in_transit" | "delivered";
export type TransferState =
  | "awaiting_approval"
  | "approved"
  | "rejected"
  | "in_transit"
  | "delayed"
  | "last_seen"
  | "confirmed";

export type Transfer = {
  id: number;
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
};
