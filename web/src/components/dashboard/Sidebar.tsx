"use client";

import {
  ArrowLeftRight,
  ClipboardList,
  LayoutDashboard,
  Leaf,
  Map,
  MessageSquareText,
  PlayCircle,
  SlidersHorizontal,
  Table2,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

// Each item jumps to a section of the dashboard (ids set in app/dashboard/page.tsx).
const NAV = [
  { id: "top", label: "Dashboard", icon: LayoutDashboard },
  { id: "stock", label: "Stock overview", icon: Table2 },
  { id: "map", label: "Live map", icon: Map },
  { id: "transfers", label: "Transfers", icon: ArrowLeftRight },
  { id: "impact", label: "ESG impact", icon: Leaf },
  { id: "audit", label: "Audit log", icon: ClipboardList },
  { id: "demo", label: "Demo story", icon: PlayCircle },
  { id: "controls", label: "Demo controls", icon: SlidersHorizontal },
  { id: "sms", label: "SMS", icon: MessageSquareText },
];

export function Sidebar() {
  const [active, setActive] = useState("top");

  return (
    <aside className="sidebar">
      <Link href="/" className="logo">
        <span className="logo-mark" aria-hidden />
        <span>MediMove</span>
      </Link>
      <nav>
        {NAV.map(({ id, label, icon: Icon }) => (
          <a
            key={id}
            href={`#${id}`}
            className={active === id ? "nav-item active" : "nav-item"}
            onClick={() => setActive(id)}
          >
            <Icon size={20} strokeWidth={1.8} />
            {label}
          </a>
        ))}
      </nav>
    </aside>
  );
}
