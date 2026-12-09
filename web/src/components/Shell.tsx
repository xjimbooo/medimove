"use client";

import {
  ArrowLeftRight,
  Bell,
  Boxes,
  BrainCircuit,
  MessageSquareText,
  FileSpreadsheet,
  CalendarClock,
  ClipboardCheck,
  RefreshCw,
  SlidersHorizontal,
  Smartphone,
  LayoutDashboard,
  type LucideIcon,
  PackagePlus,
  QrCode,
  ScrollText,
  Send,
  Syringe,
  Table2,
  Wrench,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { longDate } from "@/lib/format";
import { useLive } from "@/lib/live";
import { ROLES, type Role, useRole } from "@/lib/role";
import type { Alert } from "@/lib/types";
import { useApi } from "@/lib/useApi";

type NavItem = { href: string; label: string; icon: LucideIcon; roles?: Role[] };

// Pages arrive day by day (docs/PLAN.md section 7); each lists the roles that see it (none = everyone).
const STORE_ROLES: Role[] = ["storekeeper", "supervisor", "admin"];

const NAV: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/stock", label: "Stock", icon: Table2 },
  { href: "/catalogue", label: "Catalogue", icon: Boxes },
  { href: "/insights", label: "AI forecast", icon: BrainCircuit },
  { href: "/transfers", label: "Transfers", icon: ArrowLeftRight },
  { href: "/replenish", label: "Replenishment", icon: RefreshCw, roles: STORE_ROLES },
  { href: "/receiving", label: "Receiving", icon: PackagePlus, roles: STORE_ROLES },
  { href: "/issue", label: "Issue to ward", icon: Send, roles: STORE_ROLES },
  { href: "/use", label: "Record use", icon: Syringe, roles: ["nurse", "supervisor"] },
  { href: "/counts", label: "Stock counts", icon: ClipboardCheck, roles: ["nurse", "storekeeper", "supervisor", "admin"] },
  { href: "/expiry", label: "Expiry", icon: CalendarClock },
  { href: "/adjust", label: "Adjust / dispose", icon: Wrench, roles: STORE_ROLES },
  { href: "/par-levels", label: "Par levels", icon: SlidersHorizontal, roles: ["supervisor", "admin"] },
  { href: "/labels", label: "Shelf labels", icon: QrCode, roles: STORE_ROLES },
  { href: "/ledger", label: "Ledger", icon: ScrollText, roles: STORE_ROLES },
  { href: "/messages", label: "SMS", icon: MessageSquareText },
  { href: "/reports", label: "Reports", icon: FileSpreadsheet },
];

const TITLES: Record<string, string> = {
  "/dashboard": "Dashboard",
  "/stock": "Stock",
  "/catalogue": "Catalogue",
  "/transfers": "Transfers",
  "/replenish": "Replenishment",
  "/counts": "Stock counts",
  "/expiry": "Expiry",
  "/par-levels": "Par levels",
  "/alerts": "Alerts",
  "/insights": "AI forecast",
  "/messages": "SMS",
  "/reports": "Reports",
  "/receiving": "Receiving",
  "/issue": "Issue to ward",
  "/use": "Record use",
  "/adjust": "Adjust / dispose",
  "/labels": "Labels",
  "/ledger": "Stock ledger",
};

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { role, setRole } = useRole();
  const [today, setToday] = useState<string>("");
  useEffect(() => setToday(longDate(new Date())), []);

  const { connected } = useLive();
  // Phone screens are /m and /m/... (not every path starting with "m", like /messages).
  const phone = pathname === "/m" || pathname.startsWith("/m/");
  const alerts = useApi<Alert[]>(phone ? null : "/alerts");
  const nav = NAV.filter((n) => !n.roles || n.roles.includes(role));
  const title = TITLES[`/${pathname.split("/")[1]}`] ?? "MediMove";

  // Phone screens (/m/...) have their own full-screen layout.
  if (phone) return <>{children}</>;

  return (
    <div className="shell">
      <aside className="sidebar">
        <Link href="/dashboard" className="logo">
          <span className="logo-mark" aria-hidden />
          <span>MediMove</span>
        </Link>
        <nav>
          {nav.map(({ href, label, icon: Icon }) => (
            <Link key={href} href={href} className={pathname.startsWith(href) ? "nav-item active" : "nav-item"}>
              <Icon size={20} strokeWidth={1.8} />
              {label}
            </Link>
          ))}
        </nav>
        <Link href="/m" className="nav-item phone-link">
          <Smartphone size={20} strokeWidth={1.8} />
          Phone screens
        </Link>
        <p className="sidebar-note">Hospital IMS · demo data</p>
      </aside>

      <div className="content">
        <header className="topbar">
          <div>
            <h1>{title}</h1>
            <div className="topbar-date">
              {today}
              <span className={`pill ${connected ? "conn-live" : "conn-reconnecting"}`}>
                {connected ? "Live" : "Reconnecting…"}
              </span>
            </div>
          </div>
          <div className="topbar-right">
            <Link href="/alerts" className="bell" aria-label={`${alerts.data?.length ?? 0} open alerts`}>
              <Bell size={20} />
              {(alerts.data?.length ?? 0) > 0 && <span className="bell-dot">{alerts.data!.length}</span>}
            </Link>
            <label className="role-switch">
              <span className="avatar">{ROLES[role].initials}</span>
              <span className="role-text">
                <span className="role-person">{ROLES[role].person}</span>
                <select value={role} onChange={(e) => setRole(e.target.value as Role)} aria-label="Acting as">
                  {(Object.keys(ROLES) as Role[]).map((r) => (
                    <option key={r} value={r}>
                      {ROLES[r].label}
                    </option>
                  ))}
                </select>
              </span>
            </label>
          </div>
        </header>
        <div className="body">{children}</div>
      </div>
    </div>
  );
}
