"use client";

import { Boxes, LayoutDashboard, type LucideIcon, ScrollText, Table2 } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { longDate } from "@/lib/format";
import { ROLES, type Role, useRole } from "@/lib/role";

type NavItem = { href: string; label: string; icon: LucideIcon; roles?: Role[] };

// Pages arrive day by day (docs/PLAN.md section 7); each lists the roles that see it (none = everyone).
const NAV: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/stock", label: "Stock", icon: Table2 },
  { href: "/catalogue", label: "Catalogue", icon: Boxes },
  { href: "/ledger", label: "Ledger", icon: ScrollText, roles: ["supervisor", "storekeeper", "admin"] },
];

const TITLES: Record<string, string> = {
  "/dashboard": "Dashboard",
  "/stock": "Stock",
  "/catalogue": "Catalogue",
  "/ledger": "Stock ledger",
};

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { role, setRole } = useRole();
  const [today, setToday] = useState<string>("");
  useEffect(() => setToday(longDate(new Date())), []);

  const nav = NAV.filter((n) => !n.roles || n.roles.includes(role));
  const title = TITLES[`/${pathname.split("/")[1]}`] ?? "MediMove";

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
        <p className="sidebar-note">Hospital IMS · demo data</p>
      </aside>

      <div className="content">
        <header className="topbar">
          <div>
            <h1>{title}</h1>
            <div className="topbar-date">{today}</div>
          </div>
          <div className="topbar-right">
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
