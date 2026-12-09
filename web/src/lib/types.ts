// Shapes returned by the API (api/app/main.py, api/app/stock.py).

export type StockStatus = "out" | "expired" | "low" | "expiring" | "overstock" | "good";

export type Location = {
  id: number;
  code: string;
  name: string;
  kind: "store" | "ward" | "theatre" | "icu" | "emergency";
  map_x: number;
  map_y: number;
};

export type Summary = {
  items: number;
  locations: number;
  stock_value_rm: number;
  expired_value_rm: number;
  status_counts: Record<StockStatus, number>;
  expiring_days: number;
};

export type BatchQty = {
  batch_id: number;
  lot_number: string;
  expires_on: string;
  qty: number;
  days_to_expiry: number;
};

/** One item at one location. */
export type StockRow = {
  location_id: number;
  location_code: string;
  location_name: string;
  location_kind: Location["kind"];
  item_id: number;
  sku: string;
  item_name: string;
  category: string;
  unit: string;
  qty: number;
  expired_qty: number;
  expiring_qty: number;
  min_qty: number | null;
  par_qty: number | null;
  max_qty: number | null;
  typical_daily_use: number | null;
  days_of_stock: number | null;
  status: StockStatus;
  value_rm: number;
  batches: BatchQty[];
};

export type CatalogueItem = {
  id: number;
  sku: string;
  name: string;
  category: string;
  unit: string;
  pack_size: number;
  unit_cost: number;
  barcode: string | null;
  supplier: string | null;
  store_qty: number;
  ward_qty: number;
  expired_qty: number;
  short_locations: number;
  expiring_locations: number;
  next_expiry: string | null;
  status: StockStatus;
};

export type ItemDetail = Omit<
  CatalogueItem,
  "store_qty" | "ward_qty" | "expired_qty" | "short_locations" | "expiring_locations" | "next_expiry" | "status"
> & { locations: StockRow[] };

export type Supplier = { id: number; name: string; phone: string | null; email: string | null; lead_time_days: number };

export type ReceiptLine = {
  batch_id: number;
  item_id: number;
  sku: string;
  item_name: string;
  unit: string;
  lot_number: string;
  expires_on: string;
  qty: number;
};

export type Receipt = {
  id: number;
  number: string;
  supplier: string;
  location: string;
  reference: string | null;
  received_by: string;
  received_at: string;
  lines: ReceiptLine[];
  warnings?: string[];
};

export type TransferStatus = "proposed" | "requested" | "approved" | "in_transit" | "received" | "rejected" | "cancelled";
/** Status plus what in-transit runs really look like now. */
export type TransferState = TransferStatus | "delayed" | "last_seen";

export type TransferEvent = {
  id: number;
  kind: string;
  zone: string | null;
  note: string | null;
  actor: string;
  occurred_at: string;
  recorded_at: string;
  /** Sent from a phone's offline queue well after it happened. */
  synced_late: boolean;
};

export type Transfer = {
  id: number;
  number: string;
  kind: "request" | "top_up" | "rescue" | "planned";
  status: TransferStatus;
  state: TransferState;
  state_detail: string;
  item_id: number;
  sku: string;
  item_name: string;
  unit: string;
  qty: number;
  from_id: number;
  from_code: string;
  from_name: string;
  to_id: number;
  to_code: string;
  to_name: string;
  reason: string | null;
  requested_by: string;
  requested_at: string;
  decided_by: string | null;
  decided_at: string | null;
  decision_note: string | null;
  runner: string | null;
  expected_minutes: number;
  scanned_out_at: string | null;
  received_at: string | null;
  last_seen_zone: string | null;
  last_seen_at: string | null;
  events?: TransferEvent[];
  /** MediMove suggestions: why, who was ruled out, the donor check. */
  details: SuggestionDetails | null;
  expiry_rescue: number;
};

export type MovementBrief = { id: number; kind: string; batch_id: number; qty: number; from: string | null; to: string | null };

export type MovementRow = {
  id: number;
  kind: string;
  sku: string;
  item_name: string;
  lot_number: string;
  qty: number;
  from: string | null;
  to: string | null;
  reason: string | null;
  reference: string | null;
  actor: string;
  occurred_at: string;
};

// ---- Day 4: replenishment, purchase orders, counts, alerts, expiry

export type TopUpSuggestion = {
  location_id: number;
  location_name: string;
  item_id: number;
  sku: string;
  item_name: string;
  unit: string;
  on_shelf: number;
  min_qty: number;
  par_qty: number;
  incoming: number;
  qty: number;
  /** Below min (counting what is already on its way). */
  urgent: boolean;
  /** The store can't send the full amount. */
  store_short: boolean;
};

