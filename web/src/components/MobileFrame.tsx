"use client";

import { ArrowLeft, CloudOff, CloudUpload, Wifi, WifiOff } from "lucide-react";
import Link from "next/link";
import { useLive } from "@/lib/live";
import { useOutbox } from "@/lib/outbox";

type Props = { title: string; subtitle?: string; back?: string; children: React.ReactNode };

/** Full-screen phone layout: header with signal state, Lift mode and the offline queue. */
export function MobileFrame({ title, subtitle, back, children }: Props) {
  const { connected } = useLive();
  const { queue, lift, setLift, failed, clearFailed } = useOutbox();
  const signal = connected && !lift;

  return (
    <div className="phone">
      <header className="phone-head">
        {back ? (
          <Link href={back} className="phone-back" aria-label="Back">
            <ArrowLeft size={20} />
          </Link>
        ) : (
          <span className="logo-mark small" aria-hidden />
        )}
        <div className="phone-title">
          <strong>{title}</strong>
          {subtitle && <span>{subtitle}</span>}
        </div>
        <span className={`signal ${signal ? "on" : "off"}`} title={signal ? "Online" : "No signal"}>
          {signal ? <Wifi size={18} /> : <WifiOff size={18} />}
        </span>
      </header>

      <div className="phone-bar">
        <label className="lift-toggle">
          <input type="checkbox" checked={lift} onChange={(e) => setLift(e.target.checked)} />
          <span>Lift mode (no signal)</span>
        </label>
        {queue.length > 0 && (
          <span className="queued">
            {lift ? <CloudOff size={14} /> : <CloudUpload size={14} />} {queue.length} scan{queue.length > 1 ? "s" : ""} waiting
            to send
          </span>
        )}
      </div>

      {failed.length > 0 && (
        <div className="notice error phone-failed">
          <div className="notice-body">
            {failed.map((f, i) => (
              <div key={i}>A saved scan was refused when it was sent: {f.error}</div>
            ))}
          </div>
          <button className="icon-btn plain" onClick={clearFailed} aria-label="Dismiss">
            ×
          </button>
        </div>
      )}

      <main className="phone-body">{children}</main>
    </div>
  );
}
