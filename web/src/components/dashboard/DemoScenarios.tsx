import { BrainCircuit, Calculator, Clock, Hourglass, RotateCcw, Scissors, Users } from "lucide-react";
import type { Snapshot } from "@/lib/types";

type Step = { path: string; body?: unknown };
type Props = { snap: Snapshot; busy: boolean; run: (...steps: Step[]) => void };

/** What-if buttons for the demo: time, delays, busy wards, a planned move, and the forecast switch. */
export function DemoScenarios({ snap, busy, run }: Props) {
  const { demo } = snap;
  const moving = snap.transfers.some((t) => t.kind === "rescue" && t.status === "in_transit");
  const ai = demo.forecast_mode === "ai";
  const m = demo.model;

  return (
    <section className="panel controls" id="controls">
      <div className="panel-head">
        <div>
          <h2>Demo Controls</h2>
          <p className="muted">What-if scenarios for the judges.</p>
        </div>
        <span className={`pill ${ai ? "state-in_transit" : "neutral"}`}>{ai ? "AI forecast" : "Simple rule"}</span>
      </div>

      <div className="control-buttons">
        <button disabled={busy} onClick={() => run({ path: "/demo/reset" })}>
          <RotateCcw size={16} /> Restart story
        </button>
        <button disabled={busy} onClick={() => run({ path: "/demo/advance", body: { minutes: 5 } })}>
          <Clock size={16} /> Skip 5 minutes
        </button>
        <button disabled={busy || !moving} onClick={() => run({ path: "/demo/delay" })}>
          <Hourglass size={16} /> Delay more than 15 minutes
        </button>
        {Object.keys(demo.busy_options).map((id) => {
          const name = snap.wards.find((w) => w.id === id)?.name ?? id;
          return (
            <button
              key={id}
              disabled={busy || demo.busy.includes(id)}
              onClick={() => run({ path: "/demo/busy", body: { ward_id: id } })}
            >
              <Users size={16} /> Make {name} busy
            </button>
          );
        })}
        <button disabled={busy || demo.bulk_done} onClick={() => run({ path: "/demo/bulk-transfer" })}>
          <Scissors size={16} /> Planned bulk transfer
        </button>
        <button
          disabled={busy}
          onClick={() => run({ path: "/forecast-mode", body: { mode: ai ? "simple" : "ai" } })}
        >
          {ai ? <Calculator size={16} /> : <BrainCircuit size={16} />}
          {ai ? "Use simple rule instead" : "Use AI forecast instead"}
        </button>
      </div>

      <p className="control-help">
        After the pick-up scan, press <strong>Delay more than 15 minutes</strong> to show the delay alert and SMS.
        Press <strong>Make Ward C busy</strong> before approving to show the system refusing it as a donor and picking
        another ward. <strong>Make Ward A busy</strong> simulates a surge on a general ward: its forecast jumps and a
        shortage can appear. <strong>Planned bulk transfer</strong> sends 20 sets from Ward A to theatre without counting
        them as demand. <strong>{ai ? "Use simple rule instead" : "Use AI forecast instead"}</strong> switches how
        future use is predicted, so you can compare the two.
      </p>

      <p className="model-note">
        <BrainCircuit size={14} />
        <span>
          The AI forecast is a gradient-boosting model trained on {m.history_days - m.test_days} days of{" "}
          <strong>simulated</strong> ward usage. On {m.test_days} held-out simulated days it is off by {m.model_mae} sets
          an hour on average, against {m.simple_mae} for the simple rule.
        </span>
      </p>
    </section>
  );
}
