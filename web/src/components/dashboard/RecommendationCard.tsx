"use client";

import { useState } from "react";
import type { Transfer } from "@/lib/types";

type Props = {
  rec: Transfer | null;
  busy: boolean;
  onDecide: (id: number, decision: "approve" | "reject", note: string) => void;
};

export function RecommendationCard({ rec, busy, onDecide }: Props) {
  const [note, setNote] = useState("");

  if (!rec) {
    return (
      <section className="card">
        <h2>Recommended move</h2>
        <p className="muted">Nothing to approve. MediMove proposes a transfer when a ward will run short.</p>
      </section>
    );
  }

  const decide = (d: "approve" | "reject") => {
    onDecide(rec.id, d, note.trim());
    setNote("");
  };

  return (
    <section className="card rec">
      <h2>Recommended move</h2>
      <div className="rec-move">
        Move <strong>{rec.qty} sets</strong> from <strong>{rec.from_name}</strong> to <strong>{rec.to_name}</strong>
        {rec.batch_id && <span className="muted"> · batch {rec.batch_id}</span>}
      </div>
      <p className="rec-why">{rec.explanation}</p>
      <ul className="reasons">
        {rec.reasons.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
      <div className="donor-check">
        <span className="check">✓</span> Donor safety: {rec.donor_check}
      </div>
      {rec.ruled_out.length > 0 && (
        <div className="ruled-out">
          <div className="ruled-out-title">Ruled out</div>
          <ul>
            {rec.ruled_out.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      )}
      <input
        className="note"
        placeholder="Note for the log (optional)"
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <div className="actions">
        <button className="primary" disabled={busy} onClick={() => decide("approve")}>
          Approve
        </button>
        <button disabled={busy} onClick={() => decide("reject")}>
          Reject
        </button>
      </div>
    </section>
  );
}
