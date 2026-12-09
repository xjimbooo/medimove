import { CalendarClock, CircleCheck, Hourglass, TriangleAlert } from "lucide-react";
import type { Alert } from "@/lib/types";

export function AlertBanner({ alerts }: { alerts: Alert[] }) {
  return (
    <section className="card" id="alerts">
      <h2>Alerts</h2>
      {alerts.length === 0 ? (
        <div className="alert calm">
          <CircleCheck size={20} />
          <div>All wards covered until their next delivery. No stock at risk of expiry.</div>
        </div>
      ) : (
        <div className="alerts">
          {alerts.map((a) => (
            <div key={a.id} className={`alert ${a.kind}`}>
              {a.kind === "shortage" ? (
                <TriangleAlert size={20} />
              ) : a.kind === "delay" ? (
                <Hourglass size={20} />
              ) : (
                <CalendarClock size={20} />
              )}
              <div>
                <div className="alert-kind">
                  {a.kind === "shortage" ? "Shortage risk" : a.kind === "delay" ? "Delayed transfer" : "Expiry risk"}
                </div>
                <div className="alert-title">{a.title}</div>
                <div className="alert-detail">{a.detail}</div>
                {a.action && <div className="alert-action">{a.action}</div>}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
