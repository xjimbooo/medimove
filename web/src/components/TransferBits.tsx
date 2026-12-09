import { CloudOff } from "lucide-react";
import { dateTime } from "@/lib/format";
import type { Transfer, TransferEvent, TransferState } from "@/lib/types";

const STATE_LABEL: Record<TransferState, string> = {
  proposed: "Suggested",
  requested: "Needs approval",
  approved: "Approved",
  in_transit: "In transit",
  delayed: "Delayed",
  last_seen: "Last seen",
  received: "Received",
  rejected: "Rejected",
  cancelled: "Cancelled",
};

export function TransferPill({ state }: { state: TransferState }) {
  return <span className={`pill tstate-${state}`}>{STATE_LABEL[state]}</span>;
}

const EVENT_LABEL: Record<string, string> = {
  requested: "Requested",
  proposed: "Suggested by MediMove",
  approved: "Approved",
  rejected: "Rejected",
  cancelled: "Cancelled",
  accepted: "Runner took the task",
  scan_out: "Scanned out",
  heartbeat: "Location update",
  scan_in: "Scanned in",
};

export function Timeline({ events }: { events: TransferEvent[] }) {
  return (
    <ol className="timeline">
      {events.map((e) => (
        <li key={e.id} className={`ev-${e.kind}`}>
          <span className="tl-time">{dateTime(e.occurred_at)}</span>
          <span>
            <strong>{EVENT_LABEL[e.kind] ?? e.kind}</strong>
            {e.zone && ` at ${e.zone}`} · {e.actor}
            {e.note && <span className="muted"> · “{e.note}”</span>}
            {e.synced_late && (
              <span className="synced-late" title={`Reached the server at ${dateTime(e.recorded_at)}`}>
                <CloudOff size={12} /> sent later from offline queue
              </span>
            )}
          </span>
        </li>
      ))}
    </ol>
  );
}

export function route(t: Transfer) {
  return `${t.from_name} → ${t.to_name}`;
}
