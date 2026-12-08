import { day, time } from "@/lib/format";
import type { Ward } from "@/lib/types";

const HEALTH_LABEL = { ok: "Covered", warn: "Expiry risk", critical: "Will run short" } as const;

export function WardCard({ ward }: { ward: Ward }) {
  if (ward.kind === "store") {
    return (
      <div className="card ward ok">
        <div className="ward-head">
          <h3>{ward.name}</h3>
          <span className="pill ok">Reserve</span>
        </div>
        <div className="ward-stock">
          <strong>{ward.stock}</strong> sets
        </div>
        <div className="muted">Used when no ward can safely give.</div>
      </div>
    );
  }

  const usage = ward.usage_per_hour >= 1 ? `${ward.usage_per_hour} an hour` : `${ward.usage_per_day} a day`;
  return (
    <div className={`card ward ${ward.health}`}>
      <div className="ward-head">
        <h3>{ward.name}</h3>
        <span className={`pill ${ward.health}`}>{HEALTH_LABEL[ward.health]}</span>
      </div>
      <div className="ward-stock">
        <strong>{ward.stock}</strong> sets · uses {usage}
      </div>
      <dl className="facts">
        <dt>Lasts until</dt>
        <dd className={ward.shortfall > 0 ? "bad" : undefined}>
          {ward.runs_out_at && ward.hours_left !== null && ward.hours_left >= 24
            ? day(ward.runs_out_at)
            : time(ward.runs_out_at)}
          {ward.hours_left !== null && (
            <span className="muted">
              {" "}
              · {ward.hours_left < 48 ? `${Math.round(ward.hours_left)} h` : `${Math.round(ward.hours_left / 24)} days`}
            </span>
          )}
        </dd>
        <dt>Next delivery</dt>
        <dd>{time(ward.next_delivery_at)}</dd>
        {ward.shortfall > 0 && (
          <>
            <dt>Short before delivery</dt>
            <dd className="bad">{ward.shortfall} sets</dd>
          </>
        )}
        {ward.expiring_unused > 0 && (
          <>
            <dt>Will expire unused</dt>
            <dd className="warn">
              {ward.expiring_unused} sets
              {(() => {
                const b = ward.batches.find((x) => x.spare > 0);
                return b ? ` (by ${day(b.expires_at)})` : "";
              })()}
            </dd>
          </>
        )}
        <dt>Last counted</dt>
        <dd>{time(ward.counted_at)}</dd>
      </dl>
    </div>
  );
}
