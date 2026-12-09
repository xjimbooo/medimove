"use client";

import { Check, Clock, PlayCircle, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Notice } from "@/components/Notice";
import { useRole } from "@/lib/role";
import type { DemoState, Transfer } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

type Step = {
  title: string;
  story: string;
  button: string;
  done: boolean;
  ready: boolean;
  optional?: boolean;
  run: () => Promise<unknown>;
};

/**
 * The 3-minute demo, one button per scene. Every button goes through the real API: the same ledger,
 * rules and suggestions the rest of MediMove uses. Supervisor or admin only.
 */
export function DemoPanel() {
  const { role } = useRole();
  const demo = useApi<DemoState>("/demo");
  const transfers = useApi<Transfer[]>("/transfers");
  const { post, busy, error, clearError } = useAction();
  const [restarting, setRestarting] = useState(false);
  if (role !== "supervisor" && role !== "admin") return null;

  // The story's transfer: the latest MediMove suggestion for Ward B's IV sets that is still alive.
  const story = (transfers.data ?? []).find(
    (t) => t.kind === "rescue" && t.to_code === "WARD-B" && t.sku === "IV-001" && !["cancelled", "rejected"].includes(t.status),
  );
  const withdrawn = (transfers.data ?? []).find(
    (t) => t.kind === "rescue" && t.to_code === "WARD-B" && t.sku === "IV-001" && t.status === "cancelled",
  );
  const spiked = !!story || !!withdrawn;
  const runner = (step: string) => post("/demo/runner", { transfer_id: story!.id, step });

  const steps: Step[] = [
    {
      title: "The 4 AM problem",
      story: "Nurse Aina's busy evening: Ward B used 30 IV sets in 3 hours. MediMove sees it run out before the 7 AM top-up.",
      button: "Ward B gets busy",
      done: spiked,
      ready: !spiked,
      run: () => post("/demo/spike", {}),
    },
    {
      title: "The hidden surplus",
      story: story
        ? `MediMove suggests ${story.qty} sets from ${story.from_name}${story.expiry_rescue ? `, rescuing ${story.expiry_rescue} from expiry` : ""}.`
        : "MediMove finds a ward with IV sets that will expire unused.",
      button: "Optional: make Ward C busy",
      optional: true,
      done: !!withdrawn,
      ready: story?.status === "proposed" && story.from_code === "WARD-C",
      run: () => post("/demo/busy", { location_code: "WARD-C" }),
    },
    {
      title: "The smart choice",
      story: "The supervisor reads why, checks the donor stays safe, and approves. Ravi gets an SMS.",
      button: "Approve",
      done: !!story && story.status !== "proposed",
      ready: story?.status === "proposed",
      run: () => post(`/transfers/${story!.id}/approve`, { note: "Approved in demo" }),
    },
    {
      title: "The rescue run",
      story: "Ravi scans out at the donor ward, then the lift: no signal, shown as last seen, never lost.",
      button: story?.status === "in_transit" ? "Into the lift" : "Scan out",
      done: !!story && (story.status === "received" || story.last_seen_zone?.includes("Lift") === true),
      ready: story?.status === "approved" || story?.status === "in_transit",
      run: () => runner(story?.status === "in_transit" ? "lift" : "scan_out"),
    },
    {
      title: "Dawn",
      story: "Ravi scans in at Ward B. Both forecasts update; the scoreboard counts the rescue.",
      button: "Scan in at Ward B",
      done: story?.status === "received",
      ready: story?.status === "in_transit",
      run: () => runner("scan_in"),
    },
  ];
  // The next main step is highlighted; the optional twist never is.
  const current = steps.findIndex((s) => s.ready && !s.done && !s.optional);
  const time = demo.data ? new Date(demo.data.now).toLocaleTimeString("en-GB", { hour: "numeric", minute: "2-digit", hour12: true }) : "";

  const restart = async () => {
    setRestarting(true);
    await post("/demo/restart", {});
    setRestarting(false);
  };

  return (
    <section className="panel demo" id="demo">
      <div className="panel-head">
        <div>
          <h2>
            <PlayCircle size={20} /> Demo story
          </h2>
          <p className="muted">
            {demo.data?.demo_time ? `Demo clock: ${time}. ` : ""}Each button uses the real ledger and rules. Figures are made
            up for the demo.
          </p>
        </div>
        <div className="panel-tools">
          <button disabled={busy} onClick={() => post("/demo/advance", { minutes: 10 })}>
            <Clock size={16} /> +10 min
          </button>
          {story?.status === "in_transit" && (
            <button disabled={busy} onClick={() => post("/demo/delay", { transfer_id: story.id })}>
              Make the run late
            </button>
          )}
          <button disabled={busy} onClick={restart}>
            <RotateCcw size={16} /> {restarting ? "Restarting… (about 30 s)" : "Restart story at 11 PM"}
          </button>
        </div>
      </div>
      {error && <Notice kind="error" onClose={clearError}>{error}</Notice>}
      <ol className="scenes">
        {steps.map((s, i) => (
          <li key={s.title} className={s.done ? "scene done" : i === current ? "scene current" : "scene"}>
            <div className="scene-num">{s.done ? <Check size={16} /> : i + 1}</div>
            <div className="scene-title">{s.title}</div>
            <p className="scene-story">{s.story}</p>
            <button className={i === current ? "primary" : undefined} disabled={busy || !s.ready || s.done} onClick={s.run}>
              {s.button}
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}
