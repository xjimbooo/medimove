import { time } from "@/lib/format";
import type { AuditEntry } from "@/lib/types";

export function AuditLog({ entries }: { entries: AuditEntry[] }) {
  return (
    <section className="card">
      <h2>Audit log</h2>
      <ol className="audit">
        {entries.map((e) => (
          <li key={e.id}>
            <span className="audit-time">{time(e.at)}</span>
            <span className="audit-actor">{e.actor}</span>
            <span>
              <strong>{e.action}.</strong> {e.detail}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
