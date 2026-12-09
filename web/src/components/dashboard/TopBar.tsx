import { Bell, Search } from "lucide-react";
import type { Connection } from "@/lib/useDashboard";
import { longDate, time } from "@/lib/format";

const CONNECTION_LABEL = { connecting: "Connecting…", live: "Live", reconnecting: "Reconnecting…" } as const;

type Props = {
  now: string | null;
  alerts: number;
  connection: Connection;
  query: string;
  onQuery: (q: string) => void;
};

export function TopBar({ now, alerts, connection, query, onQuery }: Props) {
  return (
    <header className="topbar" id="top">
      <div>
        <h1>Supervisor Dashboard</h1>
        <div className="topbar-date">
          {now ? (
            <>
              Tonight, {longDate(now)} · <strong>{time(now)}</strong>
            </>
          ) : (
            "Waiting for the API…"
          )}
          <span className={`pill conn-${connection}`}>{CONNECTION_LABEL[connection]}</span>
        </div>
      </div>
      <div className="topbar-right">
        <label className="search">
          <Search size={18} />
          <input placeholder="Search wards" value={query} onChange={(e) => onQuery(e.target.value)} />
        </label>
        <a href="#alerts" className="bell" aria-label={`${alerts} alerts`}>
          <Bell size={20} />
          {alerts > 0 && <span className="bell-dot">{alerts}</span>}
        </a>
        <div className="user">
          <span className="avatar">NS</span>
          <span>Night supervisor</span>
        </div>
      </div>
    </header>
  );
}
