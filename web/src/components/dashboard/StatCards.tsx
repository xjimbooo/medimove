import { ArrowLeftRight, Boxes, CalendarClock, TriangleAlert } from "lucide-react";
import type { Snapshot } from "@/lib/types";

export function StatCards({ snap }: { snap: Snapshot }) {
  const wards = snap.wards.filter((w) => w.kind === "ward");
  const store = snap.wards.find((w) => w.kind === "store");
  const short = wards.filter((w) => w.shortfall > 0);
  const expiring = wards.reduce((s, w) => s + w.expiring_unused, 0);
  const active = snap.transfers.filter(
    (t) => t.kind === "rescue" && (t.status === "approved" || t.status === "in_transit"),
  );

  const cards = [
    {
      tone: "teal",
      icon: Boxes,
      title: "Stock in wards",
      caption: store ? `${snap.item} on ward shelves · ${store.stock} more in the central store` : `${snap.item} on ward shelves`,
      value: wards.reduce((s, w) => s + w.stock, 0),
    },
    {
      tone: "red",
      icon: TriangleAlert,
      title: "Shortage risk",
      caption: short.length ? `${short.map((w) => w.name).join(", ")} will run out before delivery` : "Wards that run out before delivery",
      value: short.length,
    },
    {
      tone: "amber",
      icon: CalendarClock,
      title: "Expiring unused",
      caption: "Sets that will expire before the ward can use them",
      value: expiring,
    },
    {
      tone: "blue",
      icon: ArrowLeftRight,
      title: "Active transfers",
      caption: active.length ? active.map((t) => `${t.from_name} → ${t.to_name}: ${t.state_label}`).join(" · ") : "Approved or on the way",
      value: active.length,
    },
  ];

  return (
    <div className="stats">
      {cards.map(({ tone, icon: Icon, title, caption, value }) => (
        <div key={title} className="stat">
          <div className="stat-head">
            <span className={`stat-icon ${tone}`}>
              <Icon size={22} strokeWidth={1.8} />
            </span>
            <h3>{title}</h3>
          </div>
          <p className="stat-caption">{caption}</p>
          <div className={`stat-value ${value > 0 && tone !== "teal" ? tone : ""}`}>{value}</div>
        </div>
      ))}
    </div>
  );
}
