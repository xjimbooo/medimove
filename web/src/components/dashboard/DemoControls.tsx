import { Check, Clock, RotateCcw } from "lucide-react";
import type { Snapshot, Transfer } from "@/lib/types";

type Step = { path: string; body?: unknown };
type Props = { snap: Snapshot; busy: boolean; run: (...steps: Step[]) => void };

type Scene = {
  title: string;
  story: string;
  button: string;
  done: boolean;
  ready: boolean;
  steps: Step[];
};

/**
 * The demo storyline, one scene per button. Stands in for the nurse and runner phones until
 * those screens exist; scans go through the same POST /scans the runner phone will use.
 */
export function DemoControls({ snap, busy, run }: Props) {
  // The transfer the story follows: the latest one that wasn't rejected.
  const t: Transfer | undefined = snap.transfers.find((x) => x.status !== "rejected");
  const inLift = !!t && t.status === "in_transit" && !!t.last_seen_zone?.toLowerCase().includes("lift");

  const scenes: Scene[] = [
    {
      title: "The 4 AM problem",
      story: "Nurse Aina counts 40 sets on Ward B's shelf. Usage has jumped to 8 an hour.",
      button: "Spike Ward B",
      done: snap.transfers.length > 0,
      ready: snap.transfers.length === 0,
      steps: [{ path: "/demo/spike" }],
    },
    {
      title: "The smart choice",
      story: `MediMove proposes ${t ? `${t.qty} sets from ${t.from_name}` : "a transfer"}. The supervisor approves.`,
      button: "Approve",
      done: !!t?.approved_at,
      ready: t?.status === "proposed",
      steps: t ? [{ path: `/transfers/${t.id}/approve` }] : [],
    },
    {
      title: "The rescue run",
      story: `Runner Ravi takes the task and scans the box out at ${t?.from_name ?? "the donor ward"}.`,
      button: `Scan out at ${t?.from_name ?? "donor"}`,
      done: !!t?.scanned_out_at,
      ready: t?.status === "approved",
      steps: t
        ? [
            { path: "/demo/advance", body: { minutes: 7 } },
            { path: "/scans", body: { transfer_id: t.id, kind: "out", zone: t.from_name } },
          ]
        : [],
    },
    {
      title: "The lift",
      story: "Ravi steps into the lift and the signal drops. The dashboard shows last seen, not missing.",
      button: "Enter the lift",
      done: inLift || !!t?.scanned_in_at,
      ready: t?.status === "in_transit" && !inLift,
      steps: t
        ? [
            { path: "/demo/advance", body: { minutes: 4 } },
            { path: "/demo/heartbeat", body: { transfer_id: t.id, zone: "Level 3 lift" } },
          ]
        : [],
    },
    {
      title: "Dawn",
      story: `Ravi reconnects and scans in at ${t?.to_name ?? "the ward"}. Both forecasts update.`,
      button: `Scan in at ${t?.to_name ?? "ward"}`,
      done: !!t?.scanned_in_at,
      ready: t?.status === "in_transit",
      steps: t
        ? [
            { path: "/demo/advance", body: { minutes: 1 } },
            { path: "/scans", body: { transfer_id: t.id, kind: "in", zone: t.to_name } },
          ]
        : [],
    },
  ];
  const current = scenes.findIndex((s) => !s.done);

  return (
    <section className="panel demo" id="demo">
      <div className="panel-head">
        <div>
          <h2>Demo Story</h2>
          <p className="muted">Stands in for the nurse and runner phones. Figures are made up for the demo.</p>
        </div>
        <div className="panel-tools">
          <button disabled={busy} onClick={() => run({ path: "/demo/advance", body: { minutes: 10 } })}>
            <Clock size={16} /> +10 min
          </button>
          <button disabled={busy} onClick={() => run({ path: "/demo/reset" })}>
            <RotateCcw size={16} /> Reset
          </button>
        </div>
      </div>
      <ol className="scenes">
        {scenes.map((s, i) => (
          <li key={s.title} className={s.done ? "scene done" : i === current ? "scene current" : "scene"}>
            <div className="scene-num">{s.done ? <Check size={16} /> : i + 1}</div>
            <div className="scene-title">{s.title}</div>
            <p className="scene-story">{s.story}</p>
            <button
              className={i === current ? "primary" : undefined}
              disabled={busy || !s.ready}
              onClick={() => run(...s.steps)}
            >
              {s.button}
            </button>
          </li>
        ))}
      </ol>
      {inLift && t?.state !== "last_seen" && (
        <p className="demo-hint">Tip: after entering the lift, press +10 min to show the signal gap on the map.</p>
      )}
    </section>
  );
}
