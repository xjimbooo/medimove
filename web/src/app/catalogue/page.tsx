"use client";

import { Filter, Search } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { StatusPill } from "@/components/StatusPill";
import { date, rm } from "@/lib/format";
import type { CatalogueItem } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export default function CataloguePage() {
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const categories = useApi<string[]>("/categories");
  const items = useApi<CatalogueItem[]>(`/items${category ? `?category=${encodeURIComponent(category)}` : ""}`);

  const needle = q.trim().toLowerCase();
  const rows = (items.data ?? []).filter(
    (i) => !needle || `${i.name} ${i.sku} ${i.barcode ?? ""}`.toLowerCase().includes(needle),
  );

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Item catalogue</h2>
        <div className="panel-tools">
          <label className="search small">
            <Search size={16} />
            <input placeholder="Search name, SKU or barcode" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
          <label className="select">
            <Filter size={14} />
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">All categories</option>
              {categories.data?.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {items.error && <div className="page-error">{items.error}</div>}

      <div className="table-wrap">
        <table className="stock">
          <thead>
            <tr>
              <th>Item</th>
              <th>Category</th>
              <th>Unit</th>
              <th className="num">Unit cost</th>
              <th className="num">In store</th>
              <th className="num">On wards</th>
              <th className="num">Short at</th>
              <th>Next expiry</th>
              <th>Worst status</th>
            </tr>
          </thead>
          <tbody>
            {items.loading && !items.data && (
              <tr>
                <td colSpan={9} className="empty">
                  Loading…
                </td>
              </tr>
            )}
            {rows.map((i) => (
              <tr key={i.id}>
                <td>
                  <Link href={`/catalogue/${i.id}`}>{i.name}</Link>
                  <div className="sku">
                    {i.sku} · {i.barcode}
                  </div>
                </td>
                <td>{i.category}</td>
                <td>
                  {i.unit}
                  {i.pack_size > 1 && <span className="muted"> of {i.pack_size}</span>}
                </td>
                <td className="num">{rm(i.unit_cost)}</td>
                <td className="num strong">{i.store_qty}</td>
                <td className="num strong">{i.ward_qty}</td>
                <td className={`num ${i.short_locations ? "bad strong" : "muted"}`}>
                  {i.short_locations ? `${i.short_locations} loc.` : "-"}
                </td>
                <td>{i.next_expiry ? date(i.next_expiry) : "-"}</td>
                <td>
                  <StatusPill status={i.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {items.data && <p className="muted small">{rows.length} items</p>}
    </section>
  );
}
