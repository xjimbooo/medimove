import { time } from "@/lib/format";
import type { Transfer } from "@/lib/types";

export function TransferList({ transfers }: { transfers: Transfer[] }) {
  const shown = transfers.filter((t) => t.status !== "proposed");
  return (
    <section className="card">
      <h2>Transfers</h2>
      {shown.length === 0 ? (
        <p className="muted">No transfers yet.</p>
      ) : (
        <ul className="transfers">
          {shown.map((t) => (
            <li key={t.id}>
              <div className="transfer-head">
                <span>
                  {t.qty} sets · {t.from_name} → {t.to_name}
                </span>
                <span className={`pill state-${t.state}`}>{t.state_label}</span>
              </div>
              <div className="muted">{t.state_detail}</div>
              {t.kind === "rescue" && t.status !== "withdrawn" && t.status !== "rejected" && (
              <div className="steps">
                <Step label="Approved" at={t.approved_at} />
                <Step label="Scanned out" at={t.scanned_out_at} />
                <Step label="Scanned in" at={t.scanned_in_at} />
              </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Step({ label, at }: { label: string; at: string | null }) {
  return (
    <span className={at ? "step done" : "step"}>
      {label}
      {at ? ` ${time(at)}` : ""}
    </span>
  );
}
