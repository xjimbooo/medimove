"use client";

import { CalendarClock, CircleSlash, ClipboardCheck, PackageX, ShoppingCart, TriangleAlert, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { dateTime } from "@/lib/format";
import type { Alert, AlertKind } from "@/lib/types";
import { useApi } from "@/lib/useApi";

const KIND: Record<AlertKind, { label: string; icon: LucideIcon; tone: string; href: string }> = {
  out: { label: "Out of stock", icon: CircleSlash, tone: "bad", href: "/replenish" },
  count_variance: { label: "Count to approve", icon: ClipboardCheck, tone: "bad", href: "/counts" },
  expired: { label: "Expired", icon: PackageX, tone: "bad", href: "/expiry" },
  low: { label: "Low stock", icon: TriangleAlert, tone: "warn", href: "/replenish" },
  reorder: { label: "Reorder", icon: ShoppingCart, tone: "warn", href: "/replenish" },
  expiring: { label: "Expiring", icon: CalendarClock, tone: "warn", href: "/expiry" },
};

export default function AlertsPage() {
  const alerts = useApi<Alert[]>("/alerts");
  const rows = alerts.data ?? [];

  return (
    <section className="panel">
      <h2>Open alerts ({rows.length})</h2>
      <p className="muted">Opened and closed automatically as stock changes. Each links to where you fix it.</p>
      {rows.length === 0 ? (
        <p className="muted">Nothing needs attention.</p>
      ) : (
        <ul className="alert-list">
          {rows.map((a) => {
            const k = KIND[a.kind];
            const Icon = k.icon;
            return (
              <li key={a.id} className={k.tone}>
                <Icon size={18} />
                <div>
                  <span className="alert-kind">{k.label}</span>
                  <div>{a.message}</div>
                  <span className="muted small">since {dateTime(a.opened_at)}</span>
                </div>
                <Link className="link" href={k.href}>
                  Fix →
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
