"use client";

import { Check, ChevronDown, ChevronUp, Plus, X } from "lucide-react";
import { Fragment, useEffect, useState } from "react";
import { Notice } from "@/components/Notice";
import { Timeline, TransferPill, route } from "@/components/TransferBits";
import { dateTime } from "@/lib/format";
import { useRole } from "@/lib/role";
import type { CatalogueItem, Location, Transfer } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

export default function TransfersPage() {
  const { role } = useRole();
  const transfers = useApi<Transfer[]>("/transfers");
  const all = transfers.data ?? [];
  const deciding = all.filter((t) => t.status === "requested" || t.status === "proposed");
  const active = all.filter((t) => t.status === "approved" || t.status === "in_transit");
  const done = all.filter((t) => !deciding.includes(t) && !active.includes(t));

  return (
    <>
      {role !== "runner" && <RequestForm />}
      {transfers.error && <div className="page-error">{transfers.error}</div>}
      <TransferTable title="Needs a decision" rows={deciding} empty="Nothing waiting for approval." decide />
      <TransferTable title="On the way" rows={active} empty="Nothing approved or in transit." />
      <TransferTable title="Finished" rows={done} empty="No finished transfers yet." />
    </>
  );
}

function RequestForm() {
  const locations = useApi<Location[]>("/locations");
  const items = useApi<CatalogueItem[]>("/items");
  const { post, busy, error, clearError } = useAction();
  const [fromId, setFromId] = useState("");
  const [toId, setToId] = useState("");
  const [itemId, setItemId] = useState("");
  const [qty, setQty] = useState("");
  const [reason, setReason] = useState("");
  const [done, setDone] = useState<string | null>(null);

  useEffect(() => {
    const store = locations.data?.find((l) => l.kind === "store");
    if (store && !fromId) setFromId(String(store.id));
  }, [locations.data, fromId]);

  const submit = async () => {
    setDone(null);
    const t = await post<Transfer>("/transfers", {
      from_location_id: Number(fromId), to_location_id: Number(toId), item_id: Number(itemId), qty: Number(qty), reason,
    });
    if (t) {
      setDone(`${t.number}: ${t.qty} ${t.unit} of ${t.item_name}, ${route(t)}. Waiting for approval.`);
      setQty("");
      setReason("");
    }
  };

  return (
    <section className="panel">
      <h2>Request a transfer</h2>
      <div className="form-grid five">
        <label>
          From
          <select value={fromId} onChange={(e) => setFromId(e.target.value)}>
            {locations.data?.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          To
          <select value={toId} onChange={(e) => setToId(e.target.value)}>
            <option value="">Choose…</option>
            {locations.data?.filter((l) => String(l.id) !== fromId).map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Item
          <select value={itemId} onChange={(e) => setItemId(e.target.value)}>
            <option value="">Choose item…</option>
            {items.data?.map((i) => (
              <option key={i.id} value={i.id}>
                {i.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Quantity
          <input type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} />
        </label>
        <label>
          Why <span className="muted small">(optional)</span>
          <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. busy night shift" />
        </label>
      </div>
      <div className="actions">
        <button className="primary" disabled={!fromId || !toId || !itemId || !(Number(qty) > 0) || busy} onClick={submit}>
          <Plus size={16} /> Request
        </button>
      </div>
      {error && (
        <Notice kind="error" onClose={clearError}>
          {error}
        </Notice>
      )}
      {done && (
        <Notice kind="ok" onClose={() => setDone(null)}>
          {done}
        </Notice>
      )}
    </section>
  );
}

function SuggestionBox({ t }: { t: Transfer }) {
  const d = t.details!;
  return (
    <div className="suggestion-box">
      <div className="ruled-out-title">Why MediMove suggests this ({d.method === "ai" ? "AI forecast" : "simple rule"})</div>
      <ul>
        {d.reasons.map((r, i) => (
          <li key={`${i}-${r}`}>{r}</li>
        ))}
      </ul>
      <div className="donor-check">✓ Donor safety: {d.donor_check}</div>
      {d.ruled_out.length > 0 && (
        <>
          <div className="ruled-out-title">Ruled out</div>
          <ul>
            {d.ruled_out.map((r, i) => (
              <li key={`${i}-${r}`}>{r}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function TransferTable({ title, rows, empty, decide }: { title: string; rows: Transfer[]; empty: string; decide?: boolean }) {
  const { role } = useRole();
  const { post, busy, error, clearError } = useAction();
  const [open, setOpen] = useState<number | null>(null);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const detail = useApi<Transfer>(open ? `/transfers/${open}` : null);

  // Mirrors the API: store stock by storekeeper or supervisor; another ward's stock by a supervisor.
  const mayDecide = (t: Transfer) =>
    role === "supervisor" || role === "admin" || (role === "storekeeper" && t.from_code === "STORE");

  return (
    <section className="panel">
      <h2>
        {title} <span className="muted small">({rows.length})</span>
      </h2>
      {error && (
        <Notice kind="error" onClose={clearError}>
          {error}
        </Notice>
      )}
      {rows.length === 0 ? (
        <p className="muted">{empty}</p>
      ) : (
        <div className="table-wrap">
          <table className="stock">
            <thead>
              <tr>
                <th>Transfer</th>
                <th>Item</th>
                <th>Route</th>
                <th>Status</th>
                <th>{decide ? "Decision" : "Runner"}</th>
                <th aria-label="Timeline" />
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <Fragment key={t.id}>
                  <tr className={open === t.id ? "expanded" : undefined}>
                    <td className="strong">
                      {t.number}
                      <div className="sku">
                        {dateTime(t.requested_at)} · {t.requested_by}
                      </div>
                    </td>
                    <td>
                      {t.qty} {t.unit} · {t.item_name}
                      {t.kind === "rescue" && (
                        <div className="sub">
                          <span className="pill ai-pill">MediMove suggestion</span>
                          {t.expiry_rescue > 0 && <span className="pill status-good">rescues {t.expiry_rescue} from expiry</span>}
                        </div>
                      )}
                      {t.reason && <div className="sub muted">“{t.reason}”</div>}
                    </td>
                    <td>{route(t)}</td>
                    <td>
                      <TransferPill state={t.state} />
                      <div className="sub muted">{t.state_detail}</div>
                    </td>
                    <td>
                      {decide ? (
                        mayDecide(t) ? (
                          <div className="decide">
                            <input
                              placeholder="Note (needed to reject)"
                              value={notes[t.id] ?? ""}
                              onChange={(e) => setNotes((n) => ({ ...n, [t.id]: e.target.value }))}
                            />
                            <button className="primary" disabled={busy} onClick={() => post(`/transfers/${t.id}/approve`, { note: notes[t.id] || null })}>
                              <Check size={14} /> Approve
                            </button>
                            <button disabled={busy} onClick={() => post(`/transfers/${t.id}/reject`, { note: notes[t.id] || null })}>
                              <X size={14} /> Reject
                            </button>
                          </div>
                        ) : (
                          <span className="muted">{t.from_code === "STORE" ? "Storekeeper or supervisor" : "Supervisor"} decides</span>
                        )
                      ) : (
                        t.runner ?? <span className="muted">-</span>
                      )}
                    </td>
                    <td>
                      <button className="icon-btn" aria-label="Timeline" onClick={() => setOpen(open === t.id ? null : t.id)}>
                        {open === t.id ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
                      </button>
                    </td>
                  </tr>
                  {open === t.id && detail.data?.id === t.id && (
                    <tr className="batches-row">
                      <td colSpan={6}>
                        {detail.data.details && <SuggestionBox t={detail.data} />}
                        <Timeline events={detail.data.events ?? []} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
