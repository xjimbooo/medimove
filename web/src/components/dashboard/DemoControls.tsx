import type { Snapshot } from "@/lib/types";

type Step = { path: string; body?: unknown };
type Props = { snap: Snapshot; busy: boolean; run: (...steps: Step[]) => void };

/**
 * Stands in for the nurse and runner phones until those screens exist.
 * Scans go through the same POST /scans the runner phone will use.
 */
export function DemoControls({ snap, busy, run }: Props) {
  const approved = snap.transfers.find((t) => t.status === "approved");
  const moving = snap.transfers.find((t) => t.status === "in_transit");
  const started = snap.transfers.length > 0;

  return (
    <section className="card demo">
      <h2>
        Demo controls <span className="muted small">stand-in for the phones</span>
      </h2>
      <div className="demo-buttons">
        <button disabled={busy} onClick={() => run({ path: "/demo/reset" })}>
          Reset
        </button>
        <button disabled={busy || started} onClick={() => run({ path: "/demo/spike" })}>
          1. Spike Ward B
        </button>
        <button
          disabled={busy || !approved}
          onClick={() =>
            approved &&
            run(
              { path: "/demo/advance", body: { minutes: 7 } },
              { path: "/scans", body: { transfer_id: approved.id, kind: "out", zone: approved.from_name } },
            )
          }
        >
          2. Scan out at {approved?.from_name ?? "donor"}
        </button>
        <button
          disabled={busy || !moving}
          onClick={() =>
            moving &&
            run(
              { path: "/demo/advance", body: { minutes: 4 } },
              { path: "/demo/heartbeat", body: { transfer_id: moving.id, zone: "Level 3 lift" } },
            )
          }
        >
          3. Enter the lift
        </button>
        <button disabled={busy} onClick={() => run({ path: "/demo/advance", body: { minutes: 10 } })}>
          +10 min
        </button>
        <button
          disabled={busy || !moving}
          onClick={() =>
            moving &&
            run(
              { path: "/demo/advance", body: { minutes: 1 } },
              { path: "/scans", body: { transfer_id: moving.id, kind: "in", zone: moving.to_name } },
            )
          }
        >
          4. Scan in at {moving?.to_name ?? "ward"}
        </button>
      </div>
    </section>
  );
}