export type ReorderSuggestion = {
  item_id: number;
  sku: string;
  item_name: string;
  unit: string;
  supplier_id: number | null;
  supplier_name: string | null;
  lead_time_days: number | null;
  daily_use: number;
  in_store: number;
  on_order: number;
  days_covered: number | null;
  reorder_point: number;
  qty: number;
  unit_cost: number;
  value_rm: number;
};

export type POStatus = "draft" | "sent" | "partly_received" | "received" | "cancelled";

export type PurchaseOrder = {
  id: number;
  number: string;
  status: POStatus;
  supplier_id: number;
  supplier_name: string;
  note: string | null;
  created_by: string;
  created_at: string;
  sent_at: string | null;
  expected_on: string | null;
  value_rm: number;
  lines: { id: number; item_id: number; sku: string; item_name: string; unit: string; qty_ordered: number; qty_received: number; unit_cost: number }[];
};

export type CountStatus = "open" | "submitted" | "approved" | "rejected";

export type CountLine = {
  id: number;
  item_id: number;
  sku: string;
  item_name: string;
  unit: string;
  batch_id: number;
  lot_number: string;
  expires_on: string;
  expected_qty: number;
  counted_qty: number | null;
  difference: number | null;
  value_rm: number;
  within_tolerance: boolean | null;
};

export type StockCount = {
  id: number;
  number: string;
  status: CountStatus;
  location_id: number;
  location_name: string;
  started_by: string;
  started_at: string;
  submitted_by: string | null;
  submitted_at: string | null;
  decided_by: string | null;
  decided_at: string | null;
  note: string | null;
  counted: number;
  lines_total: number;
  difference_value_rm: number;
  lines?: CountLine[];
};

export type AlertKind = "out" | "low" | "expiring" | "expired" | "count_variance" | "reorder";

export type Alert = {
  id: number;
  kind: AlertKind;
  location_id: number | null;
  item_id: number | null;
  message: string;
  opened_at: string;
  resolved_at: string | null;
};

export type ExpiryLot = {
  location_id: number;
  location_name: string;
  item_id: number;
  sku: string;
  item_name: string;
  unit: string;
  batch_id: number;
  lot_number: string;
  expires_on: string;
  days_to_expiry: number;
  qty: number;
  value_rm: number;
};

export type ParLevelRow = {
  id: number;
  location_id: number;
  location_name: string;
  item_id: number;
  sku: string;
  item_name: string;
  unit: string;
  min_qty: number;
  par_qty: number;
  max_qty: number;
  typical_daily_use: number;
};

// ---- Day 5: forecast, insights, suggestions, simulated SMS

export type ForecastMethod = "ai" | "simple";

export type ModelInfo = {
  mode: ForecastMethod;
  model_mae: number;
  simple_mae: number;
  improvement_pct: number | null;
  series: number;
  train_rows: number;
  test_days: number;
  history_days: number;
  simulated: boolean;
};

export type OutlookRow = {
  location_id: number;
  location_name: string;
  item_id: number;
  sku: string;
  item_name: string;
  unit: string;
  stock: number;
  incoming: number;
  min_qty: number | null;
  rate_per_hour: number;
  daily_rate: number;
  hours_to_topup: number;
  need: number;
  shortfall: number;
  runs_out_at: string | null;
  expiring_unused: number;
  /** Use in the last 6 hours compared with usual (1 = usual). */
  surge: number | null;
  method: ForecastMethod;
  batches: { batch_id: number; lot_number: string; expires_on: string; qty: number; spare: number }[];
};

export type Insights = { method: ForecastMethod; next_topup: string; rows: OutlookRow[]; model: ModelInfo };

export type SuggestionDetails = { reasons: string[]; donor_check: string; ruled_out: string[]; lot: string | null; method: ForecastMethod };

export type Sms = { id: number; to_role: string; to_name: string; to_number: string; body: string; sent_at: string };

// ---- Day 6: demo, ESG, reports

export type DemoState = { story_id: string; now: string; offset_minutes: number; demo_time: boolean; forecast_mode: ForecastMethod };

export type Esg = {
  environmental: {
    rescued_units: number;
    rescued_value_rm: number;
    rescued_kg: number;
    disposed_units: number;
    disposed_value_rm: number;
    expiring_unused_units: number;
  };
  social: { shortages_avoided: number; wards_covered: number; wards_total: number; out_of_stock_now: number };
  governance: {
    suggestions_decided: number;
    suggestions_approved: number;
    handovers_scanned: number;
    audit_entries: number;
    ledger_mismatches: number;
  };
  assumptions: string;
};
