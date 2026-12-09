"use client";

import { ClipboardCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Notice } from "@/components/Notice";
import { COUNT_LABEL, dateTime, rm } from "@/lib/format";
import type { Location, StockCount } from "@/lib/types";
import { useAction } from "@/lib/useAction";
import { useApi } from "@/lib/useApi";

export default function CountsPage() {
  const router = useRouter();
  const locations = useApi<Location[]>("/locations");
  const counts = useApi<StockCount[]>("/counts");
  const { post, busy, error, clearError } = useAction();
  const [locationId, setLocationId] = useState("");

  const start = async () => {
    const c = await post<StockCount>("/counts", { location_id: Number(locationId) });
    if (c) router.push(`/counts/${c.id}`);
  };

  return (
    <>
      <section className="panel">
        <h2>Start a stock count</h2>
        <p className="muted">
          Count every lot on the shelf. Differences of up to 2 units or 5% are corrected straight away; bigger ones go to a
          supervisor.
        </p>
        <div className="actions">
          <label className="select">
            <select value={locationId} onChange={(e) => setLocationId(e.target.value)}>
              <option value="">Choose location…</option>
              {locations.data?.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </select>
          </label>
          <button className="primary" disabled={!locationId || busy} onClick={start}>
            <ClipboardCheck size={16} /> Start count
          </button>
        </div>
        {error && <Notice kind="error" onClose={clearError}>{error}</Notice>}
      </section>

      <section className="panel">
        <h2>Counts</h2>
        {counts.data?.length === 0 ? (
          <p className="muted">No counts yet.</p>
        ) : (
          <table className="stock">
            <thead>
              <tr>
                <th>Count</th>
                <th>Location</th>
                <th>Progress</th>
                <th className="num">Difference</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {counts.data?.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link href={`/counts/${c.id}`}>{c.number}</Link>
                    <div className="sku">
                      {dateTime(c.started_at)} · {c.started_by}
                    </div>
                  </td>
                  <td>{c.location_name}</td>
                  <td>
                    {c.counted} / {c.lines_total} lots
                  </td>
                  <td className={`num ${c.difference_value_rm < 0 ? "bad" : ""}`}>{rm(c.difference_value_rm)}</td>
                  <td>
                    <span className={`pill count-${c.status}`}>{COUNT_LABEL[c.status]}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
