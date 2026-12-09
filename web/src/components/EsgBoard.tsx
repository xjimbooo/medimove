"use client";

import { rm } from "@/lib/format";
import type { Esg } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export function EsgBoard() {
  const esg = useApi<Esg>("/esg");
  const e = esg.data;
  if (!e) return <p className="muted">{esg.error ?? "Loading…"}</p>;
  return (
    <>
      <div className="esg">
        <div className="esg-tile env">
          <div className="esg-label">Environmental</div>
          <div className="esg-num">{e.environmental.rescued_units}</div>
          <div>units rescued from expiry</div>
          <div className="muted small">
            {rm(e.environmental.rescued_value_rm)} · {e.environmental.rescued_kg} kg not thrown away
          </div>
          <div className="muted small">
            Still expiring unused: {e.environmental.expiring_unused_units} · disposed {rm(e.environmental.disposed_value_rm)}
          </div>
        </div>
        <div className="esg-tile soc">
          <div className="esg-label">Social</div>
          <div className="esg-num">
            {e.social.wards_covered} of {e.social.wards_total}
          </div>
          <div>wards covered to the 7 AM top-up</div>
          <div className="muted small">
            {e.social.shortages_avoided} shortage(s) avoided · {e.social.out_of_stock_now} out of stock now
          </div>
        </div>
        <div className="esg-tile gov">
          <div className="esg-label">Governance</div>
          <div className="esg-num">{e.governance.suggestions_decided}</div>
          <div>suggestions decided by a person</div>
          <div className="muted small">
            {e.governance.handovers_scanned} handovers scanned · {e.governance.audit_entries} audited actions
          </div>
          <div className={`small strong ${e.governance.ledger_mismatches === 0 ? "ok-text" : "bad"}`}>
            {e.governance.ledger_mismatches === 0 ? "✓ Ledger matches every balance" : `${e.governance.ledger_mismatches} ledger mismatches`}
          </div>
        </div>
      </div>
      <p className="muted small">{e.assumptions}</p>
    </>
  );
}
