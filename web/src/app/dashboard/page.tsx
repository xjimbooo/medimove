"use client";

import { useState } from "react";
import { AlertBanner } from "@/components/dashboard/AlertBanner";
import { AuditLog } from "@/components/dashboard/AuditLog";
import { DemoControls } from "@/components/dashboard/DemoControls";
import { DemoScenarios } from "@/components/dashboard/DemoScenarios";
import { SmsPanel } from "@/components/dashboard/SmsPanel";
import { FloorMap } from "@/components/dashboard/FloorMap";
import { ImpactPanel } from "@/components/dashboard/ImpactPanel";
import { RecommendationCard } from "@/components/dashboard/RecommendationCard";
import { Sidebar } from "@/components/dashboard/Sidebar";
import { StatCards } from "@/components/dashboard/StatCards";
import { StockTable } from "@/components/dashboard/StockTable";
import { TopBar } from "@/components/dashboard/TopBar";
import { TransferList } from "@/components/dashboard/TransferList";
import { useDashboard } from "@/lib/useDashboard";

export default function DashboardPage() {
  const { snap, connection, error, clearError, busy, run } = useDashboard();
  const [query, setQuery] = useState("");

  return (
    <div className="shell">
      <Sidebar />
      <div className="content">
        <TopBar
          now={snap?.now ?? null}
          alerts={snap?.alerts.length ?? 0}
          connection={connection}
          query={query}
          onQuery={setQuery}
        />
        <div className="body">
          {error && (
            <div className="toast" role="alert">
              <span>{error}</span>
              <button className="icon-btn" aria-label="Dismiss" onClick={clearError}>
                ×
              </button>
            </div>
          )}
          {!snap ? (
            <p className="muted">Waiting for the API…</p>
          ) : (
            <>
              <StatCards snap={snap} />

              <div className="row two">
                <RecommendationCard
                  key={snap.recommendation?.id ?? "none"}
                  rec={snap.recommendation}
                  busy={busy}
                  onDecide={(id, d, note) =>
                    run({ path: `/transfers/${id}/${d}`, body: note ? { note } : undefined })
                  }
                />
                <AlertBanner alerts={snap.alerts} />
              </div>

              <StockTable wards={snap.wards} item={snap.item} query={query} onQuery={setQuery} />

              <div className="row two">
                <div id="map">
                  <FloorMap wards={snap.wards} transfers={snap.transfers} now={snap.now} />
                </div>
                <div id="transfers">
                  <TransferList transfers={snap.transfers} />
                </div>
              </div>

              <div className="row two">
                <div id="impact">
                  <ImpactPanel impact={snap.impact} />
                </div>
                <div id="audit">
                  <AuditLog entries={snap.audit} />
                </div>
              </div>

              <DemoControls snap={snap} busy={busy} run={run} />

              <div className="row two">
                <DemoScenarios snap={snap} busy={busy} run={run} />
                <SmsPanel messages={snap.sms} />
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
