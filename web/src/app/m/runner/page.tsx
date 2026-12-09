"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { MobileFrame } from "@/components/MobileFrame";
import { TransferPill } from "@/components/TransferBits";
import { ROLES } from "@/lib/role";
import type { Transfer } from "@/lib/types";
import { useApi } from "@/lib/useApi";

export default function RunnerTasks() {
  const me = ROLES.runner.person;

  const transfers = useApi<Transfer[]>("/transfers");
  const all = transfers.data ?? [];
  const mine = all.filter((t) => t.runner === me && (t.status === "approved" || t.status === "in_transit"));
  const free = all.filter((t) => t.status === "approved" && !t.runner);
  const doneToday = all.filter((t) => t.runner === me && t.status === "received").slice(0, 5);

  return (
    <MobileFrame title="My tasks" subtitle={`Runner · ${me}`} back="/m">
      {transfers.error && <div className="notice error">{transfers.error}</div>}
      <TaskList title="Doing now" rows={mine} empty="No task in hand." />
      <TaskList title="Waiting for a runner" rows={free} empty="No approved transfers waiting." />
      {doneToday.length > 0 && <TaskList title="Delivered" rows={doneToday} empty="" />}
    </MobileFrame>
  );
}

function TaskList({ title, rows, empty }: { title: string; rows: Transfer[]; empty: string }) {
  return (
    <section className="phone-section">
      <h2>{title}</h2>
      {rows.length === 0 ? (
        <p className="muted">{empty}</p>
      ) : (
        rows.map((t) => (
          <Link key={t.id} href={`/m/runner/${t.id}`} className="task-card">
            <div>
              <strong>
                {t.qty} {t.unit} · {t.item_name}
              </strong>
              <span>
                {t.from_name} → {t.to_name}
              </span>
              <TransferPill state={t.state} />
            </div>
            <ChevronRight size={20} />
          </Link>
        ))
      )}
    </section>
  );
}
