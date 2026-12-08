import type { Alert } from "@/lib/types";

export function AlertBanner({ alerts }: { alerts: Alert[] }) {
  if (alerts.length === 0) {
    return <div className="alert-strip calm">All wards covered until their next delivery. No stock at risk of expiry.</div>;
  }
  return (
    <div className="alerts">
      {alerts.map((a) => (
        <div key={a.id} className={`alert ${a.kind}`}>
          <div className="alert-kind">{a.kind === "shortage" ? "Shortage risk" : "Expiry risk"}</div>
          <div className="alert-title">{a.title}</div>
          <div className="alert-detail">{a.detail}</div>
          {a.action && <div className="alert-action">{a.action}</div>}
        </div>
      ))}
    </div>
  );
}
