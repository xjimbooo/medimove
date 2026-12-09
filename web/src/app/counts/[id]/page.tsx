"use client";

import { ArrowLeft, Check, Save, Send, X } from "lucide-react";
import Link from "next/link";
import { use, useEffect, useState } from "react";
import { Notice } from "@/components/Notice";
import { COUNT_LABEL, date, rm } from "@/lib/format";
import { useRole } from "@/lib/role";
import type { StockCount } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

export default function CountPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { role } = useRole();
  const count = useApi<StockCount>(`/counts/${id}`);
  const { post, put, busy, error, clearError } = useAction();
  const [entered, setEntered] = useState<Record<number, string>>({});
  const [note, setNote] = useState("");
  const c = count.data;

  // Start from what was saved.
  useEffect(() => {
    if (!c) return;
    setEntered((e) => {
      const next = { ...e };
      for (const l of c.lines ?? []) if (!(l.id in next)) next[l.id] = l.counted_qty == null ? "" : String(l.counted_qty);
      return next;
    });
  }, [c]);

  if (!c) return <p className="muted">{count.error ?? "Loading…"}</p>;
  const open = c.status === "open";
  const lines = c.lines ?? [];

  const save = async () => {
    const body = Object.fromEntries(lines.map((l) => [l.id, entered[l.id] === "" || entered[l.id] == null ? null : Number(entered[l.id])]));
    const saved = await put<StockCount>(`/counts/${c.id}`, { lines: body });
    return saved !== null;
  };

  const submit = async () => {
    if (await save()) await post(`/counts/${c.id}/submit`, {});
  };

  return (
    <>
      <Link href="/counts" className="link">
        <ArrowLeft size={14} /> Counts
      </Link>
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>
              {c.number} · {c.location_name}
            </h2>
            <p className="muted">
              Started by {c.started_by}. {c.counted} of {c.lines_total} lots counted.
              {c.note && ` Note: ${c.note}`}
            </p>
          </div>
          <span className={`pill count-${c.status}`}>{COUNT_LABEL[c.status]}</span>
        </div>

        {error && <Notice kind="error" onClose={clearError}>{error}</Notice>}
        {c.status === "submitted" && (
          <Notice kind="warn">
            Differences are bigger than the tolerance ({rm(c.difference_value_rm)}). A supervisor approves before the record
            changes.
          </Notice>
        )}

        <div className="table-wrap">
          <table className="stock">
            <thead>
              <tr>
                <th>Item</th>
                <th>Lot</th>
                <th className="num">On record</th>
                <th>Found</th>
                <th className="num">Difference</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((l) => {
                const typed = entered[l.id];
                const diff = open ? (typed === "" || typed == null ? null : Number(typed) - l.expected_qty) : l.difference;
                return (
                  <tr key={l.id}>
                    <td>
                      <span className="strong">{l.item_name}</span>
                      <div className="sku">{l.sku}</div>
                    </td>
                    <td className="sku">
                      {l.lot_number} · exp. {date(l.expires_on)}
                    </td>
                    <td className="num">{l.expected_qty}</td>
                    <td>
                      {open ? (
                        <span className="qty-input">
                          <input type="number" min={0} value={typed ?? ""}
                            onChange={(e) => setEntered((x) => ({ ...x, [l.id]: e.target.value }))} />
                          <span className="muted small">{l.unit}</span>
                        </span>
                      ) : (
                        l.counted_qty
                      )}
                    </td>
                    <td className={`num strong ${diff == null || diff === 0 ? "muted" : diff < 0 ? "bad" : "ok-text"}`}>
                      {diff == null ? "-" : diff > 0 ? `+${diff}` : diff}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {open && (
          <div className="actions">
            <button disabled={busy} onClick={save}>
              <Save size={16} /> Save
            </button>
            <button className="primary" disabled={busy} onClick={submit}>
              <Send size={16} /> Submit count
            </button>
          </div>
        )}

        {c.status === "submitted" && (role === "supervisor" || role === "admin") && (
          <div className="actions">
            <input className="note-input" placeholder="Note (needed to reject)" value={note} onChange={(e) => setNote(e.target.value)} />
            <button className="primary" disabled={busy} onClick={() => post(`/counts/${c.id}/approve`, { note: note || null })}>
              <Check size={16} /> Approve and correct the record
            </button>
            <button disabled={busy} onClick={() => post(`/counts/${c.id}/reject`, { note: note || null })}>
              <X size={16} /> Reject (recount)
            </button>
          </div>
        )}
      </section>
    </>
  );
}
