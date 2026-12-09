import { Check } from "lucide-react";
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
  // The transfer the story follows: the latest rescue that is still live (not rejected or replaced).
  const t: Transfer | undefined = snap.transfers.find(
    (x) => x.kind === "rescue" && x.status !== "rejected" && x.status !== "withdrawn",
  );
  const inLift = !!t && t.status === "in_transit" && !!t.last_seen_zone?.toLowerCase().includes("lift");

  const scenes: Scene[] = [
    {
      title: "The 4 AM problem",
      story: "Nurse Aina counts 40 sets on Ward B's shelf. Usage has jumped to 8 an hour.",
      button: "Spike Ward B",
      done: snap.transfers.some((x) => x.kind === "rescue"),
      ready: !snap.transfers.some((x) => x.kind === "rescue"),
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
          <p className="muted">
            Stands in for the nurse and runner phones. Figures are made up for the demo. Restart and time controls are in
            Demo Controls below.
          </p>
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
        <p className="demo-hint">
          Tip: press Skip 5 minutes in Demo Controls to show the signal gap on the map (last seen, not missing).
        </p>
      )}
    </section>
  );
}
