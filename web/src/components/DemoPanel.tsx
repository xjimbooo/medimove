"use client";

import { Clock, PlayCircle, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Notice } from "@/components/Notice";
import { useRole } from "@/lib/role";
import type { DemoState, Transfer } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

type Control = { label: string; hint: string; enabled: boolean; run: () => Promise<unknown> };

/**
 * Demo controls: one button per situation, each changing it straight away through the real API (the same
 * ledger, rules and suggestions the rest of MediMove uses). The normal work, such as approving a move,
 * is done in the app itself. Supervisor or admin only.
 */
export function DemoPanel() {
  const { role } = useRole();
  const demo = useApi<DemoState>("/demo");
  const transfers = useApi<Transfer[]>("/transfers");
  const { post, busy, error, clearError } = useAction();
  const [restarting, setRestarting] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  if (role !== "supervisor" && role !== "admin") return null;

  const all = transfers.data ?? [];
  // The run a single-screen demo carries forward: on the way first, then approved and waiting.
  const run = all.find((t) => t.status === "in_transit") ?? all.find((t) => t.status === "approved");
  const next = !run
    ? null
    : run.status === "approved"
      ? { step: "scan_out", label: `Runner: scan out at ${short(run.from_name)}` }
      : run.last_seen_zone?.includes("Lift")
        ? { step: "scan_in", label: `Runner: scan in at ${short(run.to_name)}` }
        : { step: "lift", label: "Runner: into the lift (no signal)" };
  const time = demo.data
    ? new Date(demo.data.now).toLocaleTimeString("en-GB", { hour: "numeric", minute: "2-digit", hour12: true })
    : "";

  const act = async (label: string, path: string, body: unknown = {}) => {
    setDone(null);
    const ok = await post(path, body);
    if (ok) setDone(label);
  };

  const controls: Control[] = [
    {
      label: "Ward B gets busy",
      hint: "30 IV sets used in 3 hours: MediMove sees Ward B running out before the 7 AM top-up.",
      enabled: true,
      run: () => act("Ward B used 30 IV sets in 3 hours.", "/demo/spike"),
    },
    {
      label: "Make Ward C busy",
      hint: "Before approving: Ward C needs its sets now, so MediMove withdraws it as a donor.",
      enabled: true,
      run: () => act("Ward C is busy and keeps its IV sets.", "/demo/busy", { location_code: "WARD-C" }),
    },
    {
      label: "Make Ward A busy",
      hint: "A surge on a general ward: its forecast jumps and a shortage can appear.",
      enabled: true,
      run: () => act("Ward A is having a surge.", "/demo/busy", { location_code: "WARD-A" }),
    },
    {
      label: "Planned bulk transfer",
      hint: "20 IV sets Ward A → Theatre for tomorrow's list: moved, but not counted as demand.",
      enabled: true,
      run: () => act("Planned: 20 IV sets Ward A → Theatre, approved.", "/demo/planned"),
    },
    {
      label: next?.label ?? "Runner: next scan",
      hint: "Stands in for the runner's phone on a single screen: the next scan of the run on the way.",
      enabled: !!next,
      run: () => act(`${run!.number}: ${next!.label.replace("Runner: ", "")}.`, "/demo/runner", { transfer_id: run!.id, step: next!.step }),
    },
    {
      label: "Make the run late",
      hint: "After the pick-up scan: 20 minutes pass with no delivery, so the delay alert and SMS go out.",
      enabled: run?.status === "in_transit",
      run: () => act(`${run!.number} is running late.`, "/demo/delay", { transfer_id: run!.id }),
    },
  ];

  const restart = async () => {
    setDone(null);
    setRestarting(true);
    const ok = await post("/demo/restart", {});
    setRestarting(false);
    if (ok) setDone("Story restarted at 11 PM with fresh data.");
  };

  return (
    <section className="panel demo" id="demo">
      <div className="panel-head">
        <div>
          <h2>
            <PlayCircle size={20} /> Demo controls
          </h2>
          <p className="muted">
            {demo.data?.demo_time ? `Demo clock: ${time}. ` : ""}Each button changes the situation through the real ledger
            and rules. Figures are made up for the demo.
          </p>
        </div>
        <div className="panel-tools">
          <button disabled={busy} onClick={() => act("Clock moved on 10 minutes.", "/demo/advance", { minutes: 10 })}>
            <Clock size={16} /> +10 min
          </button>
          <button disabled={busy} onClick={restart}>
            <RotateCcw size={16} /> {restarting ? "Restarting… (about 30 s)" : "Restart story at 11 PM"}
          </button>
        </div>
      </div>
      {error && (
        <Notice kind="error" onClose={clearError}>
          {error}
        </Notice>
      )}
      <div className="demo-controls">
        {controls.map((c) => (
          <button key={c.label} className="demo-control" disabled={busy || !c.enabled} onClick={c.run}>
            <span className="demo-control-label">{c.label}</span>
            <span className="demo-control-hint">{c.hint}</span>
          </button>
        ))}
      </div>
      <p className="demo-status muted small" aria-live="polite">
        {done ? `✓ ${done}` : "Approve a suggestion from the MediMove forecast card above."}
      </p>
    </section>
  );
}

function short(name: string) {
  return name.replace(/ \(.*\)/, "");
}
