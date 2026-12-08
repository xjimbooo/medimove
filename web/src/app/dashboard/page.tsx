"use client";

import Link from "next/link";
import { AlertBanner } from "@/components/dashboard/AlertBanner";
import { AuditLog } from "@/components/dashboard/AuditLog";
import { DemoControls } from "@/components/dashboard/DemoControls";
import { FloorMap } from "@/components/dashboard/FloorMap";
import { ImpactPanel } from "@/components/dashboard/ImpactPanel";
import { RecommendationCard } from "@/components/dashboard/RecommendationCard";
import { TransferList } from "@/components/dashboard/TransferList";
import { WardCard } from "@/components/dashboard/WardCard";
import { time } from "@/lib/format";
import { useDashboard } from "@/lib/useDashboard";

const CONNECTION_LABEL = { connecting: "Connecting…", live: "Live", reconnecting: "Reconnecting…" } as const;

export default function DashboardPage() {
  const { snap, connection, error, busy, run } = useDashboard();

  return (
    <div className="dash">
      <header className="dash-header">
        <div>
          <Link href="/" className="brand">
            MediMove
          </Link>
          <span className="muted"> · Supervisor dashboard{snap ? ` · ${snap.item}` : ""}</span>
        </div>
        <div className="header-right">
          {snap && <span className="clock">{time(snap.now)}</span>}
          <span className={`pill conn-${connection}`}>{CONNECTION_LABEL[connection]}</span>
        </div>
      </header>

      {error && <div className="error-bar">{error}</div>}

      {!snap ? (
        <p className="muted">Waiting for the API…</p>
      ) : (
        <>
          <AlertBanner alerts={snap.alerts} />
          <div className="dash-grid">
            <div className="col">
              <FloorMap wards={snap.wards} transfers={snap.transfers} now={snap.now} />
              <div className="wards">
                {snap.wards.map((w) => (
                  <WardCard key={w.id} ward={w} />
                ))}
              </div>
            </div>
            <div className="col">
              <RecommendationCard
                rec={snap.recommendation}
                busy={busy}
                onDecide={(id, d, note) => run({ path: `/transfers/${id}/${d}`, body: note ? { note } : undefined })}
              />
              <TransferList transfers={snap.transfers} />
              <ImpactPanel impact={snap.impact} />
            </div>
          </div>
          <div className="dash-grid bottom">
            <AuditLog entries={snap.audit} />
            <DemoControls snap={snap} busy={busy} run={run} />
          </div>
        </>
      )}
    </div>
  );
}
