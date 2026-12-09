"use client";

import { CheckCircle2, CloudOff, MapPin, PackageCheck } from "lucide-react";
import { use, useCallback, useEffect, useState } from "react";
import { MobileFrame } from "@/components/MobileFrame";
import { Scanner } from "@/components/Scanner";
import { Timeline, TransferPill } from "@/components/TransferBits";
import { api } from "@/lib/api";
import { useLive } from "@/lib/live";
import { sendScan, useOutbox } from "@/lib/outbox";
import { ROLES, actorHeaders } from "@/lib/role";
import type { Transfer } from "@/lib/types";
import { useApi } from "@/lib/useApi";

const HEARTBEAT_MS = 30_000;

/** Demo: a shelf label that is not this transfer's source or destination. */
const DEMO_SHELVES = [
  { code: "WARD-A", name: "Ward A" },
  { code: "WARD-D", name: "Ward D" },
  { code: "ICU", name: "ICU" },
];
function wrongShelf(from: string, to: string) {
  const s = DEMO_SHELVES.find((x) => x.code !== from && x.code !== to)!;
  return { label: `Wrong shelf (${s.name})`, code: `MM:L:${s.code}` };
}

export default function RunnerTask({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const transferId = Number(id);
  const { connected } = useLive();
  const { queue, lift } = useOutbox();
  const transfer = useApi<Transfer>(`/transfers/${transferId}`);
  const [message, setMessage] = useState<{ kind: "ok" | "error" | "warn"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const t = transfer.data;

  // What this phone has done but not yet sent counts too: the runner shouldn't scan twice.
  const pending = queue.filter((q) => q.transferId === transferId).map((q) => q.body.kind);
  const pickedUp = t?.status === "in_transit" || t?.status === "received" || pending.includes("scan_out");
  const delivered = t?.status === "received" || pending.includes("scan_in");
  const online = connected && !lift;

  // While carrying, tell the dashboard every 30 s that the run is alive (only when there is signal).
  useEffect(() => {
    if (t?.status !== "in_transit" || delivered || !online) return;
    const beat = setInterval(() => {
      void sendScan(transferId, "runner", { kind: "heartbeat", zone: "On the move" });
    }, HEARTBEAT_MS);
    return () => clearInterval(beat);
  }, [t?.status, delivered, online, transferId]);

  const scan = useCallback(
    async (kind: "scan_out" | "scan_in", code: string | null) => {
      setBusy(true);
      setMessage(null);
      const res = await sendScan(transferId, "runner", { kind, code });
      setBusy(false);
      if (res.status === "failed") setMessage({ kind: "error", text: res.error });
      else if (res.status === "queued")
        setMessage({ kind: "warn", text: "No signal. Scan saved on this phone with its time; it will send by itself." });
      else setMessage({ kind: "ok", text: kind === "scan_out" ? "Picked up. Stock is now in transit." : "Delivered. Stock is on the ward." });
      transfer.reload();
    },
    [transferId, transfer],
  );

  const take = async () => {
    setBusy(true);
    try {
      await api(`/transfers/${transferId}/accept`, { method: "POST", headers: actorHeaders("runner") });
      transfer.reload();
    } catch (e) {
      setMessage({ kind: "error", text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  if (!t) {
    return (
      <MobileFrame title="Task" back="/m/runner">
        <p className="muted">{transfer.error ?? "Loading…"}</p>
      </MobileFrame>
    );
  }

  const mine = t.runner === ROLES.runner.person;

  return (
    <MobileFrame title={t.number} subtitle={`${t.from_name} → ${t.to_name}`} back="/m/runner">
      <section className="task-head">
        <div className="task-what">
          {t.qty} <span>{t.unit}</span>
        </div>
        <strong>{t.item_name}</strong>
        <TransferPill state={delivered && t.status !== "received" ? "received" : t.state} />
        <p className="muted">{t.state_detail}</p>
      </section>

      {message && <div className={`notice ${message.kind}`}>{message.text}</div>}

      {t.status === "approved" && !mine && !pickedUp && (
        <button className="big primary" disabled={busy || !online} onClick={take}>
          Take this task
        </button>
      )}

      {t.status === "approved" && mine && !pickedUp && (
        <section className="step">
          <h2>
            <MapPin size={18} /> 1. Pick up at {t.from_name}
          </h2>
          <p className="muted">Scan the shelf label at {t.from_name}, or a box label.</p>
          <Scanner
            busy={busy}
            onCode={(c) => scan("scan_out", c)}
            hints={[{ label: `Shelf label: ${t.from_name}`, code: `MM:L:${t.from_code}` }]}
          />
          <button className="link-btn small" disabled={busy} onClick={() => scan("scan_out", null)}>
            No label here? Confirm pick-up without scanning
          </button>
        </section>
      )}

      {pickedUp && !delivered && (
        <section className="step">
          <h2>
            <PackageCheck size={18} /> 2. Deliver to {t.to_name}
          </h2>
          {pending.includes("scan_out") && (
            <p className="pending-note">
              <CloudOff size={14} /> Pick-up saved on this phone, waiting for signal.
            </p>
          )}
          <p className="muted">Scan the shelf label at {t.to_name}.</p>
          <Scanner
            busy={busy}
            onCode={(c) => scan("scan_in", c)}
            hints={[
              { label: `Shelf label: ${t.to_name}`, code: `MM:L:${t.to_code}` },
              // A shelf that is neither end of this transfer, to show a wrong scan being refused.
              wrongShelf(t.from_code, t.to_code),
            ]}
          />
        </section>
      )}

      {delivered && (
        <section className="step done">
          <CheckCircle2 size={36} />
          <strong>Delivered to {t.to_name}</strong>
          {pending.includes("scan_in") && (
            <p className="pending-note">
              <CloudOff size={14} /> Saved on this phone; it will send when there is signal.
            </p>
          )}
        </section>
      )}

      {t.events && t.events.length > 0 && (
        <section className="phone-section">
          <h2>History</h2>
          <Timeline events={t.events} />
        </section>
      )}
    </MobileFrame>
  );
}
